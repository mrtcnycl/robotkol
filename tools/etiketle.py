# tools/etiketle.py
# Amaç: karelerde göz bebeğinin GERÇEK merkezini elle işaretlemek (etiketleme).
# Model bu etiketlerden öğrenecek; eski ve yeni yöntem de bu etiketlere göre puanlanacak.
#
# Kolaylık: Eski yöntemin bulduğu yer yeşil artıyla gösterilir. Artı göz bebeğinin
# tam ortasındaysa Enter'a basıp onaylarsın; değilse doğru yere tıklarsın.
#
# Tuşlar (pencere seçiliyken):
#   Sol tık        : göz bebeğinin merkezi burası -> kaydet, sonraki kare
#   Enter / Boşluk : yeşil artı doğru -> onayla, sonraki kare
#   Y              : SARI KUTUNUN İÇİNDE göz bebeği yok (göz kapalı veya göz bebeği
#                    kutunun dışında) -> sonraki kare. FPGA kutunun dışına bakmadığı için
#                    "durum=0" her zaman "kutunun içinde göz bebeği yok" demektir.
#   B              : bir önceki kareye dön (yeniden etiketlemek için)
#   Q veya Esc     : kaydet ve çık (sonra kaldığın yerden devam edersin)
#
# Kullanım (proje klasöründen):
#   py -3.9 tools\etiketle.py               -> etiketlenebilecek kayıtları listeler
#   py -3.9 tools\etiketle.py vid1          -> adı vid1 ile başlayan kaydı etiketle
#   py -3.9 tools\etiketle.py ali_koyu      -> kamera kaydını etiketle
#   py -3.9 tools\etiketle.py vid4 117      -> vid4'te 117. kareden başla (düzeltmek için)
#
# Etiketler analiz\etiketler\<kayıt adı>.csv dosyasına her işaretten sonra yazılır.
# Koordinatlar her zaman FPGA'nın 320x240 ölçeğindedir (pupil_detector.v ile aynı).

import csv
import sys
from pathlib import Path

import cv2
import numpy as np

PROJE = Path(__file__).resolve().parent.parent
KARE_KLASORU = PROJE / "analiz" / "kareler"        # telefon videolarından (320x240)
KAYIT_KLASORU = PROJE / "analiz" / "kayitlar"      # FPGA kamerasından (160x120)
ESKI_KLASORU = PROJE / "analiz" / "eski_yontem"
ETIKET_KLASORU = PROJE / "analiz" / "etiketler"

ADIM = 3          # her 3 kareden birini etiketle
PENCERE = "Etiketleme"


def kaynaklari_bul():
    kaynaklar = {}
    for p in sorted(KARE_KLASORU.glob("*.npz")):
        kaynaklar[p.stem] = p
    for p in sorted(KAYIT_KLASORU.glob("*.npz")):
        kaynaklar[p.stem] = p
    return kaynaklar


def kaynagi_yukle(npz_yolu):
    """Kareleri, ölçek katsayısını ve eski yöntem önerilerini döndürür."""
    veri = np.load(str(npz_yolu))
    kareler = veri["kareler"]
    olcek = 320 // kareler.shape[2]      # 320x240 -> 1, 160x120 -> 2
    oneriler = {}                        # kare_no -> (x, y)  (320x240 ölçeğinde)
    if "eski_yontem" in veri.files:      # kamera kaydı: eski yöntem kaydın içinde
        for i, s in enumerate(veri["eski_yontem"]):
            if s[0]:
                oneriler[i] = (int(s[1]), int(s[2]))
    else:                                # telefon videosu: eski_yontem_fpga.py sonucu
        csv_yolu = ESKI_KLASORU / f"{npz_yolu.stem}_fpga.csv"
        if csv_yolu.exists():
            with open(csv_yolu, encoding="utf-8") as f:
                for satir in csv.DictReader(f):
                    if satir["bulundu"] == "1":
                        oneriler[int(satir["kare_no"])] = (int(satir["x"]), int(satir["y"]))
    return kareler, olcek, oneriler


def etiketleri_oku(yol):
    etiketler = {}
    if yol.exists():
        with open(yol, encoding="utf-8") as f:
            for s in csv.DictReader(f):
                etiketler[int(s["kare_no"])] = (int(s["durum"]), int(s["x"]), int(s["y"]), s["nasil"])
    return etiketler


def etiketleri_yaz(yol, etiketler):
    gecici = yol.with_suffix(".tmp")
    with open(gecici, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["kare_no", "durum", "x", "y", "nasil"])  # durum: 1=göz bebeği var, 0=yok
        for k in sorted(etiketler):
            d, x, y, n = etiketler[k]
            w.writerow([k, d, x, y, n])
    gecici.replace(yol)


def ciz(kare, olcek, oneri, etiket, sira, toplam, kare_no):
    buyutme = 640 // kare.shape[1]                       # ekranda 640x480
    r = cv2.resize(cv2.cvtColor(kare, cv2.COLOR_GRAY2BGR), (640, 480), interpolation=cv2.INTER_NEAREST)
    e = 2                                                # 320x240 koordinat -> 640x480 ekran
    cv2.rectangle(r, (90 * e, 104 * e), (230 * e, 184 * e), (0, 220, 255), 1)
    if oneri is not None:
        x, y = oneri[0] * e, oneri[1] * e
        cv2.line(r, (x - 16, y), (x + 16, y), (0, 255, 0), 1)
        cv2.line(r, (x, y - 16), (x, y + 16), (0, 255, 0), 1)
    if etiket is not None:
        if etiket[0] == 1:
            cv2.circle(r, (etiket[1] * e, etiket[2] * e), 6, (0, 0, 255), 2)
        else:
            cv2.putText(r, "ETIKET: GOZ BEBEGI YOK", (8, 60), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
    cv2.rectangle(r, (0, 0), (640, 30), (0, 0, 0), -1)
    cv2.putText(r, f"{sira + 1}/{toplam}  (kare {kare_no})   Tik=merkez  Enter=yesil dogru  Y=yok  B=geri  Q=cik",
                (6, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1)
    return r, buyutme


def main():
    kaynaklar = kaynaklari_bul()
    if len(sys.argv) < 2:
        print("Etiketlenebilecek kayıtlar:")
        for ad in kaynaklar:
            yol = ETIKET_KLASORU / f"{ad}.csv"
            n = len(etiketleri_oku(yol))
            print(f"   {ad:40s}  etiketli kare: {n}")
        print("\nÖrnek: py -3.9 tools\\etiketle.py vid1")
        return

    eslesen = [ad for ad in kaynaklar if ad.startswith(sys.argv[1])]
    if len(eslesen) != 1:
        print("HATA: tam olarak bir kayıt eşleşmeli. Eşleşenler:", eslesen or "yok")
        sys.exit(1)
    ad = eslesen[0]
    kareler, olcek, oneriler = kaynagi_yukle(kaynaklar[ad])

    ETIKET_KLASORU.mkdir(parents=True, exist_ok=True)
    etiket_yolu = ETIKET_KLASORU / f"{ad}.csv"
    etiketler = etiketleri_oku(etiket_yolu)

    sira_listesi = list(range(0, len(kareler), ADIM))
    toplam = len(sira_listesi)
    # kaldığın yerden devam: ilk etiketsiz kare
    sira = next((i for i, k in enumerate(sira_listesi) if k not in etiketler), toplam)
    if len(sys.argv) > 2:  # belirli bir kareden başla (düzeltme için)
        hedef = int(sys.argv[2])
        sira = min(range(toplam), key=lambda i: abs(sira_listesi[i] - hedef))
    elif sira >= toplam:
        print(f"{ad}: bütün kareler zaten etiketli ({len(etiketler)}). B ile geri dönüp düzeltebilirsin.")
        sira = toplam - 1

    tik = {"var": False, "x": 0, "y": 0}

    def fare(olay, x, y, bayrak, param):
        if olay == cv2.EVENT_LBUTTONDOWN:
            tik.update(var=True, x=x, y=y)

    cv2.namedWindow(PENCERE)
    cv2.setMouseCallback(PENCERE, fare)
    print(f"{ad}: {toplam} kare etiketlenecek (her {ADIM} kareden biri). Kaldığın yer: {sira + 1}")

    ilk = True
    while 0 <= sira < toplam:
        k = sira_listesi[sira]
        resim, _ = ciz(kareler[k], olcek, oneriler.get(k), etiketler.get(k), sira, toplam, k)
        cv2.imshow(PENCERE, resim)
        if ilk:
            cv2.setWindowProperty(PENCERE, cv2.WND_PROP_TOPMOST, 1)
            ilk = False
        tus = cv2.waitKey(20) & 0xFF

        yeni = None
        if tik["var"]:
            tik["var"] = False
            if tik["y"] > 30:  # üst yazı şeridine tıklanırsa yok say
                yeni = (1, tik["x"] // 2, tik["y"] // 2, "tik")
        elif tus in (13, 32):
            if k in oneriler:
                yeni = (1, oneriler[k][0], oneriler[k][1], "onay")
            else:
                print("   Bu karede yeşil artı yok; göz bebeğine tıkla veya Y'ye bas.")
        elif tus in (ord("y"), ord("Y")):
            yeni = (0, -1, -1, "yok")
        elif tus in (ord("b"), ord("B"), 8):
            sira = max(0, sira - 1)
            continue
        elif tus in (ord("q"), ord("Q"), 27):
            break
        elif cv2.getWindowProperty(PENCERE, cv2.WND_PROP_VISIBLE) < 1:
            break  # pencere X ile kapatıldı

        if yeni is not None:
            etiketler[k] = yeni
            etiketleri_yaz(etiket_yolu, etiketler)
            sira += 1

    cv2.destroyAllWindows()
    etiketleri_yaz(etiket_yolu, etiketler)
    var = sum(1 for v in etiketler.values() if v[0] == 1)
    print(f"Kaydedildi: analiz\\etiketler\\{etiket_yolu.name}")
    print(f"   etiketli kare: {len(etiketler)}/{toplam}   göz bebeği var: {var}   yok: {len(etiketler) - var}")
    if len(etiketler) >= toplam:
        print("   Bu kaydın hepsi etiketlendi.")
    else:
        print("   Devam etmek için aynı komutu tekrar çalıştır.")


if __name__ == "__main__":
    main()
