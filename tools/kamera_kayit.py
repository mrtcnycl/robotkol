# tools/kamera_kayit.py
# Amaç: FPGA'ya bağlı OV7670 kameradan, USB üzerinden kare çekip kaydetmek.
# Model bu kayıtlarla eğitilecek ve test edilecek.
#
# FPGA'ya program YÜKLEMEZ. Projedeki "kare dökümü" komutunu (0xC5) kullanır:
# FPGA, monitöre gönderdiği 160x120 gri kareyi ve o anki eski yöntem kararını
# (yeşil artının yeri) bilgisayara yollar. Saniyede yaklaşık 4 kare gelir.
#
# Not: Kayıt sırasında HDMI monitördeki görüntü bozuk/titrek görünebilir; bu normaldir.
# Kamerayı nişanlamak için bilgisayarda açılan önizleme penceresine bak.
#
# Kullanım (proje klasöründen):
#   py -3.9 tools\kamera_kayit.py KISI_ADI GOZ_RENGI [SURE_SN]
# Örnek:
#   py -3.9 tools\kamera_kayit.py ali koyu 60
#   py -3.9 tools\kamera_kayit.py hoca acik 90
#
# SESLİ MOD (ekrana bakmadan, tek başına kayıt için):
#   py -3.9 tools\kamera_kayit.py ali koyu 60 --sesli
#   - 10 sn hazırlık: kamerayı gözüne yaklaştır. İNCE "bip" = göz kutunun ortasında,
#     KALIN "bop" = göz bulunamadı / kenarda. İnce bip duyana kadar kamerayı oynat.
#   - Uzun bip = kayıt başladı. Sonra her bölüm başında bölüm numarası kadar bip:
#     1 bip: etrafa bak | 2 bip: kamerayı aşağı indir, kaş kutuya girsin |
#     3 bip: göz kırp, yarı kapat | 4 bip: yaklaştır-uzaklaştır, eğik tut
#   - Arka arkaya 3 hızlı bip = kayıt bitti.
#
# GÖZ KAPALI MODU (göz kapalı / yarı kapalı örnekleri çoğaltmak için):
#   py -3.9 tools\kamera_kayit.py ali koyu 40 --sesli --kapali
#   1 bip: aç-kapa | 2 bip: kapalı tut | 3 bip: yarı kapat, aşağı bak, kaş kutuda | 4 bip: hızlı kırp

import sys
import threading
import time
import winsound
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fpga_baglanti_testi import SeriPort, com_portlarini_listele  # Adım 2'deki dosya

TERCIH_PORT = "COM4"  # bulunamazsa takılı olan ilk COM portu kullanılır


def port_bul():
    """COM4 varsa onu, yoksa takılı olan ilk COM portunu döndürür; hiç yoksa None."""
    portlar = com_portlarini_listele()
    if TERCIH_PORT in portlar:
        return TERCIH_PORT
    return portlar[0] if portlar else None
ONIZLEME = True  # bilgisayarda canlı önizleme penceresi aç

PROJE = Path(__file__).resolve().parent.parent
CIKTI_KLASORU = PROJE / "analiz" / "kayitlar"

# FPGA'nın arama kutusu (320x240'ta 90..230 x 104..184) -> 160x120'de yarısı
ROI = (45, 52, 115, 92)


def ses(dizi):
    """dizi: [(frekans_hz, süre_ms), ...] - kaydı bekletmemek için arka planda çalar."""
    def cal():
        for f, s in dizi:
            if f:
                winsound.Beep(f, s)
            else:
                time.sleep(s / 1000)
    threading.Thread(target=cal, daemon=True).start()


def goz_ortada(t):
    """Eski yöntem bir yer bulduysa ve o yer arama kutusunun orta kısmındaysa True."""
    return bool(t[0]) and 110 <= t[1] <= 210 and 112 <= t[2] <= 176


def png_kaydet(yol, goruntu):
    basarili, veri = cv2.imencode(".png", goruntu)
    if not basarili:
        raise RuntimeError("PNG kodlanamadı: " + str(yol))
    veri.tofile(str(yol))


def telemetri_coz(p):
    durum = p[2]
    return [
        int(durum & 0x01),                          # eski yöntem buldu mu
        (((durum >> 1) & 1) << 8) | p[3],           # x (320x240 ölçeğinde)
        p[4],                                       # y (320x240 ölçeğinde)
        (((durum >> 2) & 1) << 8) | p[5],           # çekirdek x
        p[6],                                       # çekirdek y
        p[7],                                       # eşik
    ]


def kare_cek(ser):
    """FPGA'dan bir 160x120 kare ve durum bilgisi ister. Hata olursa (None, None)."""
    ser.yaz(b"\xC5")
    veri = ser.oku(8 + 19200, sure_sn=1.0)  # normalde ~0,21 sn sürer
    if len(veri) != 8 + 19200 or veri[0] != 0xAA or veri[1] != 0x55:
        ser.temizle()
        time.sleep(0.05)
        return None, None
    kare = np.frombuffer(veri[8:], dtype=np.uint8).reshape(120, 160).copy()
    return kare, telemetri_coz(veri[:8])


# Kayıt 4 eşit bölüme ayrılır; her bölümde kişiden farklı bir şey istenir.
# (Pencerede Türkçe karakter düzgün çıkmadığı için pencere yazıları ASCII'dir.)
BOLUMLER = [
    ("1/4: Kamera tek gozde. Saga-sola-yukari-asagi bak.",
     "1/4: Kamera tek gözde, göz sarı kutunun ortasında. Sağa, sola, yukarı, aşağı bak."),
    ("2/4: Kamerayi biraz ASAGI indir: KAS kutuya girsin.",
     "2/4: Kamerayı biraz aşağı indir; KAŞIN sarı kutunun içine girsin. Etrafa bak."),
    ("3/4: Normal tut. Birkac kez goz kirp, yari kapat.",
     "3/4: Kamerayı normal tut. Birkaç kez göz kırp, gözünü yarı kapat."),
    ("4/4: Kamerayi yavasca yaklastir-uzaklastir, egik tut.",
     "4/4: Kamerayı yavaşça yaklaştır-uzaklaştır, biraz eğik tut."),
]

# --kapali seçeneği: göz kapalı / yarı kapalı örnekleri çoğaltmak için (yanlış alarmı azaltmak)
BOLUMLER_KAPALI = [
    ("1/4: Gozu AC, duz bak. Sonra yavasca KAPAT, acik-kapali.",
     "1/4: Gözünü aç, düz bak; birkaç saniyede bir yavaşça kapatıp aç."),
    ("2/4: Gozu KAPALI tut. Kamerayi biraz oynat.",
     "2/4: Gözünü KAPALI tut; kamerayı hafifçe sağa-sola oynat."),
    ("3/4: Gozu YARI KAPAT, asagi bak. KAS kutuda olsun.",
     "3/4: Gözünü yarı kapat ve aşağı bak; kamerayı indir, kaşın kutuya girsin."),
    ("4/4: Hizli hizli goz kirp, arada kapali tut.",
     "4/4: Hızlı hızlı göz kırp; arada 1-2 saniye kapalı tut."),
]


def bolum_no(gecen, sure):
    return min(int(4 * gecen / sure), 3)


def onizleme_resmi(kare, t, ust_yazi, alt_yazi):
    r = cv2.resize(cv2.cvtColor(kare, cv2.COLOR_GRAY2BGR), (640, 480), interpolation=cv2.INTER_NEAREST)
    x0, y0, x1, y1 = [v * 4 for v in ROI]
    cv2.rectangle(r, (x0, y0), (x1, y1), (0, 220, 255), 1)
    if t[0]:
        x, y = t[1] * 2, t[2] * 2  # 320x240 -> 640x480
        cv2.line(r, (x - 14, y), (x + 14, y), (0, 255, 0), 2)
        cv2.line(r, (x, y - 14), (x, y + 14), (0, 255, 0), 2)
    cv2.rectangle(r, (0, 0), (640, 32), (0, 0, 0), -1)
    cv2.putText(r, ust_yazi, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
    cv2.rectangle(r, (0, 448), (640, 480), (0, 0, 0), -1)
    cv2.putText(r, alt_yazi, (8, 470), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2)
    return r


def pencere_goster(resim, ilk):
    cv2.imshow("Kamera kaydi", resim)
    if ilk:
        cv2.setWindowProperty("Kamera kaydi", cv2.WND_PROP_TOPMOST, 1)  # pencere hep önde
    return (cv2.waitKey(1) & 0xFF) == ord("q")


def main():
    global BOLUMLER
    sesli = "--sesli" in sys.argv
    if "--kapali" in sys.argv:
        BOLUMLER = BOLUMLER_KAPALI
    argumanlar = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(argumanlar) < 2 or argumanlar[1].lower() not in ("acik", "koyu"):
        print("Kullanım: py -3.9 tools\\kamera_kayit.py KISI_ADI acik|koyu [SURE_SN] [--sesli]")
        print("Örnek  : py -3.9 tools\\kamera_kayit.py ali koyu 60 --sesli")
        sys.exit(1)
    kisi = argumanlar[0].lower()
    goz = argumanlar[1].lower()
    sure = float(argumanlar[2]) if len(argumanlar) > 2 else 60.0
    hazirlik_sn = 10 if sesli else 5

    CIKTI_KLASORU.mkdir(parents=True, exist_ok=True)
    zaman_damgasi = datetime.now().strftime("%Y%m%d_%H%M%S")
    ad = f"{kisi}_{goz}_{zaman_damgasi}"

    onizleme = ONIZLEME
    port = port_bul()
    if port is None:
        print("HATA: Hiç COM portu yok. FPGA'nın USB kablosu takılı değil veya gevşek.")
        print("Kabloyu iki ucundan da kontrol et, kartın LED'lerinin yandığını gör ve tekrar dene.")
        sys.exit(1)
    if port != TERCIH_PORT:
        print(f"Not: FPGA bu sefer {port} portunda (COM4 değil).")
    ser = SeriPort(port)
    kareler, telemetri, zamanlar, bolumler = [], [], [], []
    hata = 0
    ardisik_hata = 0
    ilk_pencere = True
    onceki_yeni = False
    try:
        ser.temizle()
        ser.yaz(b"\x00")  # canlı kamera modunda olduğundan emin ol
        time.sleep(0.2)
        ser.temizle()

        # Kartta top_v2 varsa kayıt boyunca ESKİ yöntemi seç: kayda yazılan "eski_yontem"
        # bilgisi gerçekten eski yöntemin kararı olsun. ('E' komutunu arkadaşın tasarımı
        # tanımaz ve yok sayar.) Kayıt bitince önceki seçime geri dönülür.
        ser.yaz(b"\x54")
        p = ser.oku(8, sure_sn=1.0)
        onceki_yeni = len(p) == 8 and p[0] == 0xAA and bool((p[2] >> 3) & 1)
        ser.yaz(b"\x45")
        time.sleep(0.05)
        ser.temizle()
        if onceki_yeni:
            print("(Kartta yeni yöntem seçiliydi; kayıt boyunca ESKİ yönteme alındı, sonra geri dönülecek.)")

        # Hazırlık: pencerede görüntü akar ama KAYDEDİLMEZ (nişan almak için)
        print(f"HAZIRLIK: {hazirlik_sn} saniye. Kamerayı gözüne yönelt."
              + ("  İnce bip = göz ortada, kalın bop = değil." if sesli else ""))
        hazirlik = time.perf_counter()
        son_bip = 0.0
        while time.perf_counter() - hazirlik < hazirlik_sn:
            kare, t = kare_cek(ser)
            if kare is None:
                continue
            if sesli and time.perf_counter() - son_bip >= 0.6:
                son_bip = time.perf_counter()
                ses([(1800, 90)] if goz_ortada(t) else [(400, 90)])
            if not onizleme:
                continue
            kalan = hazirlik_sn - (time.perf_counter() - hazirlik)
            try:
                pencere_goster(onizleme_resmi(kare, t, f"HAZIRLIK  {kalan:3.0f} sn  (kaydedilmiyor)",
                                              "Tek gozu sari kutunun ortasina getir."), ilk_pencere)
                ilk_pencere = False
            except cv2.error:
                onizleme = False
                print("(Önizleme penceresi açılamadı; kayıt pencere olmadan devam ediyor.)")
        print("KAYIT BAŞLADI.")
        if sesli:
            ses([(1000, 600)])
            time.sleep(0.7)

        baslangic = time.perf_counter()
        son_yazi = baslangic
        son_bolum = -1
        while True:
            gecen = time.perf_counter() - baslangic
            if gecen >= sure:
                break
            b = bolum_no(gecen, sure)
            if b != son_bolum:
                son_bolum = b
                print(">>> " + BOLUMLER[b][1])
                if sesli:
                    ses([(1200, 150), (0, 150)] * (b + 1))
            kare, t = kare_cek(ser)
            if kare is None:
                hata += 1
                ardisik_hata += 1
                if ardisik_hata >= 3:
                    # USB bağlantısı bir anlığına koptuysa port tutamacı bozulur; yeniden aç
                    print(f"   UYARI: FPGA cevap vermiyor ({gecen:.0f}. sn). USB yeniden bağlanıyor...")
                    if sesli:
                        ses([(300, 500)])
                    ser.kapat()
                    time.sleep(0.5)
                    try:
                        ser = SeriPort(port_bul() or port)
                        ser.temizle()
                        print("   Yeniden bağlandı.")
                    except RuntimeError as e:
                        print(f"   Bağlanamadı: {e}")
                        time.sleep(1.0)
                    ardisik_hata = 0
                continue
            ardisik_hata = 0
            kareler.append(kare)
            telemetri.append(t)
            zamanlar.append(gecen)
            bolumler.append(b)

            if onizleme:
                try:
                    ust = f"KAYIT  kalan {sure - gecen:4.0f} sn  kare {len(kareler)}  (q = bitir)"
                    if pencere_goster(onizleme_resmi(kare, t, ust, BOLUMLER[b][0]), ilk_pencere):
                        print("q tuşuna basıldı, kayıt erken bitiriliyor.")
                        break
                    ilk_pencere = False
                except cv2.error:
                    onizleme = False
                    print("(Önizleme penceresi açılamadı; kayıt pencere olmadan devam ediyor.)")

            if time.perf_counter() - son_yazi >= 5:
                son_yazi = time.perf_counter()
                print(f"   {gecen:4.0f} sn  kare: {len(kareler)}  hatalı: {hata}")
    except KeyboardInterrupt:
        print("Ctrl+C ile durduruldu; o ana kadarki kareler kaydediliyor.")
    finally:
        if onceki_yeni:
            try:
                ser.yaz(b"\x4E")   # yeni yönteme geri dön
            except Exception:
                pass
        ser.kapat()
        if onizleme:
            cv2.destroyAllWindows()
        if sesli:
            ses([(1800, 120), (0, 80)] * 3)
            time.sleep(0.7)

    if not kareler:
        print("HİÇ KARE ALINAMADI. USB bağlantısını ve COM portunu kontrol et.")
        sys.exit(1)

    kareler = np.stack(kareler)
    npz_yolu = CIKTI_KLASORU / f"{ad}.npz"
    np.savez_compressed(
        str(npz_yolu),
        kareler=kareler,                                   # (N, 120, 160)
        eski_yontem=np.array(telemetri, dtype=np.int32),   # bulundu, x, y, cekx,ceky, esik
        zaman_sn=np.array(zamanlar, dtype=np.float32),
        bolum=np.array(bolumler, dtype=np.int8),           # 0..3 (BOLUMLER listesi)
        kisi=np.array(kisi), goz_rengi=np.array(goz),
    )

    secilen = np.linspace(0, len(kareler) - 1, 12).astype(int)
    kutular = []
    for i in secilen:
        k = cv2.resize(cv2.cvtColor(kareler[i], cv2.COLOR_GRAY2BGR), (320, 240), interpolation=cv2.INTER_NEAREST)
        x0, y0, x1, y1 = [v * 2 for v in ROI]
        cv2.rectangle(k, (x0, y0), (x1, y1), (0, 220, 255), 1)
        cv2.putText(k, f"kare {i}", (4, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 0), 1)
        kutular.append(k)
    tablo = np.vstack([np.hstack(kutular[r * 4:(r + 1) * 4]) for r in range(3)])
    png_yolu = CIKTI_KLASORU / f"{ad}_kontrol.png"
    png_kaydet(png_yolu, tablo)

    sure_gercek = zamanlar[-1] if zamanlar else 0
    print()
    print(f"SONUÇ: {len(kareler)} kare kaydedildi ({len(kareler) / max(sure_gercek, 1e-3):.1f} kare/sn), {hata} hatalı okuma.")
    print(f"   kayıt        : {npz_yolu.relative_to(PROJE)}")
    print(f"   kontrol resmi: {png_yolu.relative_to(PROJE)}")
    print("FPGA canlı kamerada çalışmaya devam ediyor.")


if __name__ == "__main__":
    main()