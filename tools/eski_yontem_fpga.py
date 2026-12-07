# tools/eski_yontem_fpga.py
# Amaç: analiz/kareler içindeki hazırlanmış kareleri USB üzerinden GERÇEK FPGA'ya
# tek tek göndermek ve FPGA'daki mevcut (eski) göz bebeği yönteminin her karede
# verdiği kararı kaydetmek. Bu, "eski yöntem" ölçümümüzün kaynağıdır.
#
# FPGA'ya program YÜKLEMEZ. Projedeki HIL (donanım-döngüde test) özelliğini kullanır:
#   - Her kare için 0x5A 0xA5 + 160 satır x 256 sütun piksel gönderilir
#     (Y: 64..223, X: 287..32 ters sırada; hil_verify_and_capture.py ile aynı).
#   - FPGA kareyi işler ve 8 baytlık durum cevabı döner.
# Gönderim sırasında HDMI monitörde gönderilen kareler görünür.
# Bitince FPGA kendiliğinden canlı kameraya döner.
#
# Kullanım (proje klasöründen):
#   py -3.9 tools\eski_yontem_fpga.py               -> COM4, 4 videonun hepsi
#   py -3.9 tools\eski_yontem_fpga.py COM4 vid1     -> sadece adı vid1 ile başlayan video

import csv
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fpga_baglanti_testi import SeriPort  # Adım 2'de yazdığımız dosya

PROJE = Path(__file__).resolve().parent.parent
KARE_KLASORU = PROJE / "analiz" / "kareler"
CIKTI_KLASORU = PROJE / "analiz" / "eski_yontem"

ROI_X_MIN, ROI_X_MAX = 90, 230
ROI_Y_MIN, ROI_Y_MAX = 104, 184


def png_kaydet(yol, goruntu):
    basarili, veri = cv2.imencode(".png", goruntu)
    if not basarili:
        raise RuntimeError("PNG kodlanamadı: " + str(yol))
    veri.tofile(str(yol))


def telemetri_coz(p):
    durum = p[2]
    return {
        "bulundu": int(durum & 0x01),
        "x": (((durum >> 1) & 1) << 8) | p[3],
        "y": p[4],
        "cekirdek_x": (((durum >> 2) & 1) << 8) | p[5],
        "cekirdek_y": p[6],
        "esik": p[7],
        "hil_aktif": int((durum >> 7) & 1),
    }


def kare_gonder(ser, kare):
    """Bir 320x240 kareyi FPGA'ya gönderir, 8 baytlık cevabı çözer (hata olursa None)."""
    parca = kare[64:224, 32:288][:, ::-1]
    ser.yaz(b"\x5A\xA5" + np.ascontiguousarray(parca).tobytes())
    cevap = ser.oku(8, sure_sn=2.0)
    if len(cevap) != 8 or cevap[0] != 0xAA or cevap[1] != 0x55:
        ser.temizle()
        return None
    return telemetri_coz(cevap)


def isaretle(kare, t):
    """Kareyi 640x480'e büyütür, FPGA'nın kararını yeşil artıyla çizer."""
    resim = cv2.cvtColor(kare, cv2.COLOR_GRAY2BGR)
    resim = cv2.resize(resim, (640, 480), interpolation=cv2.INTER_NEAREST)
    cv2.rectangle(resim, (ROI_X_MIN * 2, ROI_Y_MIN * 2), (ROI_X_MAX * 2, ROI_Y_MAX * 2), (0, 220, 255), 1)
    if t is None:
        cv2.putText(resim, "CEVAP YOK", (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
    elif t["bulundu"]:
        x, y = t["x"] * 2, t["y"] * 2
        cv2.line(resim, (x - 14, y), (x + 14, y), (0, 255, 0), 2)
        cv2.line(resim, (x, y - 14), (x, y + 14), (0, 255, 0), 2)
    else:
        cv2.putText(resim, "ARANIYOR", (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 200, 255), 2)
    return resim


def videoyu_isle(ser, npz_yolu):
    ad = npz_yolu.stem
    veri = np.load(str(npz_yolu))
    kareler = veri["kareler"]
    kaynak_no = veri["kaynak_kare_no"]
    n = len(kareler)
    print(f"{ad}: {n} kare FPGA'ya gönderiliyor (yaklaşık {n * 0.45 / 60:.1f} dakika)...")

    video_yolu = CIKTI_KLASORU / f"{ad}_fpga.mp4"
    yazici = cv2.VideoWriter(str(video_yolu), cv2.VideoWriter_fourcc(*"mp4v"), 15, (640, 480))

    satirlar = []
    bulunan = 0
    cevapsiz = 0
    baslangic = time.perf_counter()
    for i in range(n):
        t = kare_gonder(ser, kareler[i])
        if t is None:
            cevapsiz += 1
            satirlar.append([i, int(kaynak_no[i]), 0, -1, -1, -1, -1, -1, 0, 0])
        else:
            bulunan += t["bulundu"]
            satirlar.append([i, int(kaynak_no[i]), t["bulundu"], t["x"], t["y"],
                             t["cekirdek_x"], t["cekirdek_y"], t["esik"], t["hil_aktif"], 1])
        if yazici.isOpened():
            yazici.write(isaretle(kareler[i], t))
        if (i + 1) % 50 == 0 or i == n - 1:
            gecen = time.perf_counter() - baslangic
            print(f"   {i + 1:4d}/{n}  bulundu: {bulunan:4d}  cevapsız: {cevapsiz:3d}  ({gecen:.0f} sn)")
    yazici.release()

    csv_yolu = CIKTI_KLASORU / f"{ad}_fpga.csv"
    with open(csv_yolu, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["kare_no", "kaynak_kare_no", "bulundu", "x", "y",
                    "cekirdek_x", "cekirdek_y", "esik", "hil_aktif", "gecerli_cevap"])
        w.writerows(satirlar)

    # 12 örnek kareden kontrol resmi
    secilen = np.linspace(0, n - 1, 12).astype(int)
    kucukler = []
    for i in secilen:
        s = satirlar[i]
        t = None if s[9] == 0 else {"bulundu": s[2], "x": s[3], "y": s[4]}
        r = cv2.resize(isaretle(kareler[i], t), (320, 240), interpolation=cv2.INTER_AREA)
        cv2.putText(r, f"kare {i}", (4, 236), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 0), 1)
        kucukler.append(r)
    tablo = np.vstack([np.hstack(kucukler[r * 4:(r + 1) * 4]) for r in range(3)])
    png_yolu = CIKTI_KLASORU / f"{ad}_fpga_kontrol.png"
    png_kaydet(png_yolu, tablo)

    print(f"   SONUÇ: {n} karenin {bulunan} tanesinde göz bebeği bulundu (%{100 * bulunan / n:.1f}),"
          f" {cevapsiz} karede cevap gelmedi.")
    print(f"   tablo : {csv_yolu.relative_to(PROJE)}")
    print(f"   video : {video_yolu.relative_to(PROJE)}" + ("" if video_yolu.exists() else "  (oluşturulamadı)"))
    print(f"   resim : {png_yolu.relative_to(PROJE)}")
    print()


def main():
    port = sys.argv[1].upper() if len(sys.argv) > 1 else "COM4"
    filtre = sys.argv[2] if len(sys.argv) > 2 else ""
    dosyalar = sorted(p for p in KARE_KLASORU.glob("*.npz") if p.stem.startswith(filtre))
    if not dosyalar:
        print("HATA: analiz\\kareler içinde .npz bulunamadı. Önce kareleri_hazirla.py çalıştırılmalı.")
        sys.exit(1)
    CIKTI_KLASORU.mkdir(parents=True, exist_ok=True)

    ser = SeriPort(port)
    try:
        ser.temizle()
        for npz_yolu in dosyalar:
            videoyu_isle(ser, npz_yolu)
        ser.yaz(b"\x00")  # canlı kamera moduna dön
    finally:
        ser.kapat()
    print("Bitti. FPGA canlı kameraya döndü.")


if __name__ == "__main__":
    main()