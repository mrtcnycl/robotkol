"""
tools/ablasyon_test.py
Fiziksel Tang Nano 9K FPGA uzerinde tek tikla ablasyon deneyleri yapar:
  1) Secilen deneyin .fs bitstream'ini programmer_cli.exe ile karta yukler (SRAM, ~4 sn).
  2) Deneye ait agirlik dosyasini (16-bit, 12-bit veya 8-bit) USB'den 6 ms'de FPGA BSRAM'e yazar.
  3) Canli esmerkezli halkali "HAZIR MISIN?" ekranini acar (Space her pencereden algilanir).
  4) Space'e basinca 10 sn boyunca hem ham kareleri hem fiziksel FPGA kararlarini
     analiz/ablasyon/kayitlar/<deney_kodu>_YYYYMMDD_HHMMSS.npz olarak kaydeder
     (ayni deneyi birden fazla kez yaparsan ustune yazmaz, hepsini saklar).
"""
import ctypes
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fpga_baglanti_testi import SeriPort, com_portlarini_listele  # noqa: E402

PROJE = Path(__file__).resolve().parent.parent
BS_DIR = PROJE / "fpga" / "v2_usb" / "ablasyon" / "bitstreams"
ARSIV = PROJE / "analiz" / "model" / "arsiv"
KAYIT_DIR = PROJE / "analiz" / "ablasyon" / "kayitlar"
ROI = (90, 104, 230, 184)

# deney_kodu -> (gorunen_ad, fs_kod, model_bin)
DENEYLER = {
    "0_test":        ("0 - Test / Ayar (Tam Sistem)",    "tam_sistem", "v6_1_kose"),
    # Deney 1: Modul ablasyonu
    "d1_m0_temel":   ("Deney 1.1 - M0 Temel Ag",         "m0_temel",   "v6_1_kose"),
    "d1_m1_simetri": ("Deney 1.2 - M1 + Simetri",        "m1_simetri", "v6_1_kose"),
    "d1_m2_koyuluk": ("Deney 1.3 - M2 + Bagil Koyuluk",  "m2_koyuluk", "v6_1_kose"),
    "d1_m3_tam":     ("Deney 1.4 - M3 + Kose Kafesi",    "tam_sistem", "v6_1_kose"),
    # Deney 2: Bit genisligi ablasyonu
    "d2_b16":        ("Deney 2.1 - 16-bit Agirlik",      "tam_sistem", "v6_1_kose"),
    "d2_b12":        ("Deney 2.2 - 12-bit Agirlik",      "b12_bit",    "v6_1_kose_b12"),
    "d2_b8":         ("Deney 2.3 - 8-bit Agirlik",       "b8_bit",     "v6_1_kose_b8"),
    # Deney 3: Arama bolgesi (ROI) sekli ablasyonu
    "d3_dikdortgen": ("Deney 3.1 - Dikdortgen ROI (140x80)",  "tam_sistem", "v6_1_kose"),
    "d3_kare":       ("Deney 3.2 - Kare ROI (100x100)",       "s_kare",     "v6_1_kose"),
    "d3_baklava":    ("Deney 3.3 - Baklava ROI (140x80)",     "s_baklava",  "v6_1_kose"),
    "d3_yuvarlak":   ("Deney 3.4 - Daire ROI (Cap 104)",      "s_yuvarlak", "v6_1_kose"),
    # Deney 4: Parametre optimizasyonu
    "d4_x4":         ("Deney 4.1 - Bagil Koyuluk X=4",   "x4",         "v6_1_kose"),
    "d4_x6":         ("Deney 4.2 - Bagil Koyuluk X=6",   "x6",         "v6_1_kose"),
    "d4_x8":         ("Deney 4.3 - Bagil Koyuluk X=8",   "tam_sistem", "v6_1_kose"),
    "d4_x12":        ("Deney 4.4 - Bagil Koyuluk X=12",  "x12",        "v6_1_kose"),
    "d4_x16":        ("Deney 4.5 - Bagil Koyuluk X=16",  "x16",        "v6_1_kose"),
    "d4_w32":        ("Deney 4.6 - Kose Kafesi W=32",    "w32",        "v6_1_kose"),
    "d4_w40":        ("Deney 4.7 - Kose Kafesi W=40",    "w40",        "v6_1_kose"),
    "d4_w44":        ("Deney 4.8 - Kose Kafesi W=44",    "tam_sistem", "v6_1_kose"),
    "d4_w52":        ("Deney 4.9 - Kose Kafesi W=52",    "w52",        "v6_1_kose"),
    "d4_w60":        ("Deney 4.10 - Kose Kafesi W=60",   "w60",        "v6_1_kose"),
}


def programmer_bul():
    adaylar = [
        Path(r"C:\Gowin\Gowin_V1.9.11.03_Education_x64\Programmer\bin\programmer_cli.exe"),
        Path(r"C:\Gowin\Gowin_V1.9.11.01_Education_x64\Programmer\bin\programmer_cli.exe"),
    ]
    for p in adaylar:
        if p.exists():
            return str(p)
    for kok in Path(r"C:\Gowin").glob("*"):
        p = kok / "Programmer" / "bin" / "programmer_cli.exe"
        if p.exists():
            return str(p)
    raise SystemExit("HATA: programmer_cli.exe bulunamadi (C:\\Gowin).")


def fpga_yukle(fs_yolu: Path):
    cli = programmer_bul()
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON")}
    print(f"  [1/2] FPGA'ya yukleniyor: {fs_yolu.name} ...", flush=True)
    res = subprocess.run(
        [cli, "--device", "GW1NR-9C", "--run", "2", "--fsFile", str(fs_yolu)],
        env=env, capture_output=True, text=True
    )
    if res.returncode != 0 or "Finished" not in (res.stdout + res.stderr):
        print(res.stdout[-500:], res.stderr[-500:])
        raise SystemExit(f"HATA: FPGA yukleme basarisiz ({fs_yolu.name}).")
    time.sleep(0.35)
    print("        Yukleme tamam.", flush=True)


def roi_ciz(r, fs_kod="tam_sistem"):
    """FPGA'daki gercek ROI arama bolgesi seklini sari cizgiyle (640x480) cizer."""
    cx, cy = 160 * 2, 144 * 2
    if fs_kod == "s_kare":
        # 100x100 kare (dis: 110..210, 94..194)
        cv2.rectangle(r, (110 * 2, 94 * 2), (210 * 2, 194 * 2), (0, 220, 255), 2)
    elif fs_kod == "s_baklava":
        # 140x80 baklava / elmas (koseler: ust, sag, alt, sol)
        pts = np.array([[cx, 104 * 2], [230 * 2, cy], [cx, 184 * 2], [90 * 2, cy]], dtype=np.int32)
        cv2.polylines(r, [pts], True, (0, 220, 255), 2)
    elif fs_kod == "s_yuvarlak":
        # Cap 104 tam daire (r = 52 px -> ekranda 104 px)
        cv2.circle(r, (cx, cy), 52 * 2, (0, 220, 255), 2)
    else:
        # 140x80 dikdortgen
        cv2.rectangle(r, (ROI[0] * 2, ROI[1] * 2), (ROI[2] * 2, ROI[3] * 2), (0, 220, 255), 2)


def halka_ciz(r, bul, fx, fy, halkalar=True, fs_kod="tam_sistem"):
    if not bul:
        return
    fcx, fcy = fx * 2, fy * 2
    cv2.circle(r, (fcx, fcy), 8, (255, 0, 255), 2)
    cv2.ellipse(r, (fcx, fcy), (16, 12), 0, 0, 360, (0, 255, 200), 2)
    cv2.drawMarker(r, (fcx, fcy), (255, 255, 255), cv2.MARKER_CROSS, 10, 1)
    if halkalar:
        cv2.ellipse(r, (fcx, fcy), (50, 36), 0, 0, 360, (80, 220, 80), 1)
        for dx in (-28, -22, 22, 28):
            px = fcx + dx * 2
            if 0 <= px < 640:
                cv2.circle(r, (px, fcy), 3, (0, 255, 0), -1)
        if fcy + 40 < 480:
            cv2.circle(r, (fcx, fcy + 40), 3, (255, 220, 0), -1)
        if fcy + 52 < 480:
            cv2.circle(r, (fcx, fcy + 52), 4, (0, 165, 255), 1)


def calistir(deney_kodu: str, sure_sn: float = 10.0):
    if deney_kodu not in DENEYLER:
        raise SystemExit(f"Gecersiz deney kodu: {deney_kodu}")
    baslik, fs_kod, model_ad = DENEYLER[deney_kodu]
    fs_yol = BS_DIR / f"{fs_kod}.fs"
    bin_yol = ARSIV / f"{model_ad}.bin"
    if not fs_yol.exists():
        raise SystemExit(f"HATA: Bitstream eksik: {fs_yol}")
    if not bin_yol.exists():
        raise SystemExit(f"HATA: Agirlik dosyasi eksik: {bin_yol}")

    print(f"\n=== {baslik} ===")
    fpga_yukle(fs_yol)

    portlar = com_portlarini_listele()
    if not portlar:
        raise SystemExit("HATA: Tang Nano 9K COM portu bulunamadi.")
    port = portlar[0]

    KAYIT_DIR.mkdir(parents=True, exist_ok=True)
    ser = SeriPort(port)
    kareler, zamanlar, f_bul, f_x, f_y = [], [], [], [], []
    halkalar = True
    try:
        # 2) Agirliklari 6 ms'de USB'den FPGA BSRAM'e yukle
        ser.temizle()
        ser.yaz(b"\x00")
        time.sleep(0.05)
        ham = bin_yol.read_bytes()
        ser.temizle()
        ser.yaz(b"\x57\xA7" + ham[8:8 + 520])
        ack = ser.oku(8, sure_sn=1.0)
        if len(ack) != 8 or ack[0] != 0xAA or ack[1] != 0x55:
            raise SystemExit(f"HATA: FPGA USB agirlik onayi gelmedi ({bin_yol.name}).")
        ser.yaz(b"\x4E")
        time.sleep(0.05)
        print(f"  [2/2] Agirlik yuklendi ({bin_yol.name}, {port}).")
        print("  >>> HAZIR MISIN? Gozunu sari kutuya getir, hazir olunca BOSLUK (Space) bas!")
        print("      (H = halkalar ac/kapa | Q = cik / iptal)")

        _gaks = ctypes.windll.user32.GetAsyncKeyState if sys.platform == "win32" else None
        if _gaks:
            _gaks(0x20)

        # HAZIR MISIN bekleme ekrani
        pencere = "Ablasyon Canli Test (Tang Nano 9K)"
        basla = False
        while not basla:
            ser.temizle()
            ser.yaz(b"\xC6")
            veri = ser.oku(8 + 4800, sure_sn=1.0)
            if len(veri) != 8 + 4800 or veri[0] != 0xAA or veri[1] != 0x55:
                continue
            db = veri[2]
            bul = db & 1
            fx = (((db >> 1) & 1) << 8) | veri[3]
            fy = veri[4]
            k80 = np.frombuffer(veri[8:], dtype=np.uint8).reshape(60, 80)
            k = cv2.resize(k80, (160, 120), interpolation=cv2.INTER_LINEAR)
            roi_k = k[ROI[1] // 2:ROI[3] // 2, ROI[0] // 2:ROI[2] // 2]

            r = cv2.resize(cv2.cvtColor(k, cv2.COLOR_GRAY2BGR), (640, 480), interpolation=cv2.INTER_LINEAR)
            roi_ciz(r, fs_kod)
            halka_ciz(r, bul, fx, fy, halkalar, fs_kod)
            cv2.rectangle(r, (0, 0), (640, 36), (18, 18, 18), -1)
            dur = f"({fx},{fy})" if bul else "YOK"
            cv2.putText(r, f"HAZIR MISIN? {baslik} | Y={roi_k.mean():4.1f} | {dur}",
                        (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.44, (0, 255, 255), 1, cv2.LINE_AA)
            cv2.rectangle(r, (0, 452), (640, 480), (18, 18, 18), -1)
            cv2.putText(r, "BOSLUK (Space) = 10 sn Kaydi Baslat | H = Halka | Q = Cik",
                        (8, 471), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (200, 255, 200), 1, cv2.LINE_AA)
            cv2.imshow(pencere, r)
            tus = cv2.waitKey(1) & 0xFF
            space_global = bool(_gaks and (_gaks(0x20) & 0x8000))
            if tus in (32, 13) or space_global:
                basla = True
            elif tus in (ord("q"), ord("Q"), 27):
                print("  Cikis yapildi (kayit alinmadi).")
                return
            elif tus in (ord("h"), ord("H")):
                halkalar = not halkalar

        # 10 saniyelik canli kayit (ham kare + gercek FPGA karari)
        print(f"  >>> KAYIT BASLADI ({sure_sn:.0f} sn)...")
        t0 = time.perf_counter()
        while True:
            gecen = time.perf_counter() - t0
            if gecen >= sure_sn:
                break
            ser.temizle()
            ser.yaz(b"\xC6")
            veri = ser.oku(8 + 4800, sure_sn=1.0)
            if len(veri) != 8 + 4800 or veri[0] != 0xAA or veri[1] != 0x55:
                continue
            db = veri[2]
            bul = db & 1
            fx = (((db >> 1) & 1) << 8) | veri[3]
            fy = veri[4]
            k80 = np.frombuffer(veri[8:], dtype=np.uint8).reshape(60, 80)
            k = cv2.resize(k80, (160, 120), interpolation=cv2.INTER_LINEAR)
            kareler.append(k)
            zamanlar.append(gecen)
            f_bul.append(bul)
            f_x.append(fx)
            f_y.append(fy)

            roi_k = k[ROI[1] // 2:ROI[3] // 2, ROI[0] // 2:ROI[2] // 2]
            r = cv2.resize(cv2.cvtColor(k, cv2.COLOR_GRAY2BGR), (640, 480), interpolation=cv2.INTER_LINEAR)
            roi_ciz(r, fs_kod)
            halka_ciz(r, bul, fx, fy, halkalar, fs_kod)
            cv2.rectangle(r, (0, 0), (640, 36), (18, 18, 18), -1)
            cv2.putText(r, f"KAYIT: {baslik} | {sure_sn - gecen:4.1f}s | Y={roi_k.mean():4.1f}",
                        (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (0, 255, 160), 2, cv2.LINE_AA)
            cv2.rectangle(r, (0, 452), (640, 480), (18, 18, 18), -1)
            cv2.putText(r, f"FPGA: {fs_kod}.fs + {model_ad}.bin | Q = erken bitir",
                        (8, 471), cv2.FONT_HERSHEY_SIMPLEX, 0.40, (200, 220, 255), 1, cv2.LINE_AA)
            cv2.imshow(pencere, r)
            if (cv2.waitKey(1) & 0xFF) in (ord("q"), ord("Q"), 27):
                break
    finally:
        ser.kapat()
        cv2.destroyAllWindows()

    if not kareler:
        print("HATA: Hic kare alinamadi.")
        return

    dizi = np.stack(kareler)
    roi_tum = dizi[:, ROI[1] // 2:ROI[3] // 2, ROI[0] // 2:ROI[2] // 2]
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    yol = KAYIT_DIR / f"{deney_kodu}_{ts}.npz"
    np.savez_compressed(
        str(yol),
        kareler=dizi,
        zaman_sn=np.array(zamanlar, dtype=np.float32),
        fpga_bul=np.array(f_bul, dtype=np.uint8),
        fpga_x=np.array(f_x, dtype=np.int16),
        fpga_y=np.array(f_y, dtype=np.int16),
        deney_kodu=np.array(deney_kodu),
        fs_kod=np.array(fs_kod),
        model_ad=np.array(model_ad),
    )
    print(f"  KAYDEDILDI: {yol.relative_to(PROJE)} ({len(dizi)} kare, ort Y={roi_tum.mean():.1f}, std={roi_tum.std():.1f})")


def main():
    if len(sys.argv) < 2:
        print("Kullanim: python tools\\ablasyon_test.py <deney_kodu> [sure_sn]")
        print("Kodlar:", ", ".join(DENEYLER.keys()))
        sys.exit(1)
    sure = float(sys.argv[2]) if len(sys.argv) >= 3 else 10.0
    calistir(sys.argv[1], sure)


if __name__ == "__main__":
    main()
