# tools/olc.py
# Amaç: bir yöntemin kararlarını elle konulmuş etiketlerle karşılaştırıp puanlamak.
# Şimdilik eski yöntemi (FPGA) ölçer; yeni yöntem gelince aynı ölçütlerle o da ölçülecek.
#
# Ölçütler (mesafeler FPGA'nın 320x240 piksel ölçeğinde):
#   İSABET       : göz bebeği var, yöntem buldu, hata <= 8 piksel
#   YAKIN        : göz bebeği var, yöntem buldu, hata 8..15 piksel arası
#   YANLIŞ YER   : göz bebeği var, yöntem buldu ama > 15 piksel uzağı seçti
#                  (kaş, göz kenarı, kirpik gibi yanlış bir adayı seçmesi)
#   KAÇIRMA      : göz bebeği var ama yöntem "bulamadım" dedi
#   YANLIŞ ALARM : göz bebeği yok (göz kapalı vb.) ama yöntem bir yer gösterdi
#
# Kullanım (proje klasöründen):
#   py -3.9 tools\olc.py            -> etiketi olan bütün kayıtlar + toplam
#   py -3.9 tools\olc.py vid4       -> sadece adı vid4 ile başlayanlar

import csv
import sys
from pathlib import Path

import numpy as np

PROJE = Path(__file__).resolve().parent.parent
ETIKET_KLASORU = PROJE / "analiz" / "etiketler"
KAYIT_KLASORU = PROJE / "analiz" / "kayitlar"
ESKI_KLASORU = PROJE / "analiz" / "eski_yontem"

ISABET_PX = 8
YANLIS_YER_PX = 15


def eski_yontemi_oku(ad):
    """kare_no -> (bulundu, x, y). Kaynak yoksa None."""
    csv_yolu = ESKI_KLASORU / f"{ad}_fpga.csv"
    if csv_yolu.exists():
        sonuc = {}
        with open(csv_yolu, encoding="utf-8") as f:
            for s in csv.DictReader(f):
                if s["gecerli_cevap"] == "1":
                    sonuc[int(s["kare_no"])] = (int(s["bulundu"]), int(s["x"]), int(s["y"]))
        return sonuc
    npz_yolu = KAYIT_KLASORU / f"{ad}.npz"
    if npz_yolu.exists():
        e = np.load(str(npz_yolu))["eski_yontem"]
        return {i: (int(s[0]), int(s[1]), int(s[2])) for i, s in enumerate(e)}
    return None


def etiketleri_oku(yol):
    with open(yol, encoding="utf-8") as f:
        return {int(s["kare_no"]): (int(s["durum"]), int(s["x"]), int(s["y"])) for s in csv.DictReader(f)}


def puanla(etiketler, yontem):
    say = dict(isabet=0, yakin=0, yanlis_yer=0, kacirma=0, yanlis_alarm=0, dogru_red=0)
    hatalar, yanlis_kareler = [], []
    for k, (durum, ex, ey) in etiketler.items():
        if k not in yontem:
            continue
        bulundu, x, y = yontem[k]
        if durum == 1:
            if not bulundu:
                say["kacirma"] += 1
                continue
            h = float(np.hypot(x - ex, y - ey))
            hatalar.append(h)
            if h <= ISABET_PX:
                say["isabet"] += 1
            elif h <= YANLIS_YER_PX:
                say["yakin"] += 1
            else:
                say["yanlis_yer"] += 1
                yanlis_kareler.append(k)
        else:
            if bulundu:
                say["yanlis_alarm"] += 1
            else:
                say["dogru_red"] += 1
    return say, hatalar, yanlis_kareler


def yazdir(baslik, say, hatalar, yanlis_kareler=None):
    var = say["isabet"] + say["yakin"] + say["yanlis_yer"] + say["kacirma"]
    yok = say["yanlis_alarm"] + say["dogru_red"]

    def yuzde(n, t):
        return f"%{100 * n / t:5.1f}" if t else "   -  "

    print(f"== {baslik} ==")
    print(f"   Göz bebeği görünen kare : {var}")
    satirlar = [
        (f"İSABET     (<= {ISABET_PX} px)", say["isabet"], var),
        (f"YAKIN      ({ISABET_PX}-{YANLIS_YER_PX} px)", say["yakin"], var),
        (f"YANLIŞ YER (> {YANLIS_YER_PX} px)", say["yanlis_yer"], var),
        ("KAÇIRMA", say["kacirma"], var),
    ]
    for etiket, n, t in satirlar:
        print(f"     {etiket:24s}: {n:4d}  {yuzde(n, t)}")
    print(f"   Göz bebeği görünmeyen kare: {yok}")
    print(f"     {'YANLIŞ ALARM':24s}: {say['yanlis_alarm']:4d}  {yuzde(say['yanlis_alarm'], yok)}")
    if hatalar:
        h = np.array(hatalar)
        print(f"   Hata (piksel): ortalama {h.mean():.1f}, ortanca {np.median(h):.1f}, en büyük {h.max():.1f}")
    if yanlis_kareler:
        print(f"   YANLIŞ YER kareleri: {yanlis_kareler}")
    print()


def yeni_yontemi_oku(ad, ek="_yeni"):
    """yeni_yontem.py sonucu: kare_no -> (bulundu, x, y). Yoksa None."""
    yol = PROJE / "analiz" / "yeni_yontem" / f"{ad}{ek}.csv"
    if not yol.exists():
        return None
    with open(yol, encoding="utf-8") as f:
        return {int(s["kare_no"]): (int(s["bulundu"]), int(s["x"]), int(s["y"])) for s in csv.DictReader(f)}


def main():
    argumanlar = [a for a in sys.argv[1:] if not a.startswith("--")]
    filtre = argumanlar[0] if argumanlar else ""
    dosyalar = sorted(p for p in ETIKET_KLASORU.glob("*.csv") if p.stem.startswith(filtre))
    if not dosyalar:
        print("HATA: analiz\\etiketler içinde etiket dosyası yok. Önce etiketle.py çalıştırılmalı.")
        sys.exit(1)

    yontemler = [("ESKİ YÖNTEM", eski_yontemi_oku)]
    if "--yeni" in sys.argv:
        yontemler.append(("YENİ YÖNTEM (kişi ayrımı)", yeni_yontemi_oku))
    if "--yeni-kayit" in sys.argv:
        yontemler.append(("YENİ YÖNTEM (kayıt ayrımı)", lambda ad: yeni_yontemi_oku(ad, "_yeni_kayit")))
    if "--yeni-fpga" in sys.argv:
        yontemler.append(("YENİ YÖNTEM (GERÇEK KART, final model)", lambda ad: yeni_yontemi_oku(ad, "_yeni_fpga")))

    for yontem_adi, okuyucu in yontemler:
        toplam = dict(isabet=0, yakin=0, yanlis_yer=0, kacirma=0, yanlis_alarm=0, dogru_red=0)
        tum_hatalar = []
        sayi = 0
        for yol in dosyalar:
            yontem = okuyucu(yol.stem)
            if yontem is None:
                print(f"(atlandı) {yontem_adi} - {yol.stem}: sonuç bulunamadı.")
                continue
            say, hatalar, yanlis = puanla(etiketleri_oku(yol), yontem)
            yazdir(f"{yontem_adi} - {yol.stem}", say, hatalar, yanlis)
            for a in toplam:
                toplam[a] += say[a]
            tum_hatalar += hatalar
            sayi += 1
        if sayi > 1:
            yazdir(f"{yontem_adi} - TOPLAM", toplam, tum_hatalar)


if __name__ == "__main__":
    main()
