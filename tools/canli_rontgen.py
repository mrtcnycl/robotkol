# tools/canli_rontgen.py
# Amaç: HDMI monitör olmadan, bilgisayar ekranında FPGA'nın göz bebeği taramasını
#       "RÖNTGEN" görünümüyle canlı izlemek (veya kayıt/resim üzerinde incelemek).
#
# Ekranda çizilenler (tamamı FPGA donanımıyla bit-birebir aynı hesap):
#   - Sarı kutu         : Arama alanı (ROI: 90..230 x 104..184)
#   - Kazanan aday (#1) :
#       * İç küçük disk halkası   (~8 px, açık renk gözler için)
#       * Büyük disk elipsi       (16x12 px, koyu gözler için)
#       * Dış çevre / göz akı     (±22/±28 px yatay, +20 px alt noktalar + halka)
#       * Kaş kontrol noktası     (+26 px alt, turuncu nokta)
#       * Sinir ağı puanı         (z >= 0 ise yeşil/mor, z < 0 ise kırmızı)
#   - Diğer 3 aday (#2..#4) :
#       * İnce turuncu/gri daireler + kendi z puanları (kaş/kirpik kaç puan aldı görülür)
#   - Üst bilgi çubuğu  : Parlaklık (mean Y), Kontrast (std Y), aday sayısı, karar, model SHA-256
#
# Kullanım (proje klasöründen):
#   python tools\canli_rontgen.py                                  -> canlı USB izleme (160x120)
#   python tools\canli_rontgen.py --hizli                          -> hızlı canlı izleme (80x60, ~18 FPS)
#   python tools\canli_rontgen.py --model v5_mevcut                -> belirli arşiv modeliyle röntgen
#   python tools\canli_rontgen.py --kayit analiz\isik_testi\...npz -> kayıt üzerinden çevrimdışı inceleme
#   python tools\canli_rontgen.py --resim foto.png --png cikti.png -> tek resimden röntgen PNG üret
#
# Canlı pencere tuşları:
#   1 = FPGA'ya USB'den v5.1 (eski)  |  2 = v5.2 (gelişmiş)  |  3 = v6 (yeni)
#   N = YENİ yöntem  |  E = ESKİ yöntem  |  H = dış halka  |  X = 4 aday röntgen  |  S = ekran görüntüsü  |  Q = çık

import sys
import time
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eski_yontem_sim as sim      # noqa: E402
import model_hazirla as model      # noqa: E402
import sd_model_yukle as sdm       # noqa: E402
import yeni_yontem as yeni         # noqa: E402
from fpga_baglanti_testi import SeriPort, com_portlarini_listele  # noqa: E402

PROJE = Path(__file__).resolve().parent.parent
RONTGEN_KLASORU = PROJE / "analiz" / "rontgen"
ROI = (90, 104, 230, 184)


def model_coz(model_arg=None):
    if model_arg is None:
        yol = PROJE / "analiz" / "model" / "AGIRLIK.BIN"
    else:
        yol = Path(model_arg)
        if not yol.exists():
            yol = PROJE / "analiz" / "model" / "arsiv" / f"{model_arg}.bin"
        if not yol.exists():
            yol = PROJE / "analiz" / "model" / "arsiv" / model_arg
    ok, msj, bilgi = sdm.agirlik_dogrula(yol)
    if not ok:
        raise SystemExit(f"HATA: Ağırlık dosyası geçersiz ({yol}): {msj}")
    return sdm.bin_to_dict(yol), yol.stem, bilgi["sha256"]


def adaylari_puanla(kare_320, q, durum):
    """Bir 320x240 kareyi bit-birebir donanım simülasyonundan geçirip 4 adayı + z puanlarını döndürür."""
    e_ok, ex, ey, _ = sim.kare_isle(kare_320, durum)
    adaylar = yeni.adaylari_sec(durum["S"])
    puanli = []
    for sira, (puan, x, y, oz) in enumerate(adaylar):
        ham = model.ham_oz(oz)
        f = model.ozellikler_ham(ham, int(oz[9]))
        z = model.tamsayi_z(q, f)
        puanli.append({
            "sira": sira,
            "puan": int(puan),
            "x": int(x),
            "y": int(y),
            "z": int(z),
            "oz": oz,
            "anahtar": (int(z), int(puan), -sira),
        })
    puanli.sort(key=lambda d: d["anahtar"], reverse=True)
    bulundu = bool(puanli and puanli[0]["z"] >= 0)
    return {
        "eski": (int(e_ok), int(ex), int(ey)),
        "adaylar": puanli,
        "bulundu": bulundu,
        "kazanan": puanli[0] if puanli else None,
        "parlaklik": float(kare_320[ROI[1]:ROI[3], ROI[0]:ROI[2]].mean()),
        "kontrast": float(kare_320[ROI[1]:ROI[3], ROI[0]:ROI[2]].std()),
    }


def _z_kisa(z: int) -> str:
    az = abs(z)
    if az >= 1_000_000:
        return f"{z / 1_000_000:+.2f}M"
    if az >= 1_000:
        return f"{z / 1_000:+.0f}k"
    return f"{z:+d}"


def rontgen_ciz(kare_320, sonuc, model_etiket="", fpga_bilgi="", halkalar=True, fpga_karar=None, aday_goster=True):
    """320x240 gri kareyi 640x480 renkli Röntgen görüntüsüne çevirir.
    Canlı modda (fpga_karar != None) BİRİNCİL halkalar DOĞRUDAN FİZİKSEL FPGA'NIN 320x240
    kararına çizilir (tam hız & tam doğruluk); 4-aday röntgeni ikincil olarak çizilir."""
    g = cv2.resize(cv2.cvtColor(kare_320, cv2.COLOR_GRAY2BGR), (640, 480), interpolation=cv2.INTER_NEAREST)

    # Arama kutusu (ROI)
    cv2.rectangle(g, (ROI[0] * 2, ROI[1] * 2), (ROI[2] * 2, ROI[3] * 2), (0, 215, 255), 1)

    adaylar = sonuc["adaylar"] if sonuc is not None else []
    bulundu = sonuc["bulundu"] if sonuc is not None else False

    # 1) İkincil katman: 4 aday (canlıda sadece aday_goster=True iken soluk/ince; çevrimdışında ana katman)
    if aday_goster and adaylar:
        for idx in range(len(adaylar) - 1, -1, -1):
            a = adaylar[idx]
            cx, cy = a["x"] * 2, a["y"] * 2
            z = a["z"]
            kazanan_mi = (idx == 0)

            if fpga_karar is None and kazanan_mi and bulundu:
                cv2.circle(g, (cx, cy), 8, (255, 0, 255), 2)
                cv2.ellipse(g, (cx, cy), (16, 12), 0, 0, 360, (0, 255, 180), 2)
                cv2.drawMarker(g, (cx, cy), (255, 255, 255), cv2.MARKER_CROSS, 10, 1)
                if halkalar:
                    cv2.ellipse(g, (cx, cy), (50, 36), 0, 0, 360, (80, 220, 80), 1)
                    for dx in (-28, -22, 22, 28):
                        px = cx + dx * 2
                        if 0 <= px < 640:
                            cv2.circle(g, (px, cy), 3, (0, 255, 0), -1)
                    if cy + 40 < 480:
                        cv2.circle(g, (cx, cy + 40), 3, (255, 220, 0), -1)
                    if cy + 52 < 480:
                        cv2.circle(g, (cx, cy + 52), 4, (0, 165, 255), 1)
                etiket = f"#1 {_z_kisa(z)}"
                cv2.putText(g, etiket, (max(4, cx - 32), max(46, cy - 18)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.48, (0, 0, 0), 3, cv2.LINE_AA)
                cv2.putText(g, etiket, (max(4, cx - 32), max(46, cy - 18)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.48, (0, 255, 180), 1, cv2.LINE_AA)
            else:
                # Canlıda sadece elenen/diğer adayları ince halka + z skoruyla göster (ana halkayı boğma)
                renk = (0, 110, 255) if (kazanan_mi and not bulundu) else (0, 155, 210)
                cv2.circle(g, (cx, cy), 7, renk, 1)
                cv2.circle(g, (cx, cy), 1, renk, -1)
                tx = min(560, cx + 10)
                ty = max(48, min(445, cy + (idx - 1) * 11))
                cv2.putText(g, f"#{idx + 1} {_z_kisa(z)}", (tx, ty),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.35, (0, 0, 0), 2, cv2.LINE_AA)
                cv2.putText(g, f"#{idx + 1} {_z_kisa(z)}", (tx, ty),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.35, renk, 1, cv2.LINE_AA)

    # 2) BİRİNCİL KATMAN: Fiziksel FPGA'nın gerçek 320x240 kararı (iç + orta + dış halkalar!)
    if fpga_karar is not None:
        f_bul, fx, fy, f_yeni = fpga_karar
        if f_bul:
            fcx, fcy = fx * 2, fy * 2
            renk_ic = (255, 0, 255) if f_yeni else (0, 255, 0)
            renk_orta = (0, 255, 200) if f_yeni else (120, 255, 120)
            # İç küçük göz bebeği halkası (8x8 px)
            cv2.circle(g, (fcx, fcy), 8, renk_ic, 2)
            # Orta büyük disk / iris elipsi (16x12 px)
            cv2.ellipse(g, (fcx, fcy), (16, 12), 0, 0, 360, renk_orta, 2)
            # Merkez hedef artısı
            cv2.drawMarker(g, (fcx, fcy), (255, 255, 255), cv2.MARKER_CROSS, 10, 1)
            if halkalar:
                # Dış göz akı (sclera) çevre halkası ve ölçüm noktaları (±22, ±28 px; alt +20 px; kaş +26 px)
                cv2.ellipse(g, (fcx, fcy), (50, 36), 0, 0, 360, (80, 220, 80), 1)
                for dx in (-28, -22, 22, 28):
                    px = fcx + dx * 2
                    if 0 <= px < 640:
                        cv2.circle(g, (px, fcy), 3, (0, 255, 0), -1)
                if fcy + 40 < 480:
                    cv2.circle(g, (fcx, fcy + 40), 3, (255, 220, 0), -1)
                if fcy + 52 < 480:
                    cv2.circle(g, (fcx, fcy + 52), 4, (0, 165, 255), 1)

    # Üst bilgi şeridi
    cv2.rectangle(g, (0, 0), (640, 36), (18, 18, 18), -1)
    if fpga_karar is not None:
        f_bul, fx, fy, f_yeni = fpga_karar
        mod_y = "YENI" if f_yeni else "ESKI"
        durum_yazi = f"FPGA[{mod_y}]: ({fx},{fy})" if f_bul else f"FPGA[{mod_y}]: YOK"
        durum_renk = (255, 80, 255) if (f_bul and f_yeni) else ((0, 255, 100) if f_bul else (0, 120, 255))
    else:
        durum_yazi = f"BULUNDU ({adaylar[0]['x']},{adaylar[0]['y']})" if bulundu else "YOK (aday elendi)"
        if not adaylar:
            durum_yazi = "YOK (0 aday - filtre eledi!)"
        durum_renk = (0, 255, 160) if bulundu else (0, 120, 255)
    cv2.putText(g, durum_yazi, (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.58, durum_renk, 2, cv2.LINE_AA)

    y_val = sonuc["parlaklik"] if sonuc is not None else float(kare_320[ROI[1]:ROI[3], ROI[0]:ROI[2]].mean())
    s_val = sonuc["kontrast"] if sonuc is not None else float(kare_320[ROI[1]:ROI[3], ROI[0]:ROI[2]].std())
    sag_bilgi = f"Y={y_val:5.1f}  std={s_val:4.1f}" + (f"  aday={len(adaylar)}/4" if aday_goster else "")
    cv2.putText(g, sag_bilgi, (365, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.50, (230, 230, 230), 1, cv2.LINE_AA)

    # Alt bilgi şeridi
    cv2.rectangle(g, (0, 452), (640, 480), (18, 18, 18), -1)
    alt = f"{model_etiket} | 1=v5.1 2=v5.2 3=v6 4=v6.1 N/E H X Q"
    if fpga_bilgi:
        alt = f"{fpga_bilgi} | {alt}"
    cv2.putText(g, alt, (6, 471), cv2.FONT_HERSHEY_SIMPLEX, 0.37, (200, 220, 255), 1, cv2.LINE_AA)
    return g


def port_bul():
    portlar = com_portlarini_listele()
    if "COM4" in portlar:
        return "COM4"
    return portlar[0] if portlar else None


def _usb_model_gonder(ser, ad):
    """v6_hdmisiz_sd yüklüyken 1/2 tuşuyla ağırlıkları 6 ms'de FPGA'ya gönderir."""
    yol = PROJE / "analiz" / "model" / "arsiv" / f"{ad}.bin"
    ok, msj, bilgi = sdm.agirlik_dogrula(yol)
    if not ok:
        print(f"Model bulunamadı ({ad}): {msj}")
        return None, None
    payload = yol.read_bytes()[8:-4]
    ser.temizle()
    ser.yaz(b"\x57\xA7" + payload)
    onay = ser.oku(8, sure_sn=1.0)
    if len(onay) == 8 and onay[0] == 0xAA and onay[1] == 0x55:
        ser.yaz(b"\x4E")
        print(f">>> FPGA BSRAM GÜNCELLENDİ: {ad} (SHA256={bilgi['sha256'][:8]})")
        return sdm.bin_to_dict(yol), f"{ad} ({bilgi['sha256'][:8]})"
    print(f"UYARI: FPGA USB ağırlık onayı vermedi (kartta v6_hdmisiz_sd yüklü mü?). Sadece röntgen modeli değişti.")
    return sdm.bin_to_dict(yol), f"{ad}*"


def canli_calistir(q, model_etiket, hizli=False, baslangic_model=None):
    port = port_bul()
    if port is None:
        print("HATA: COM portu bulunamadı. Tang Nano 9K USB kablosunu tak ve tekrar dene.")
        sys.exit(1)
    ser = SeriPort(port)
    durum = sim.yeni_durum()
    halkalar = True
    aday_goster = False   # Varsayılan KAPALI = saf 18 FPS + gerçek FPGA halkaları! (X tuşuyla 4-aday röntgen açılır)
    komut = b"\xC6" if hizli else b"\xC5"
    boyut = (8 + 4800) if hizli else (8 + 19200)
    fps_say, fps_t0, fps = 0, time.perf_counter(), 0.0
    kare_say = 0
    son_sonuc = None
    try:
        ser.temizle()
        ser.yaz(b"\x00")
        time.sleep(0.05)
        if baslangic_model:
            nq, ne = _usb_model_gonder(ser, baslangic_model)
            if nq is not None:
                q, model_etiket = nq, ne
        ser.yaz(b"\x4E")  # yeni yöntem
        time.sleep(0.05)
        print(f"Canlı Röntgen başladı ({port}, {'80x60 ~18 FPS' if hizli else '160x120 net'}).")
        print("Tuşlar: 1=v5.1 | 2=v5.2 | 3=v6 | 4=v6.1 (kafes+MUCT) | N/E=mod | H=halka | X=aday | S=foto | Q=çık")
        while True:
            ser.temizle()
            ser.yaz(komut)
            veri = ser.oku(boyut, sure_sn=1.2)
            if len(veri) != boyut or veri[0] != 0xAA or veri[1] != 0x55:
                continue
            d_bayt = veri[2]
            fpga_bul = d_bayt & 1
            fpga_yeni = (d_bayt >> 3) & 1
            fx = (((d_bayt >> 1) & 1) << 8) | veri[3]
            fy = veri[4]

            if hizli:
                k80 = np.frombuffer(veri[8:], dtype=np.uint8).reshape(60, 80)
                k320 = cv2.resize(k80, (320, 240), interpolation=cv2.INTER_LINEAR)
            else:
                k160 = np.frombuffer(veri[8:], dtype=np.uint8).reshape(120, 160)
                k320 = np.repeat(np.repeat(k160, 2, axis=0), 2, axis=1)

            if aday_goster:
                if (not hizli) or (son_sonuc is None) or (kare_say % 2 == 0):
                    son_sonuc = adaylari_puanla(k320, q, durum)
                else:
                    rk = k320[ROI[1]:ROI[3], ROI[0]:ROI[2]]
                    son_sonuc["parlaklik"] = float(rk.mean())
                    son_sonuc["kontrast"] = float(rk.std())
                sonuc = son_sonuc
            else:
                sonuc = None
            kare_say += 1

            fps_say += 1
            dt = time.perf_counter() - fps_t0
            if dt >= 1.0:
                fps = fps_say / dt
                fps_say, fps_t0 = 0, time.perf_counter()

            fpga_yazi = f"{fps:.1f} FPS"
            img = rontgen_ciz(k320, sonuc, model_etiket, fpga_yazi, halkalar,
                              fpga_karar=(fpga_bul, fx, fy, fpga_yeni), aday_goster=aday_goster)
            cv2.imshow("FPGA Goz Takibi (1=v5.1 2=v5.2 3=v6 4=v6.1 N/E/H/X/Q)", img)
            tus = cv2.waitKey(1) & 0xFF
            if tus in (ord("q"), ord("Q"), 27):
                break
            elif tus == ord("1"):
                nq, ne = _usb_model_gonder(ser, "v5_1_eski")
                if nq is not None:
                    q, model_etiket = nq, ne
            elif tus == ord("2"):
                nq, ne = _usb_model_gonder(ser, "v5_2_gelismis")
                if nq is not None:
                    q, model_etiket = nq, ne
            elif tus == ord("3"):
                nq, ne = _usb_model_gonder(ser, "v6_yeni")
                if nq is not None:
                    q, model_etiket = nq, ne
            elif tus == ord("4"):
                nq, ne = _usb_model_gonder(ser, "v6_1_kose")
                if nq is not None:
                    q, model_etiket = nq, ne
            elif tus in (ord("n"), ord("N")):
                ser.yaz(b"\x4E")
            elif tus in (ord("e"), ord("E")):
                ser.yaz(b"\x45")
            elif tus in (ord("h"), ord("H")):
                halkalar = not halkalar
            elif tus in (ord("x"), ord("X")):
                aday_goster = not aday_goster
            elif tus in (ord("s"), ord("S")):
                RONTGEN_KLASORU.mkdir(parents=True, exist_ok=True)
                yol = RONTGEN_KLASORU / f"rontgen_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
                cv2.imencode(".png", img)[1].tofile(str(yol))
                print("Kaydedildi:", yol.relative_to(PROJE))
    finally:
        ser.kapat()
        cv2.destroyAllWindows()


def kayit_calistir(npz_yolu: Path, q, model_etiket, png_cikti=None):
    veri = np.load(str(npz_yolu))
    kareler = veri["kareler"]
    durum = sim.yeni_durum()

    if png_cikti:
        # 6 örnek kareden 2x3 röntgen tablosu üret (pencere açmadan!)
        indisler = np.linspace(0, len(kareler) - 1, min(6, len(kareler))).astype(int)
        hedef_set = set(int(i) for i in indisler)
        kare_resimler = []
        for i, k in enumerate(kareler):
            k320 = np.repeat(np.repeat(k, 2, axis=0), 2, axis=1) if k.shape[0] == 120 else k
            sonuc = adaylari_puanla(k320, q, durum)
            if i in hedef_set:
                r = rontgen_ciz(k320, sonuc, model_etiket, f"kare #{i}", True)
                kare_resimler.append(cv2.resize(r, (480, 360)))
        while len(kare_resimler) < 6:
            kare_resimler.append(np.zeros((360, 480, 3), dtype=np.uint8))
        tablo = np.vstack([np.hstack(kare_resimler[:3]), np.hstack(kare_resimler[3:6])])
        Path(png_cikti).parent.mkdir(parents=True, exist_ok=True)
        cv2.imencode(".png", tablo)[1].tofile(str(png_cikti))
        print(f"Röntgen tablosu kaydedildi: {png_cikti}")
        return

    print("Kayıt inceleme: Boşluk/Sağ ok = ileri, Sol ok = geri, H = halkalar, Q = çık")
    sonuclar = []
    k320_liste = []
    for k in kareler:
        k320 = np.repeat(np.repeat(k, 2, axis=0), 2, axis=1) if k.shape[0] == 120 else k
        k320_liste.append(k320)
        sonuclar.append(adaylari_puanla(k320, q, durum))

    idx, halkalar = 0, True
    while True:
        img = rontgen_ciz(k320_liste[idx], sonuclar[idx], model_etiket,
                          f"Kayıt kare {idx + 1}/{len(kareler)}", halkalar)
        cv2.imshow("Kayit Goz Rontgeni", img)
        tus = cv2.waitKey(0) & 0xFF
        if tus in (ord("q"), ord("Q"), 27):
            break
        elif tus in (ord("h"), ord("H")):
            halkalar = not halkalar
        elif tus in (ord("a"), 81):
            idx = max(0, idx - 1)
        else:
            idx = (idx + 1) % len(kareler)
    cv2.destroyAllWindows()


def resim_calistir(resim_yolu: Path, q, model_etiket, png_cikti=None):
    ham = cv2.imdecode(np.fromfile(str(resim_yolu), np.uint8), cv2.IMREAD_GRAYSCALE)
    if ham is None:
        raise SystemExit(f"HATA: Resim okunamadı: {resim_yolu}")
    k320 = cv2.resize(ham, (320, 240), interpolation=cv2.INTER_AREA) if ham.shape != (240, 320) else ham
    durum = sim.yeni_durum()
    # 3 geçişle zamansal durum yerleşsin
    for _ in range(3):
        sonuc = adaylari_puanla(k320, q, durum)
    img = rontgen_ciz(k320, sonuc, model_etiket, resim_yolu.name, True)
    if png_cikti:
        Path(png_cikti).parent.mkdir(parents=True, exist_ok=True)
        cv2.imencode(".png", img)[1].tofile(str(png_cikti))
        print(f"Röntgen kaydedildi: {png_cikti}  (bulundu={sonuc['bulundu']}, aday={len(sonuc['adaylar'])})")
    else:
        cv2.imshow("Resim Goz Rontgeni", img)
        cv2.waitKey(0)
        cv2.destroyAllWindows()


def main():
    args = sys.argv[1:]
    model_arg = None
    kayit_arg = None
    resim_arg = None
    png_arg = None
    hizli = "--hizli" in args

    def al(bayrak):
        if bayrak in args:
            i = args.index(bayrak)
            return args[i + 1] if i + 1 < len(args) else None
        return None

    model_arg = al("--model")
    kayit_arg = al("--kayit")
    resim_arg = al("--resim")
    png_arg = al("--png")

    q, ad, sha = model_coz(model_arg)
    etiket = f"{ad} ({sha[:8]})"

    if kayit_arg:
        kayit_calistir(Path(kayit_arg), q, etiket, png_arg)
    elif resim_arg:
        resim_calistir(Path(resim_arg), q, etiket, png_arg)
    else:
        canli_calistir(q, etiket, hizli=hizli, baslangic_model=ad)


if __name__ == "__main__":
    main()
