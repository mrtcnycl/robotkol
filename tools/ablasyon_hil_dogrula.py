"""
tools/ablasyon_hil_dogrula.py
Tum 17 ablasyon FPGA bitstream'ini fiziksel Tang Nano 9K uzerine sirayla yukler,
ilgili agirlik dosyasini (16-bit / 12-bit / 8-bit) USB'den yazar ve
gercek kaydedilmis kullanici goz fotograflari (100cm + 141cm orta0) uzerinde
HIL (0x5A 0xA5) ile gercek FPGA kararlarini dogrular.

Ciktilar:
  - analiz/ablasyon/hil_dogrulama.csv
  - analiz/ablasyon/hil_dogrulama_ozet.png  (gorsel kanit kolaji)
"""
import csv
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ablasyon_test as at  # noqa: E402
from fpga_baglanti_testi import SeriPort, com_portlarini_listele  # noqa: E402

PROJE = Path(__file__).resolve().parent.parent
BS_DIR = PROJE / "fpga" / "v2_usb" / "ablasyon" / "bitstreams"
ARSIV = PROJE / "analiz" / "model" / "arsiv"
OUT_DIR = PROJE / "analiz" / "ablasyon"
OUT_DIR.mkdir(parents=True, exist_ok=True)

# 17 benzersiz bitstream -> (kisa_ad, model_bin)
TEST_LISTESI = [
    ("tam_sistem", "Tam Sistem (M3/16b/Dikd/X8/W44)", "v6_1_kose"),
    ("m0_temel",   "M0 Temel Ag",                     "v6_1_kose"),
    ("m1_simetri", "M1 + Simetri",                    "v6_1_kose"),
    ("m2_koyuluk", "M2 + Koyuluk",                    "v6_1_kose"),
    ("b12_bit",    "12-bit Agirlik",                  "v6_1_kose_b12"),
    ("b8_bit",     "8-bit Agirlik",                   "v6_1_kose_b8"),
    ("s_kare",     "Sekil: Kare 100x100",             "v6_1_kose"),
    ("s_baklava",  "Sekil: Baklava",                  "v6_1_kose"),
    ("s_yuvarlak", "Sekil: Yuvarlak",                 "v6_1_kose"),
    ("x4",         "Param: X=4",                      "v6_1_kose"),
    ("x6",         "Param: X=6",                      "v6_1_kose"),
    ("x12",        "Param: X=12",                     "v6_1_kose"),
    ("x16",        "Param: X=16",                     "v6_1_kose"),
    ("w32",        "Param: W=32",                     "v6_1_kose"),
    ("w40",        "Param: W=40",                     "v6_1_kose"),
    ("w52",        "Param: W=52",                     "v6_1_kose"),
    ("w60",        "Param: W=60",                     "v6_1_kose"),
]


def test_karelerini_yukle():
    """100cm orta0 (10 kare) + 141cm orta0 (10 kare) = 20 gercek goz fotografi."""
    kayitlar = PROJE / "analiz" / "isik_testi" / "kayitlar"
    secilenler = []
    for pat, etiket in (
        ("100cm_yuzde25_orta0_*.npz", "100cm"),
        ("141cm_yuzde12_orta0_*.npz", "141cm"),
    ):
        dosyalar = sorted(kayitlar.glob(pat))
        assert dosyalar, f"Test kaydi bulunamadi: {pat}"
        d = np.load(dosyalar[-1])
        kareler = d["kareler"]
        idx = np.linspace(0, len(kareler) - 1, 10, dtype=int)
        for k, i in enumerate(idx):
            im = kareler[i]
            im320 = cv2.resize(im, (320, 240), interpolation=cv2.INTER_NEAREST) if im.shape != (240, 320) else im
            secilenler.append((f"{etiket}_{k+1}", im320))
    return secilenler


def port_ac():
    for _ in range(15):
        portlar = com_portlarini_listele()
        if portlar:
            try:
                ser = SeriPort(portlar[0])
                ser.temizle()
                return ser, portlar[0]
            except Exception:
                pass
        time.sleep(0.3)
    raise RuntimeError("FPGA COM portu bulunamadi!")


def hil_kare_sor(ser: SeriPort, kare320: np.ndarray):
    roi = np.ascontiguousarray(kare320[64:224, 32:288][:, ::-1]).tobytes()
    for _ in range(3):
        ser.temizle()
        ser.yaz(b"\x5A\xA5" + roi)
        ilk = ser.oku(8, sure_sn=2.0)
        if len(ilk) == 8 and ilk[0] == 0xAA:
            time.sleep(0.006)
            ser.yaz(b"\x54")
            cevap = ser.oku(8, sure_sn=1.0)
            if len(cevap) == 8 and cevap[0] == 0xAA and cevap[1] == 0x55:
                durum = cevap[2]
                bul = int(durum & 1)
                x = (((durum >> 1) & 1) << 8) | cevap[3]
                y = int(cevap[4])
                return bul, x, y
        time.sleep(0.05)
    return -1, 0, 0


def main():
    hedef = set(sys.argv[1:])
    kareler = test_karelerini_yukle()
    print(f"Yuklenen gercek test fotografi: {len(kareler)} kare (10x 100cm + 10x 141cm)")

    tum_sonuclar = {}
    satirlar = []
    ornek_idx = 2  # 100cm #3 (goz ortada acik)
    ornek_idx2 = 12  # 141cm #3

    for idx_t, (kod, ad, model_ad) in enumerate(TEST_LISTESI, 1):
        if hedef and kod not in hedef:
            continue
        fs_yol = BS_DIR / f"{kod}.fs"
        bin_yol = ARSIV / f"{model_ad}.bin"
        if not fs_yol.exists():
            print(f"[{idx_t:2d}/17] EKSIK: {fs_yol.name}")
            continue
        print(f"\n[{idx_t:2d}/17] {kod:12s} | {ad} ({model_ad}.bin)", flush=True)
        at.fpga_yukle(fs_yol)
        ser, port = port_ac()
        try:
            ser.yaz(b"\x00")
            time.sleep(0.05)
            ser.temizle()
            ham = bin_yol.read_bytes()
            ser.yaz(b"\x57\xA7" + ham[8:8 + 520])
            ack = ser.oku(8, sure_sn=1.5)
            if len(ack) != 8 or ack[0] != 0xAA or ack[1] != 0x55:
                raise RuntimeError(f"Agirlik ACK hatasi: {ack!r}")
            ser.yaz(b"\x4E")  # Yeni yontem
            time.sleep(0.05)

            kararlar = []
            for _, im320 in kareler:
                kararlar.append(hil_kare_sor(ser, im320))
            ser.yaz(b"\x00")
        finally:
            ser.kapat()

        tum_sonuclar[kod] = kararlar
        gecerli = [k for k in kararlar if k[0] >= 0]
        hata = sum(1 for k in kararlar if k[0] < 0)
        bul_list = [k for k in gecerli if k[0] == 1]
        bul_100 = sum(1 for k in kararlar[:10] if k[0] == 1)
        bul_141 = sum(1 for k in kararlar[10:] if k[0] == 1)
        ort_x = float(np.mean([k[1] for k in bul_list])) if bul_list else 0.0
        ort_y = float(np.mean([k[2] for k in bul_list])) if bul_list else 0.0
        std_x = float(np.std([k[1] for k in bul_list])) if bul_list else 0.0
        std_y = float(np.std([k[2] for k in bul_list])) if bul_list else 0.0

        fark = 0
        if "tam_sistem" in tum_sonuclar:
            ref = tum_sonuclar["tam_sistem"]
            for (b1, x1, y1), (b2, x2, y2) in zip(kararlar, ref):
                if b1 != b2 or (b1 == 1 and (abs(x1 - x2) > 4 or abs(y1 - y2) > 4)):
                    fark += 1

        print(
            f"  -> Bulundu: {len(bul_list):2d}/20 (100cm={bul_100:2d}/10, 141cm={bul_141:2d}/10) | "
            f"Ort=({ort_x:5.1f},{ort_y:5.1f}) std=({std_x:4.1f},{std_y:4.1f}) | "
            f"RefFark={fark:2d}/20 | IletisimHata={hata}",
            flush=True,
        )
        satirlar.append({
            "kod": kod, "ad": ad, "model": model_ad,
            "bul_20": len(bul_list), "bul_100cm": bul_100, "bul_141cm": bul_141,
            "ort_x": round(ort_x, 1), "ort_y": round(ort_y, 1),
            "std_x": round(std_x, 1), "std_y": round(std_y, 1),
            "ref_fark_20": fark, "iletisim_hata": hata,
            "ornek100": f"{kararlar[ornek_idx]}",
            "ornek141": f"{kararlar[ornek_idx2]}",
        })

    if satirlar:
        csv_yol = OUT_DIR / "hil_dogrulama.csv"
        with open(csv_yol, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(satirlar[0].keys()))
            w.writeheader()
            w.writerows(satirlar)
        print(f"\nCSV yazildi: {csv_yol}")

        # Gorsel kanit kolaji (her varyant icin 100cm ve 141cm ornek karesi yan yana)
        hucre_w, hucre_h = 160, 120
        satir_say = len(satirlar)
        tuval = np.full((satir_say * (hucre_h + 20) + 30, hucre_w * 2 + 240, 3), 24, dtype=np.uint8)
        cv2.putText(tuval, "Fiziksel Tang Nano 9K HIL Dogrulama (Sol: 100cm, Sag: 141cm)",
                    (10, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (230, 230, 230), 1, cv2.LINE_AA)
        for r_i, s in enumerate(satirlar):
            kod = s["kod"]
            y0 = 30 + r_i * (hucre_h + 20)
            cv2.putText(tuval, f"{kod}", (8, y0 + 26), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 235, 255), 1, cv2.LINE_AA)
            cv2.putText(tuval, f"100cm:{s['bul_100cm']}/10  141cm:{s['bul_141cm']}/10",
                        (8, y0 + 50), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (210, 210, 210), 1, cv2.LINE_AA)
            cv2.putText(tuval, f"Ort:({s['ort_x']},{s['ort_y']})",
                        (8, y0 + 72), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (170, 230, 170), 1, cv2.LINE_AA)
            cv2.putText(tuval, f"RefFark:{s['ref_fark_20']}/20",
                        (8, y0 + 94), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (180, 180, 255), 1, cv2.LINE_AA)

            for c_i, k_idx in enumerate((ornek_idx, ornek_idx2)):
                im320 = kareler[k_idx][1]
                kucuk = cv2.resize(im320, (hucre_w, hucre_h), interpolation=cv2.INTER_AREA)
                bgr = cv2.cvtColor(kucuk, cv2.COLOR_GRAY2BGR)
                b, x, y = tum_sonuclar[kod][k_idx]
                if b == 1:
                    cv2.circle(bgr, (x // 2, y // 2), 6, (255, 0, 255), 2)
                    cv2.drawMarker(bgr, (x // 2, y // 2), (0, 255, 200), cv2.MARKER_CROSS, 8, 1)
                    cv2.putText(bgr, f"({x},{y})", (4, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (0, 255, 200), 1)
                else:
                    cv2.putText(bgr, "YOK", (4, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (80, 80, 255), 1)
                x0 = 235 + c_i * (hucre_w + 4)
                tuval[y0:y0 + hucre_h, x0:x0 + hucre_w] = bgr
        png_yol = OUT_DIR / "hil_dogrulama_ozet.png"
        cv2.imwrite(str(png_yol), tuval)
        print(f"Gorsel kolaj yazildi: {png_yol}")


if __name__ == "__main__":
    main()
