"""
tools/ablasyon_tek_kayit.py
Tek bir 20 saniyelik gercek kamera kaydi alir, ardindan 17 fiziksel FPGA
ablasyon tasariminin TAMAMINI sirayla Tang Nano 9K uzerine yukleyip
birebir AYNI 40 gercek kareyi donanimda (HIL 0x5A 0xA5) kosturur.

Kullanim:
  python tools/ablasyon_tek_kayit.py kaydet [sure_sn=20]
  python tools/ablasyon_tek_kayit.py kostur [kare_sayisi=40] [kayit.npz]
"""
import csv
import ctypes
import sys
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ablasyon_hil_dogrula as hd  # noqa: E402
import ablasyon_test as at         # noqa: E402
from fpga_baglanti_testi import SeriPort, com_portlarini_listele  # noqa: E402

PROJE = Path(__file__).resolve().parent.parent
BS_DIR = PROJE / "fpga" / "v2_usb" / "ablasyon" / "bitstreams"
ARSIV = PROJE / "analiz" / "model" / "arsiv"
ABL_DIR = PROJE / "analiz" / "ablasyon"
KAYIT_DIR = ABL_DIR / "tek_kayit"
GORSEL_DIR = ABL_DIR / "tek_kayit_gorseller"
ROI = (90, 104, 230, 184)


def roi_ciz_kucuk(bgr, fs_kod: str, w: int, h: int):
    if fs_kod == "s_kare":
        cv2.rectangle(bgr, (int(110 * w / 320), int(94 * h / 240)),
                      (int(210 * w / 320), int(194 * h / 240)), (0, 210, 255), 1)
    elif fs_kod == "s_baklava":
        pts = np.array([
            [int(160 * w / 320), int(104 * h / 240)],
            [int(230 * w / 320), int(144 * h / 240)],
            [int(160 * w / 320), int(184 * h / 240)],
            [int(90 * w / 320),  int(144 * h / 240)],
        ], dtype=np.int32)
        cv2.polylines(bgr, [pts], True, (0, 210, 255), 1)
    elif fs_kod == "s_yuvarlak":
        cv2.circle(bgr, (int(160 * w / 320), int(144 * h / 240)),
                   int(52 * w / 320), (0, 210, 255), 1)
    else:
        cv2.rectangle(bgr, (int(ROI[0] * w / 320), int(ROI[1] * h / 240)),
                      (int(ROI[2] * w / 320), int(ROI[3] * h / 240)), (0, 210, 255), 1)


def cmd_kaydet(sure_sn: float = 20.0):
    """Duzeltilmis tam_sistem.fs ile tek 20 sn gercek kamera kaydi alir."""
    fs_yol = BS_DIR / "tam_sistem.fs"
    bin_yol = ARSIV / "v6_1_kose.bin"
    if not fs_yol.exists():
        raise SystemExit(f"HATA: {fs_yol} yok.")
    print(f"\n=== 20 SANIYELIK TEK ABLASYON KAYDI ({sure_sn:.0f} sn) ===")
    at.fpga_yukle(fs_yol)

    portlar = com_portlarini_listele()
    if not portlar:
        raise SystemExit("HATA: Tang Nano 9K COM portu bulunamadi.")
    port = portlar[0]

    KAYIT_DIR.mkdir(parents=True, exist_ok=True)
    ser = SeriPort(port)
    kareler, zamanlar, f_bul, f_x, f_y = [], [], [], [], []
    halkalar = True
    try:
        ser.temizle()
        ser.yaz(b"\x00")
        time.sleep(0.05)
        ham = bin_yol.read_bytes()
        ser.temizle()
        ser.yaz(b"\x57\xA7" + ham[8:8 + 520])
        ack = ser.oku(8, sure_sn=1.0)
        if len(ack) != 8 or ack[0] != 0xAA or ack[1] != 0x55:
            raise SystemExit("HATA: FPGA USB agirlik onayi gelmedi.")
        ser.yaz(b"\x4E")
        time.sleep(0.05)
        print(f"  [2/2] Agirlik yuklendi ({bin_yol.name}, {port}).")
        print("  >>> HAZIR MISIN? Gozunu sari kutuya getir, hazir olunca BOSLUK (Space) bas!")
        print("      Kayit boyunca ortaya, sola, saga, yukari, asagi dogal bak (20 sn).")

        _gaks = ctypes.windll.user32.GetAsyncKeyState if sys.platform == "win32" else None
        if _gaks:
            _gaks(0x20)

        pencere = "Ablasyon Tek Kayit - 20 sn (Tang Nano 9K)"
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
            at.roi_ciz(r, "tam_sistem")
            at.halka_ciz(r, bul, fx, fy, halkalar, "tam_sistem")
            cv2.rectangle(r, (0, 0), (640, 36), (18, 18, 18), -1)
            dur = f"({fx},{fy})" if bul else "YOK"
            cv2.putText(r, f"HAZIR MISIN? TEK KAYIT ({sure_sn:.0f} sn) | Y={roi_k.mean():4.1f} | {dur}",
                        (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (0, 255, 255), 1, cv2.LINE_AA)
            cv2.rectangle(r, (0, 452), (640, 480), (18, 18, 18), -1)
            cv2.putText(r, "BOSLUK (Space) = 20 sn Kaydi Baslat | H = Halka | Q = Iptal",
                        (8, 471), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (200, 255, 200), 1, cv2.LINE_AA)
            cv2.imshow(pencere, r)
            tus = cv2.waitKey(1) & 0xFF
            space_global = bool(_gaks and (_gaks(0x20) & 0x8000))
            if tus in (32, 13) or space_global:
                basla = True
            elif tus in (ord("q"), ord("Q"), 27):
                print("  Iptal edildi.")
                return
            elif tus in (ord("h"), ord("H")):
                halkalar = not halkalar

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
            at.roi_ciz(r, "tam_sistem")
            at.halka_ciz(r, bul, fx, fy, halkalar, "tam_sistem")
            cv2.rectangle(r, (0, 0), (640, 36), (18, 18, 18), -1)
            cv2.putText(r, f"KAYIT: {sure_sn - gecen:4.1f}s kaldi | {len(kareler)} kare | Y={roi_k.mean():4.1f}",
                        (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (0, 255, 160), 2, cv2.LINE_AA)
            cv2.rectangle(r, (0, 452), (640, 480), (18, 18, 18), -1)
            cv2.putText(r, "Orta / Sol / Sag / Yukari / Asagi dogal bak | Q = erken bitir",
                        (8, 471), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (200, 220, 255), 1, cv2.LINE_AA)
            cv2.imshow(pencere, r)
            if (cv2.waitKey(1) & 0xFF) in (ord("q"), ord("Q"), 27):
                break
    finally:
        ser.kapat()
        cv2.destroyAllWindows()

    if not kareler:
        raise SystemExit("HATA: Hic kare alinamadi.")

    dizi = np.stack(kareler)
    roi_tum = dizi[:, ROI[1] // 2:ROI[3] // 2, ROI[0] // 2:ROI[2] // 2]
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    yol = KAYIT_DIR / f"ana_kayit_{ts}.npz"
    np.savez_compressed(
        str(yol),
        kareler=dizi,
        zaman_sn=np.array(zamanlar, dtype=np.float32),
        canli_bul=np.array(f_bul, dtype=np.uint8),
        canli_x=np.array(f_x, dtype=np.int16),
        canli_y=np.array(f_y, dtype=np.int16),
    )
    print(f"  KAYDEDILDI: {yol.relative_to(PROJE)} ({len(dizi)} kare, ort Y={roi_tum.mean():.1f}, std={roi_tum.std():.1f})")


def izgara_40_ciz(kareler_160, kararlar, kod: str, aciklama: str, out_yol: Path):
    """40 kareyi (5x8) tek bir gorsel denetim tablosu olarak cizer."""
    n = len(kareler_160)
    cols = 5
    rows = (n + cols - 1) // cols
    w, h = 160, 120
    tuval = np.full((rows * (h + 20) + 32, cols * (w + 4) + 4, 3), 20, dtype=np.uint8)
    bul_say = sum(1 for b, _, _ in kararlar if b == 1)
    cv2.putText(
        tuval,
        f"{kod} | {aciklama} | Fiziksel FPGA HIL sinyal={bul_say}/{n}",
        (8, 21), cv2.FONT_HERSHEY_SIMPLEX, 0.46, (235, 235, 235), 1, cv2.LINE_AA
    )
    for k in range(n):
        r_i, c_i = divmod(k, cols)
        y0 = 32 + r_i * (h + 20)
        x0 = 4 + c_i * (w + 4)
        bgr = cv2.cvtColor(kareler_160[k], cv2.COLOR_GRAY2BGR)
        roi_ciz_kucuk(bgr, kod, w, h)
        b, px, py = kararlar[k]
        if b == 1:
            cx, cy = int(round(px * w / 320.0)), int(round(py * h / 240.0))
            cv2.circle(bgr, (cx, cy), 5, (255, 0, 255), 2)
            cv2.drawMarker(bgr, (cx, cy), (0, 255, 200), cv2.MARKER_CROSS, 8, 1)
            lbl = f"#{k+1:02d} ({px},{py})"
            renk = (0, 255, 200)
        else:
            lbl = f"#{k+1:02d} YOK"
            renk = (80, 90, 255)
        cv2.putText(tuval, lbl, (x0 + 3, y0 + 14), cv2.FONT_HERSHEY_SIMPLEX, 0.38, renk, 1, cv2.LINE_AA)
        tuval[y0 + 18:y0 + 18 + h, x0:x0 + w] = bgr
    cv2.imwrite(str(out_yol), tuval)


def cmd_kostur(kare_sayisi: int = 40, kayit_yolu: str = None):
    """Tek kayittan secilen N esit aralikli kareyi 17 FIZIKSEL FPGA tasarimindan gecirir."""
    if kayit_yolu:
        npz_yol = Path(kayit_yolu)
    else:
        dosyalar = sorted(KAYIT_DIR.glob("ana_kayit_*.npz"), key=lambda p: p.stat().st_mtime)
        if not dosyalar:
            raise SystemExit("HATA: Once 20 saniyelik kayit alin (analiz/ablasyon/tek_kayit/ bos).")
        npz_yol = dosyalar[-1]

    d = np.load(npz_yol)
    tum_kareler = d["kareler"]
    n_tum = len(tum_kareler)
    n_sec = min(kare_sayisi, n_tum)
    idx = np.linspace(0, n_tum - 1, n_sec, dtype=int)
    sec_160 = tum_kareler[idx]
    sec_320 = [cv2.resize(im, (320, 240), interpolation=cv2.INTER_NEAREST) for im in sec_160]
    roi_y = float(np.mean([im[ROI[1] // 2:ROI[3] // 2, ROI[0] // 2:ROI[2] // 2].mean() for im in sec_160]))
    print(f"\n=== 17 FIZIKSEL FPGA OTOMATIK HIL KOSTURMA ===")
    print(f"Kayit: {npz_yol.name} | Toplam={n_tum} kare -> Secilen={n_sec} kare | Ort ROI Y={roi_y:.1f}")

    GORSEL_DIR.mkdir(parents=True, exist_ok=True)
    # 17 bitstreamin hepsinin hazir oldugunu dogrula
    eksik = [kod for kod, _, _ in hd.TEST_LISTESI if not (BS_DIR / f"{kod}.fs").exists()]
    if eksik:
        raise SystemExit(f"HATA: Eksik bitstreamler var: {eksik}")

    sonuclar = {}
    satirlar = []
    t_bas = time.perf_counter()
    for t_i, (kod, ad, model_ad) in enumerate(hd.TEST_LISTESI, 1):
        fs_yol = BS_DIR / f"{kod}.fs"
        bin_yol = ARSIV / f"{model_ad}.bin"
        print(f"\n[{t_i:2d}/17] {kod:12s} | {ad} ({model_ad}.bin)", flush=True)
        at.fpga_yukle(fs_yol)
        ser, port = hd.port_ac()
        try:
            ser.yaz(b"\x00")
            time.sleep(0.05)
            ser.temizle()
            ham = bin_yol.read_bytes()
            ser.yaz(b"\x57\xA7" + ham[8:8 + 520])
            ack = ser.oku(8, sure_sn=1.5)
            if len(ack) != 8 or ack[0] != 0xAA or ack[1] != 0x55:
                raise RuntimeError(f"Agirlik ACK hatasi: {ack!r}")
            ser.yaz(b"\x4E")
            time.sleep(0.05)

            kararlar = []
            for im320 in sec_320:
                kararlar.append(hd.hil_kare_sor(ser, im320))
            ser.yaz(b"\x00")
        finally:
            ser.kapat()

        sonuclar[kod] = kararlar
        hata = sum(1 for b, _, _ in kararlar if b < 0)
        bul_say = sum(1 for b, _, _ in kararlar if b == 1)
        fark = 0
        if "tam_sistem" in sonuclar:
            ref = sonuclar["tam_sistem"]
            for (b1, x1, y1), (b2, x2, y2) in zip(kararlar, ref):
                if b1 != b2 or (b1 == 1 and (abs(x1 - x2) > 4 or abs(y1 - y2) > 4)):
                    fark += 1

        print(f"  -> Fiziksel FPGA sinyal: {bul_say:2d}/{n_sec} | RefFark={fark:2d}/{n_sec} | Hata={hata}", flush=True)
        izgara_40_ciz(sec_160, kararlar, kod, ad, GORSEL_DIR / f"{kod}_{n_sec}.png")
        satirlar.append({
            "kod": kod, "aciklama": ad, "model": model_ad,
            "kare_sayisi": n_sec, "roi_y": round(roi_y, 1),
            "ham_sinyal": bul_say, "yok": n_sec - bul_say - hata,
            "ref_fark": fark, "iletisim_hata": hata,
        })

    # Sonuclari NPZ + CSV olarak sakla
    kodlar = [k for k, _, _ in hd.TEST_LISTESI]
    mat = np.array([[sonuclar[k][i] for i in range(n_sec)] for k in kodlar], dtype=np.int16)
    out_npz = ABL_DIR / "tek_kayit_sonuclar.npz"
    np.savez_compressed(
        str(out_npz),
        kayit_adi=np.array(npz_yol.name),
        kare_idx=idx,
        kareler_160=sec_160,
        kodlar=np.array(kodlar),
        kararlar=mat,  # shape (17, n_sec, 3) -> (bul, x, y)
    )
    csv_yol = ABL_DIR / "tek_kayit_ozet.csv"
    with open(csv_yol, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(satirlar[0].keys()))
        w.writeheader()
        w.writerows(satirlar)
    print(f"\nTAMAMLANDI ({time.perf_counter() - t_bas:.1f} sn)!")
    print(f"  Sonuclar : {out_npz}")
    print(f"  Ozet CSV : {csv_yol}")
    print(f"  Gorseller: {GORSEL_DIR}")


def main():
    if len(sys.argv) < 2:
        print("Kullanim:")
        print("  python tools\\ablasyon_tek_kayit.py kaydet [sure_sn=20]")
        print("  python tools\\ablasyon_tek_kayit.py kostur [kare_sayisi=40] [kayit.npz]")
        sys.exit(1)
    komut = sys.argv[1].lower()
    if komut == "kaydet":
        sure = float(sys.argv[2]) if len(sys.argv) >= 3 else 20.0
        cmd_kaydet(sure)
    elif komut == "kostur":
        n = int(sys.argv[2]) if len(sys.argv) >= 3 else 40
        yol = sys.argv[3] if len(sys.argv) >= 4 else None
        cmd_kostur(n, yol)
    else:
        raise SystemExit(f"Bilinmeyen komut: {komut}")


if __name__ == "__main__":
    main()
