# tools/eski_yontem_sim.py
# Amaç: fpga/src/vision/pupil_detector.v dosyasının bilgisayardaki BİREBİR kopyası.
# Gerçek FPGA'ya HIL ile gönderilen karelerde FPGA ile aynı sonucu vermesi hedeflenir.
# Bu sayede:
#   1) Eski yöntemi FPGA'sız, çok hızlı ve istediğimiz kadar veride ölçebiliriz.
#   2) Eski yöntemin TÜM aday puanlarına bakabiliriz (FPGA sadece kazananı söyler).
#      Yeni yöntem bu adayların arasından gerçek göz bebeğini seçmeyi öğrenecek.
#
# Verilog'daki her adımın karşılığı yorumlarda belirtilmiştir.
#
# Kullanım (proje klasöründen):
#   py -3.9 tools\eski_yontem_sim.py        -> HIL sonucu olan videolarda FPGA ile karşılaştır

import csv
import sys
from pathlib import Path

import numpy as np

PROJE = Path(__file__).resolve().parent.parent
KARE_KLASORU = PROJE / "analiz" / "kareler"
ESKI_KLASORU = PROJE / "analiz" / "eski_yontem"

ROI_X_MIN, ROI_X_MAX, ROI_Y_MIN, ROI_Y_MAX = 90, 230, 104, 184

# Aday merkezlerinin alt-örnekleme ızgarasındaki aralığı (pipe1_valid + pipe2 ROI şartları)
GC = np.arange(56, 87)      # satır: py = 2*gc + 2  -> 114..174
CC = np.arange(31, 93)      # sütun: px = 2*cc + 36 -> 98..220


def yeni_durum():
    """pupil_detector.v reset değerleri."""
    return {
        "core_x": 160, "core_y": 144, "active_thresh": 56,
        "pupil_x": 160, "pupil_y": 144, "pupil_valid": 0,
        "best_x": 160, "best_y": 144, "best_c": 40,
        "akim_kuyrugu": np.full(6, 128, dtype=np.int32),   # glint filtresi yazmaçları
    }


def hil_akisi(kare):
    """uart_hil_bridge.v sırası: y=64..223, her satırda x=287..32 (ters)."""
    return kare[64:224, 32:288][:, ::-1].astype(np.int32).reshape(-1)


def glint_filtresi(s_tum):
    """Yatay glint köprüleme (pupil_detector.v bölüm 1). s_tum: 6 eski + yeni akış."""
    s = s_tum
    t = np.arange(6, len(s))
    b1_tum = np.full(len(s), 128, dtype=np.int32)
    # glint_b1[t] = min(raw_d1, max(raw_d0, raw_d2)) = min(s[t-2], max(s[t-1], s[t-3]))
    b1_tum[3:] = np.minimum(s[1:-2], np.maximum(s[2:-1], s[0:-3]))
    b2_tum = np.full(len(s), 128, dtype=np.int32)
    # glint_b2[t] = min(b1[t], b1[t-2])
    b2_tum[5:] = np.minimum(b1_tum[5:], b1_tum[3:-2])
    # sub_pair_avg[t] = (b2[t] + b2[t-1]) >> 1
    ort = np.full(len(s), 128, dtype=np.int32)
    ort[6:] = (b2_tum[6:] + b2_tum[5:-1]) >> 1
    return b2_tum[t], ort[t]


def aday_puanlari(S):
    """S[g, c]: 16-satırlık BSRAM tamponuna yazılan alt-örnekli değerler (g=satır, c=sütun).
    pupil_detector.v bölüm 3-4: her (gc, cc) aday merkezi için puan.
    Döndürür: (gecerli_maske, puan, c_disc) dizileri, boyut [len(GC), len(CC)]."""
    g = GC[:, None]
    c = CC[None, :]

    def A(dg, dc):
        return S[g + dg, c + dc]

    p = np.stack([A(0, 0), A(-3, 0), A(3, 0), A(0, -4), A(0, 4),
                  A(-3, -3), A(-3, 3), A(3, -3), A(3, 3)])
    p0 = p[0]
    sirali = np.sort(p, axis=0)
    max1, max2 = sirali[8], sirali[7]
    c_disc = ((p.sum(axis=0) - max1) >> 3) & 0xFF

    side_a = np.maximum(A(0, -11), A(0, -14))
    side_b = np.maximum(A(0, 11), A(0, 14))
    side_min = np.minimum(side_a, side_b)
    side_max = np.maximum(side_a, side_b)
    b_out = A(10, 0)
    below_far = A(13, 0)

    diff_min_lr = side_min - c_disc
    diff_max_lr = side_max - c_disc
    diff_b_out = b_out - c_disc
    disc_spread = max2 - p0

    ok = ((c_disc < 92) & (max2 < 108) & (disc_spread <= 40) &
          (diff_min_lr >= 7) & (diff_max_lr >= 15) & (diff_b_out >= 7))

    min_lr_cap = np.minimum(diff_min_lr, 32)
    max_lr_cap = np.minimum(diff_max_lr, 48)
    diff_b_cap = np.minimum(diff_b_out, 36)

    brow_pen = np.maximum(c_disc + 16 - below_far, 0) * 4
    py = 2 * g + 2
    px = 2 * c + 36
    top_pen = np.maximum(118 - py, 0) * 3
    side_pen = np.maximum(98 - px, 0) + np.maximum(px - 222, 0)

    pos = 4 * (128 - c_disc) + 2 * (128 - max2) + 2 * min_lr_cap + max_lr_cap + diff_b_cap
    puan = pos - (brow_pen + top_pen + side_pen)
    return ok, puan, c_disc


def kare_isle(kare, d):
    """Bir 320x240 kareyi FPGA'nın HIL modunda işlediği gibi işler, durumu (d) günceller.
    Döndürür: (pupil_valid, pupil_x, pupil_y, adaylar) - adaylar: puana göre sıralı
    [(puan, x, y, c_disc), ...] listesi (sadece cand_ok olanlar)."""
    akis = hil_akisi(kare)
    s_tum = np.concatenate([d["akim_kuyrugu"], akis])
    d["akim_kuyrugu"] = s_tum[-6:].copy()
    b2, ort = glint_filtresi(s_tum)

    n = len(akis)                       # 160 satır x 256 bayt
    j = np.arange(n) % 256              # satır içindeki bayt sırası
    y = 64 + np.arange(n) // 256        # baytın ait olduğu görüntü satırı
    # HIL köprüsünde pixel_x, baytla aynı saatte bir sonraki değere geçer:
    px_etiket = np.where(j < 255, 286 - j, 287)
    py_etiket = np.where(j < 255, y, np.where(y == 223, 64, y + 1))

    # --- BSRAM'e yazılan alt-örnekli değerler: tek y satırları, çift pixel_x ---
    S = np.zeros((120, 128), dtype=np.int32)
    sec = (j < 255) & (j % 2 == 0) & (y % 2 == 1)
    S[(y[sec] - 1) // 2, 127 - j[sec] // 2] = ort[sec]

    d["S"] = S  # yeni yöntem aynı alt-örnekli tamponu kullanır
    ok, puan, c_disc = aday_puanlari(S)
    gc_i, cc_i = np.nonzero(ok)
    adaylar = []
    if len(gc_i):
        py = 2 * GC[gc_i] + 2
        px = 2 * CC[cc_i] + 36
        pu = puan[gc_i, cc_i]
        # Tarama sırası: satır (gc) artan, satır içinde sütun (cc) azalan.
        # Eşit puanda ilk taranan kazanır (Verilog: cand_score > frame_best_score).
        sira = np.lexsort((-px, py, -pu))
        adaylar = [(int(pu[k]), int(px[k]), int(py[k]), int(c_disc[gc_i[k], cc_i[k]])) for k in sira]

    best_score = adaylar[0][0] if adaylar else -2048
    if adaylar:
        d["best_x"], d["best_y"], d["best_c"] = adaylar[0][1], adaylar[0][2], adaylar[0][3]

    # --- Yerel ağırlık merkezi (bölüm 5): ÖNCEKİ karenin core_x/y ve eşiği ile ---
    cx, cy, th = d["core_x"], d["core_y"], d["active_thresh"]
    in_roi = (px_etiket >= ROI_X_MIN) & (px_etiket < ROI_X_MAX) & (py_etiket >= ROI_Y_MIN) & (py_etiket < ROI_Y_MAX)
    kutu = (np.abs(px_etiket - cx) <= 13) & (np.abs(py_etiket - cy) <= 10)
    koyu = b2 <= th
    m = in_roi & kutu & koyu
    agirlik = np.minimum(th - b2[m], 15) + 1
    agirlik = np.where(th - b2[m] >= 15, 16, agirlik)
    # sum_w < 60000 sınırı pratikte aşılmaz (en fazla 27x21x16 = 9072)
    sum_w = int(agirlik.sum())
    sum_px = int((px_etiket[m] * agirlik).sum())
    sum_py = int((py_etiket[m] * agirlik).sum())

    # --- Kare sonu (frame_done) ---
    jump_ok = abs(d["best_x"] - cx) <= 12 and abs(d["best_y"] - cy) <= 10
    use_centroid = jump_ok and sum_w >= 20
    gecerli = best_score >= 380
    if gecerli:
        d["core_x"], d["core_y"] = d["best_x"], d["best_y"]
        d["active_thresh"] = min(120, max(20, d["best_c"] + 16))
        payda = sum_w if sum_w else 1
        if use_centroid:
            qx, qy = (sum_px // payda) & 0x1FF, (sum_py // payda) & 0xFF
        else:
            qx, qy = d["best_x"], d["best_y"]
        d["pupil_x"] = (d["pupil_x"] + qx) >> 1
        d["pupil_y"] = (d["pupil_y"] + qy) >> 1
    d["pupil_valid"] = int(gecerli)
    return d["pupil_valid"], d["pupil_x"], d["pupil_y"], adaylar


def fpga_ile_karsilastir(ad):
    kareler = np.load(str(KARE_KLASORU / f"{ad}.npz"))["kareler"]
    fpga = {}
    with open(ESKI_KLASORU / f"{ad}_fpga.csv", encoding="utf-8") as f:
        for s in csv.DictReader(f):
            if s["gecerli_cevap"] == "1":
                fpga[int(s["kare_no"])] = (int(s["bulundu"]), int(s["x"]), int(s["y"]),
                                           int(s["cekirdek_x"]), int(s["cekirdek_y"]), int(s["esik"]))
    d = yeni_durum()
    ayni = toplam = 0
    farkli = []
    for i, kare in enumerate(kareler):
        v, x, y, _ = kare_isle(kare, d)
        if i == 0 and 0 in fpga:
            # FPGA HIL'den önce canlı kamerayı işliyordu; başlangıç durumunu ondan al
            f = fpga[0]
            d.update(pupil_x=f[1], pupil_y=f[2], core_x=f[3], core_y=f[4], active_thresh=f[5])
            continue
        if i not in fpga:
            continue
        toplam += 1
        sim = (v, x, y, d["core_x"], d["core_y"], d["active_thresh"])
        if sim == fpga[i]:
            ayni += 1
        else:
            farkli.append((i, sim, fpga[i]))
    print(f"{ad}: {toplam} karenin {ayni} tanesinde simülasyon = FPGA (%{100 * ayni / max(toplam, 1):.1f})")
    for i, sim, fp in farkli[:5]:
        print(f"   kare {i}: sim (bulundu,x,y,çx,çy,eşik)={sim}  FPGA={fp}")
    if len(farkli) > 5:
        print(f"   ... ve {len(farkli) - 5} fark daha")
    return ayni, toplam


def main():
    adlar = sorted(p.stem[:-5] for p in ESKI_KLASORU.glob("*_fpga.csv"))
    if not adlar:
        print("HATA: analiz\\eski_yontem içinde FPGA sonucu yok (eski_yontem_fpga.py çalıştırılmalı).")
        sys.exit(1)
    for ad in adlar:
        if (KARE_KLASORU / f"{ad}.npz").exists():
            fpga_ile_karsilastir(ad)


if __name__ == "__main__":
    main()
