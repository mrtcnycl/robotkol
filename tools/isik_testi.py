# tools/isik_testi.py
# Amaç: HİLESİZ, KİLİTLİ LED AMPUL + ELEKTRİK BANDI + YÖNLÜ IŞIK (ÖN/SAĞ/SOL) TESTİ.
#
# Bu klasör (analiz\isik_testi) eğitim betiklerinden TAMAMEN İZOLEDİR:
#   - Yeni model eğitilirken bu kayıtlar ASLA okunmaz (sıfır veri sızıntısı).
#   - Etiketleme %100 KÖR yapılır (ekranda hiçbir model tahmini gösterilmez).
#   - Ölçümde aynı kilitli kareler üzerinde:
#       * Eski kural tabanlı yöntem,
#       * v5_mevcut (arşivdeki eski SD model),
#       * v6_...    (yeni eğiteceğimiz SD model)
#     SHA-256 kimlikleriyle, parlaklık/kontrast ve tüm 5 metrikle (isabet, yakın,
#     yanlış yer, kaçırma, yanlış alarm + aday-ilk4) şeffaf biçimde kıyaslanır.
#
# Kullanım (proje klasöründen):
#   python tools\isik_testi.py kaydet 0bant_on 15          -> 15 sn kayıt (monitör gerekmez)
#   python tools\isik_testi.py kaydet 3bant_on 15
#   python tools\isik_testi.py kaydet 3bant_sag 15
#   python tools\isik_testi.py kaydet 3bant_sol 15
#   python tools\isik_testi.py kaydet tam_kapali 15
#   python tools\isik_testi.py etiketle                    -> tüm kademeleri kör etiketle
#   python tools\isik_testi.py olc                         -> arşivdeki tüm modelleri kıyasla
#   python tools\isik_testi.py olc --fpga                  -> fiziksel FPGA (SD karttaki model) ile de ölç

import csv
import ctypes
import sys
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eski_yontem_sim as sim      # noqa: E402
import egit_v6_1 as v61            # noqa: E402
import model_hazirla as model      # noqa: E402
import olc                         # noqa: E402
import sd_model_yukle as sdm       # noqa: E402
import yeni_yontem as yeni         # noqa: E402
from fpga_baglanti_testi import SeriPort, com_portlarini_listele  # noqa: E402

PROJE = Path(__file__).resolve().parent.parent
TEST_KOK = PROJE / "analiz" / "isik_testi"
KAYIT_DIR = TEST_KOK / "kayitlar"
ETIKET_DIR = TEST_KOK / "etiketler"
ROI = (90, 104, 230, 184)


def port_bul():
    portlar = com_portlarini_listele()
    if "COM4" in portlar:
        return "COM4"
    return portlar[0] if portlar else None


def _halka_ciz(r, bul, fx, fy, yeni_mod, halkalar=True):
    """Canlı önizlemeye fiziksel FPGA'nın eşmerkezli halkalarını çizer (ham kaydı bozmaz)."""
    if not bul:
        return
    fcx, fcy = fx * 2, fy * 2
    renk_ic = (255, 0, 255) if yeni_mod else (0, 255, 0)
    renk_orta = (0, 255, 200) if yeni_mod else (120, 255, 120)
    cv2.circle(r, (fcx, fcy), 8, renk_ic, 2)
    cv2.ellipse(r, (fcx, fcy), (16, 12), 0, 0, 360, renk_orta, 2)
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


def _usb_model_sec(ser, dosya_ad: str):
    p = PROJE / "analiz" / "model" / "arsiv" / f"{dosya_ad}.bin"
    if not p.exists():
        return None
    ham = p.read_bytes()
    ser.temizle()
    ser.yaz(b"\x57\xA7" + ham[8:8 + 520])
    ack = ser.oku(8, sure_sn=1.0)
    if len(ack) == 8 and ack[0] == 0xAA and ack[1] == 0x55:
        ser.yaz(b"\x4E")
        return dosya_ad
    return None


def cmd_kaydet(kademe_adi: str, sure_sn: float = 10.0):
    port = port_bul()
    if port is None:
        print("HATA: COM portu yok. Tang Nano 9K USB kablosunu tak.")
        sys.exit(1)
    KAYIT_DIR.mkdir(parents=True, exist_ok=True)
    ad = f"{kademe_adi}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    ser = SeriPort(port)
    kareler, zamanlar = [], []
    aktif_etiket = "YENI (v6.1)"
    halkalar = True
    try:
        ser.temizle()
        ser.yaz(b"\x00")
        time.sleep(0.05)
        if _usb_model_sec(ser, "v6_1_kose"):
            aktif_etiket = "YENI (v6.1)"
        ser.yaz(b"\x4E")
        time.sleep(0.05)

        print(f"\n[KİLİTLİ TEST KAYDI] Kademe: {kademe_adi} ({sure_sn:.0f} sn, {port})")
        print("  Canlı pencere açıldı. Gözünü sarı kutuya getir.")
        print("  >>> HAZIR MISIN? Hazır olunca BOŞLUK (Space) veya ENTER bas -> kayıt başlasın!")
        print("  (Önizlemede: 1=ESKİ v5.1 | 4=YENİ v6.1 | H=halka | Q=iptal)")

        # 1) HAZIR MISIN bekleme ekranı (kullanıcı Boşluk/Enter basana kadar canlı halkalarla bekler)
        # Odak CMD penceresinde kalsa bile Space (VK_SPACE=0x20) her yerden algılanır!
        _gaks = ctypes.windll.user32.GetAsyncKeyState if sys.platform == "win32" else None
        if _gaks:
            _gaks(0x20)  # eski Space durumunu temizle
        basla = False
        while not basla:
            ser.temizle()
            ser.yaz(b"\xC6")
            veri = ser.oku(8 + 4800, sure_sn=1.0)
            if len(veri) != 8 + 4800 or veri[0] != 0xAA or veri[1] != 0x55:
                continue
            db = veri[2]
            bul = db & 1
            yeni_m = (db >> 3) & 1
            fx = (((db >> 1) & 1) << 8) | veri[3]
            fy = veri[4]
            k80 = np.frombuffer(veri[8:], dtype=np.uint8).reshape(60, 80)
            k = cv2.resize(k80, (160, 120), interpolation=cv2.INTER_LINEAR)
            roi_k = k[ROI[1] // 2:ROI[3] // 2, ROI[0] // 2:ROI[2] // 2]

            r = cv2.resize(cv2.cvtColor(k, cv2.COLOR_GRAY2BGR), (640, 480), interpolation=cv2.INTER_LINEAR)
            cv2.rectangle(r, (ROI[0] * 2, ROI[1] * 2), (ROI[2] * 2, ROI[3] * 2), (0, 220, 255), 1)
            _halka_ciz(r, bul, fx, fy, yeni_m, halkalar)
            cv2.rectangle(r, (0, 0), (640, 36), (18, 18, 18), -1)
            cv2.putText(r, f"HAZIR MISIN? [{kademe_adi}]  Y={roi_k.mean():4.1f}  std={roi_k.std():4.1f}  ({aktif_etiket})",
                        (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (0, 255, 255), 1, cv2.LINE_AA)
            cv2.rectangle(r, (0, 452), (640, 480), (18, 18, 18), -1)
            cv2.putText(r, "BOSLUK (Space) = Kaydi Baslat | 1=ESKI(v5.1) 4=YENI(v6.1) H=Halka Q=Iptal",
                        (8, 471), cv2.FONT_HERSHEY_SIMPLEX, 0.40, (200, 255, 200), 1, cv2.LINE_AA)
            cv2.imshow("Kilitli Isik Testi (ESKI vs YENI)", r)
            tus = cv2.waitKey(1) & 0xFF
            space_global = bool(_gaks and (_gaks(0x20) & 0x8000))
            if tus in (32, 13) or space_global:
                basla = True
            elif tus in (ord("q"), ord("Q"), 27):
                print("İptal edildi.")
                return
            elif tus == ord("1"):
                if _usb_model_sec(ser, "v5_1_eski"):
                    aktif_etiket = "ESKI (v5.1)"
            elif tus == ord("4"):
                if _usb_model_sec(ser, "v6_1_kose"):
                    aktif_etiket = "YENI (v6.1)"
            elif tus in (ord("h"), ord("H")):
                halkalar = not halkalar

        # 2) KAYIT AŞAMASI (ham gri kareler kaydedilir; ekranda halkalar görünmeye devam eder)
        print(">>> KAYIT BAŞLADI (ilk 2/3 açık göz, son 1/3 gözünü KAPAT).")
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
            yeni_m = (db >> 3) & 1
            fx = (((db >> 1) & 1) << 8) | veri[3]
            fy = veri[4]
            k80 = np.frombuffer(veri[8:], dtype=np.uint8).reshape(60, 80)
            k = cv2.resize(k80, (160, 120), interpolation=cv2.INTER_LINEAR)
            kareler.append(k)
            zamanlar.append(gecen)

            roi_k = k[ROI[1] // 2:ROI[3] // 2, ROI[0] // 2:ROI[2] // 2]
            r = cv2.resize(cv2.cvtColor(k, cv2.COLOR_GRAY2BGR), (640, 480), interpolation=cv2.INTER_LINEAR)
            cv2.rectangle(r, (ROI[0] * 2, ROI[1] * 2), (ROI[2] * 2, ROI[3] * 2), (0, 220, 255), 1)
            _halka_ciz(r, bul, fx, fy, yeni_m, halkalar)
            kapali_asama = gecen >= sure_sn * 0.67
            asama = "GOZUNU KAPAT!" if kapali_asama else "ACIK GOZ (saga-sola bak)"
            renk_ust = (0, 110, 255) if kapali_asama else (0, 255, 160)
            cv2.rectangle(r, (0, 0), (640, 36), (18, 18, 18), -1)
            cv2.putText(r, f"KAYIT [{kademe_adi}] {sure_sn - gecen:4.1f}s | Y={roi_k.mean():4.1f} | {asama}",
                        (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.48, renk_ust, 2, cv2.LINE_AA)
            cv2.rectangle(r, (0, 452), (640, 480), (18, 18, 18), -1)
            cv2.putText(r, f"Canli: {aktif_etiket} | Ham kare kaydediliyor (ESKI & YENI ayni karede olculecek) | Q=bitir",
                        (6, 471), cv2.FONT_HERSHEY_SIMPLEX, 0.36, (200, 220, 255), 1, cv2.LINE_AA)
            cv2.imshow("Kilitli Isik Testi (ESKI vs YENI)", r)
            if (cv2.waitKey(1) & 0xFF) in (ord("q"), ord("Q"), 27):
                break
    finally:
        ser.kapat()
        cv2.destroyAllWindows()

    if not kareler:
        print("HATA: Hiç kare alınamadı.")
        sys.exit(1)

    dizi = np.stack(kareler)
    roi_tum = dizi[:, ROI[1] // 2:ROI[3] // 2, ROI[0] // 2:ROI[2] // 2]
    yol = KAYIT_DIR / f"{ad}.npz"
    np.savez_compressed(str(yol), kareler=dizi, zaman_sn=np.array(zamanlar, dtype=np.float32),
                        kademe=np.array(kademe_adi))
    print(f"Kaydedildi: {yol.relative_to(PROJE)} ({len(dizi)} kare, ROI ort Y={roi_tum.mean():.1f}, std={roi_tum.std():.1f})")


def cmd_etiketle(filtre=""):
    ETIKET_DIR.mkdir(parents=True, exist_ok=True)
    dosyalar = sorted(p for p in KAYIT_DIR.glob("*.npz") if p.stem.startswith(filtre))
    if not dosyalar:
        print("HATA: analiz\\isik_testi\\kayitlar içinde kayıt yok.")
        sys.exit(1)

    print("KÖR ETİKETLEME (model tahmini GİZLİ):")
    print("  Sol tık = göz bebeği | Enter/Boşluk = onayla | Y = göz yok/kapalı | B = geri | Q = kaydet & çık")

    for yol in dosyalar:
        et_yol = ETIKET_DIR / f"{yol.stem}.csv"
        kareler = np.load(str(yol))["kareler"]
        # Her 2 kareden 1'ini etiketle (hızlı ve dengeli)
        indisler = list(range(0, len(kareler), 2))
        mevcut = {}
        if et_yol.exists():
            with open(et_yol, encoding="utf-8") as f:
                for s in csv.DictReader(f):
                    mevcut[int(s["kare_no"])] = (int(s["durum"]), int(s["x"]), int(s["y"]))

        tik = [None]

        def fare(ev, x, y, flags, param):
            if ev == cv2.EVENT_LBUTTONDOWN:
                tik[0] = (x // 2, y // 2)  # 640x480 -> 320x240

        pencere = f"Kor Etiketleme: {yol.stem}"
        cv2.namedWindow(pencere)
        cv2.setMouseCallback(pencere, fare)

        i = 0
        while i < len(indisler) and indisler[i] in mevcut:
            i += 1
        if i >= len(indisler):
            print(f"   (tamam) {yol.stem}: {len(mevcut)}/{len(indisler)} etiketli")
            cv2.destroyWindow(pencere)
            continue

        cik = False
        while i < len(indisler):
            kno = indisler[i]
            k = kareler[kno]
            k320 = np.repeat(np.repeat(k, 2, axis=0), 2, axis=1) if k.shape[0] == 120 else k
            tik[0] = None
            while True:
                r = cv2.resize(cv2.cvtColor(k320, cv2.COLOR_GRAY2BGR), (640, 480), interpolation=cv2.INTER_NEAREST)
                cv2.rectangle(r, (ROI[0] * 2, ROI[1] * 2), (ROI[2] * 2, ROI[3] * 2), (0, 220, 255), 1)
                if tik[0] is not None:
                    cv2.circle(r, (tik[0][0] * 2, tik[0][1] * 2), 6, (0, 255, 0), 2)
                cv2.rectangle(r, (0, 0), (640, 30), (0, 0, 0), -1)
                cv2.putText(r, f"{yol.stem}  [{i + 1}/{len(indisler)}] kare#{kno} | Tik+Enter | Y=YOK | B=Geri | Q=Cik",
                            (8, 21), cv2.FONT_HERSHEY_SIMPLEX, 0.44, (255, 255, 255), 1)
                cv2.imshow(pencere, r)
                tus = cv2.waitKey(30) & 0xFF
                if tus in (ord("q"), ord("Q"), 27):
                    cik = True
                    break
                elif tus in (ord("y"), ord("Y")):
                    mevcut[kno] = (0, -1, -1)
                    i += 1
                    break
                elif tus in (ord("b"), ord("B")):
                    i = max(0, i - 1)
                    break
                elif tus in (13, 32) and tik[0] is not None:
                    mevcut[kno] = (1, tik[0][0], tik[0][1])
                    i += 1
                    break
            if cik:
                break

        cv2.destroyWindow(pencere)
        with open(et_yol, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["kare_no", "durum", "x", "y"])
            for k_no in sorted(mevcut):
                d, x, y = mevcut[k_no]
                w.writerow([k_no, d, x, y])
        print(f"   Kaydedildi: {et_yol.relative_to(PROJE)} ({len(mevcut)} etiket)")
        if cik:
            break


def kaydi_tara(npz_yolu: Path, etiketler: dict):
    """Bir kilitli kayıtta v6.1 FPGA donanım zincirini (aday_secici_v2) birebir çıkarır."""
    veri = np.load(str(npz_yolu))
    kareler = veri["kareler"]
    d = sim.yeni_durum()
    eski = {}
    aday_harita = {}
    parlakliklar, kontrastlar = [], []
    for i, k in enumerate(kareler):
        k320 = cv2.resize(k, (320, 240), interpolation=cv2.INTER_LINEAR) if k.shape[0] != 240 else k
        v, x, y, _ = sim.kare_isle(k320, d)
        if i in etiketler:
            eski[i] = (v, x, y)
            aday_harita[i] = v61.aday_secici_v2_py(d["S"])
            roi_k = k320[ROI[1]:ROI[3], ROI[0]:ROI[2]]
            parlakliklar.append(float(roi_k.mean()))
            kontrastlar.append(float(roi_k.std()))
    return eski, aday_harita, float(np.mean(parlakliklar)), float(np.mean(kontrastlar))


def fpga_hil_tara(npz_yolu: Path, etiketler: dict, bin_yolu: Path = None):
    """Fiziksel FPGA (USB HIL) üzerinden belirtilen modeli 6 ms'de yükleyip gerçek donanım kararlarını toplar."""
    port = port_bul()
    if port is None:
        raise SystemExit("HATA: --fpga için Tang Nano 9K USB'den bağlı olmalı.")
    kareler = np.load(str(npz_yolu))["kareler"]
    ser = SeriPort(port)
    sonuc = {}
    try:
        ser.temizle()
        ser.yaz(b"\x00")
        time.sleep(0.05)
        if bin_yolu is not None:
            ham = bin_yolu.read_bytes()
            ser.temizle()
            ser.yaz(b"\x57\xA7" + ham[8:8 + 520])
            ack = ser.oku(8, sure_sn=1.0)
            if len(ack) != 8 or ack[0] != 0xAA or ack[1] != 0x55:
                raise SystemExit(f"HATA: FPGA USB ağırlık yükleme onayı alınamadı ({bin_yolu.name}).")
        ser.yaz(b"\x4E")  # YENİ yöntem
        time.sleep(0.03)
        for i, k in enumerate(kareler):
            if i not in etiketler:
                continue
            k320 = cv2.resize(k, (320, 240), interpolation=cv2.INTER_LINEAR) if k.shape[0] != 240 else k
            hil_k = k320[64:224, 32:288][:, ::-1]
            ser.temizle()
            ser.yaz(b"\x5A\xA5" + hil_k.tobytes())
            _ack = ser.oku(8, sure_sn=1.5)
            time.sleep(0.004)
            ser.temizle()
            ser.yaz(b"\x54")
            p = ser.oku(8, sure_sn=0.8)
            if len(p) == 8 and p[0] == 0xAA and p[1] == 0x55:
                db = p[2]
                b = db & 1
                x = (((db >> 1) & 1) << 8) | p[3]
                y = p[4]
                sonuc[i] = (b, x, y) if b else (0, -1, -1)
    finally:
        ser.yaz(b"\x00")
        ser.kapat()
    return sonuc


def satir_yaz(ad, mean_y, std_y, aday_orani, say, hatalar):
    var = say["isabet"] + say["yakin"] + say["yanlis_yer"] + say["kacirma"]
    yok = say["yanlis_alarm"] + say["dogru_red"]
    p = lambda n, t: f"%{100 * n / t:5.1f}" if t else "   -  "
    med = f"{np.median(hatalar):4.1f}px" if hatalar else "  -   "
    print(f"  {ad:24s} | Y={mean_y:5.1f} s={std_y:4.1f} | aday={aday_orani:5.1f}% | "
          f"isabet {p(say['isabet'], var)} | yakin {p(say['yakin'], var)} | "
          f"yanlis {p(say['yanlis_yer'], var)} | kacir {p(say['kacirma'], var)} | "
          f"y.alrm {p(say['yanlis_alarm'], yok)} | med {med}")


def cmd_olc(model_yollari, fpga_mod=False):
    et_dosyalar = sorted(ETIKET_DIR.glob("*.csv"))
    if not et_dosyalar:
        print("HATA: analiz\\isik_testi\\etiketler içinde etiket yok. Önce kaydet + etiketle çalıştır.")
        sys.exit(1)

    modeller = []
    varsayilan = [("ESKI (v5.1)", "v5_1_eski"), ("YENI (v6.1)", "v6_1_kose")]
    if model_yollari:
        for m in model_yollari:
            p = Path(m)
            if not p.exists():
                p = PROJE / "analiz" / "model" / "arsiv" / f"{m}.bin"
            ok, msj, b = sdm.agirlik_dogrula(p)
            if not ok:
                raise SystemExit(f"Geçersiz model ({m}): {msj}")
            modeller.append((p.stem, sdm.bin_to_dict(p), b["sha256"], p))
    else:
        for etiket_ad, dosya_ad in varsayilan:
            p = PROJE / "analiz" / "model" / "arsiv" / f"{dosya_ad}.bin"
            ok, msj, b = sdm.agirlik_dogrula(p)
            if ok:
                modeller.append((etiket_ad, sdm.bin_to_dict(p), b["sha256"], p))

    print("=== KİLİTLİ LED AMPUL IŞIK TESTİ — ESKİ (v5.1) vs YENİ (v6.1) ===")
    for ad, _, sha, _ in modeller:
        print(f"  Model: {ad:24s}  SHA-256={sha[:16]}")
    print()

    toplamlar = {}
    for ad, _, _, _ in modeller:
        toplamlar[ad] = (dict(isabet=0, yakin=0, yanlis_yer=0, kacirma=0, yanlis_alarm=0, dogru_red=0), [])
        if fpga_mod:
            toplamlar[f"{ad} [FPGA]"] = (dict(isabet=0, yakin=0, yanlis_yer=0, kacirma=0, yanlis_alarm=0, dogru_red=0), [])

    tum_var = tum_listede = 0
    for et_yol in et_dosyalar:
        npz_yol = KAYIT_DIR / f"{et_yol.stem}.npz"
        if not npz_yol.exists():
            continue
        etiketler = olc.etiketleri_oku(et_yol)
        _, aday_h, my, sy = kaydi_tara(npz_yol, etiketler)

        var_k = [k for k, v in etiketler.items() if v[0] == 1]
        listede = sum(
            any(np.hypot(a[1] - etiketler[k][1], a[2] - etiketler[k][2]) <= 12 for a in aday_h[k])
            for k in var_k if k in aday_h
        )
        aday_or = 100.0 * listede / max(len(var_k), 1)
        tum_var += len(var_k)
        tum_listede += listede

        print(f"[{et_yol.stem}]  (acik={len(var_k)}, kapali={len(etiketler) - len(var_k)})")
        for ad, q, _, bin_p in modeller:
            karar = {}
            for k, slots in aday_h.items():
                b, x, y = v61.karar_v3_tamsayi(slots, q)
                karar[k] = (1, x, y) if b else (0, -1, -1)
            say_m, hat_m, _ = olc.puanla(etiketler, karar)
            satir_yaz(ad, my, sy, aday_or, say_m, hat_m)
            for k in say_m:
                toplamlar[ad][0][k] += say_m[k]
            toplamlar[ad][1].extend(hat_m)

            if fpga_mod:
                hil_k = fpga_hil_tara(npz_yol, etiketler, bin_p)
                say_f, hat_f, _ = olc.puanla(etiketler, hil_k)
                esles = sum(1 for k in etiketler if hil_k.get(k) == karar.get(k))
                satir_yaz(f"{ad} [FPGA {esles}/{len(etiketler)}]", my, sy, aday_or, say_f, hat_f)
                for k in say_f:
                    toplamlar[f"{ad} [FPGA]"][0][k] += say_f[k]
                toplamlar[f"{ad} [FPGA]"][1].extend(hat_f)
        print()

    if len(et_dosyalar) > 1:
        print("=== TÜM KADEMELER TOPLAMI ===")
        genel_aday = 100.0 * tum_listede / max(tum_var, 1)
        for ad, (say, hat) in toplamlar.items():
            satir_yaz(ad, 0.0, 0.0, genel_aday, say, hat)


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return
    komut = args[0].lower()
    if komut == "kaydet" and len(args) >= 2:
        sure = float(args[2]) if len(args) >= 3 else 15.0
        cmd_kaydet(args[1], sure)
    elif komut == "etiketle":
        cmd_etiketle(args[1] if len(args) >= 2 else "")
    elif komut == "olc":
        fpga = "--fpga" in args
        modeller = [a for a in args[1:] if not a.startswith("--")]
        cmd_olc(modeller, fpga_mod=fpga)
    else:
        print("Hatalı kullanım.\n" + __doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
