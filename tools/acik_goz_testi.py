# tools/acik_goz_testi.py
# Amaç: "Yeni yöntem açık renk gözde gerçekten işe yarıyor mu?" sorusunu iki yoldan ölçmek.
#
# 1) GERÇEK açık renk gözlüler (kisi2, kisi3): Model, test edilen kişi HİÇ YOKKEN
#    (diğer herkesle + yapay ışık değişimleriyle) eğitilir; o kişinin kayıtlarında,
#    normal, daha karanlık ve daha parlak görüntülerde eski yöntemle karşılaştırılır.
#
# 2) YAPAY açık renk göz: Senin (koyu gözlü) etiketli karelerinde irisin rengi
#    yapay olarak açılır; göz bebeği koyu bırakılır. Böylece "aynı göz, açık renk
#    iris" durumu üretilir. Model SENİ HİÇ GÖRMEDEN eğitilir. Not: Bu gerçek bir
#    kişinin yerini tutmaz; sadece ek bir sınavdır.
#
# Kullanım (proje klasöründen):
#   py -3.9 tools\acik_goz_testi.py          (15-25 dakika sürebilir)
#   py -3.9 tools\acik_goz_testi.py ornek    (yapay açık irisli örnek kareleri kaydeder)

import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dayaniklilik_testi as dt   # noqa: E402
import eski_yontem_sim as sim     # noqa: E402
import olc                        # noqa: E402
import yeni_yontem as yeni        # noqa: E402

PROJE = Path(__file__).resolve().parent.parent


def iris_ac(kare, ex, ey):
    """Etiketlenmiş göz bebeği merkezi (ex, ey) çevresinde irisi açar, göz bebeğini korur."""
    k = kare.astype(np.float64)
    yy, xx = np.mgrid[0:240, 0:320]
    r = np.hypot(xx - ex, yy - ey)
    halka = (r >= 16) & (r <= 24)
    if not halka.any():
        return kare
    zemin = np.median(k[halka])                       # gözün çevresi (göz akı / kapak)
    koyu = (r <= 14) & (k < 0.75 * zemin)             # iris + göz bebeği (koyu bölge)
    iris = koyu & (r > 4.5)                           # göz bebeğini (yarıçap ~4,5 px) koru
    hedef = 0.72 * zemin                              # açık renk iris: orta gri
    k[iris] = k[iris] + (hedef - k[iris]) * 0.75
    return np.clip(k, 0, 255).astype(np.uint8)


def kayit_isle(ad, bozma, iris_acik):
    kareler = yeni.kareleri_oku(ad)
    etiketler = yeni.etiketleri_oku(ad)
    d = sim.yeni_durum()
    eski, ornek, ets = {}, [], {}
    for i, kare in enumerate(kareler):
        if iris_acik and i in etiketler and etiketler[i][0] == 1:
            kare = iris_ac(kare, etiketler[i][1], etiketler[i][2])
        v, x, y, _ = sim.kare_isle(bozma(kare), d)
        if i in etiketler:
            ets[i] = etiketler[i]
            eski[i] = (v, x, y)
            ornek.append((i, yeni.adaylari_sec(d["S"]), etiketler[i]))
    return eski, ornek, ets


def olc_kisi(adlar, model, bozma, iris_acik):
    ag, ort, std, esik, _ = model
    Te, Ty = dt.bos(), dt.bos()
    for ad in adlar:
        eski, ornek, ets = kayit_isle(ad, bozma, iris_acik)
        dt.topla(Te, olc.puanla(ets, eski)[0])
        karar = {i: yeni.karar_ver(ag, ort, std, a, esik) for i, a, _ in ornek}
        dt.topla(Ty, olc.puanla(ets, karar)[0])
    return dt.oranlar(Te), dt.oranlar(Ty)


def yazdir(baslik, e, y):
    print(f"   {baslik:22s} ESKİ: isabet %{e[0]:5.1f} yanlış yer %{e[1]:5.1f} kaçırma %{e[2]:5.1f} y.alarm %{e[3]:5.1f}")
    print(f"   {'':22s} YENİ: isabet %{y[0]:5.1f} yanlış yer %{y[1]:5.1f} kaçırma %{y[2]:5.1f} y.alarm %{y[3]:5.1f}")


def ornek_kaydet():
    ad = "ali_koyu_20261201_044240"
    kareler = yeni.kareleri_oku(ad)
    et = yeni.etiketleri_oku(ad)
    secilen = [n for n in sorted(et) if et[n][0] == 1][::12][:4]
    satirlar = []
    for n in secilen:
        a = cv2.resize(kareler[n], (480, 360), interpolation=cv2.INTER_NEAREST)
        b = cv2.resize(iris_ac(kareler[n], et[n][1], et[n][2]), (480, 360), interpolation=cv2.INTER_NEAREST)
        satirlar.append(np.hstack([a[100:300, 120:420], b[100:300, 120:420]]))
    yol = PROJE / "analiz" / "yapay_acik_iris_ornek.png"
    cv2.imencode(".png", np.vstack(satirlar))[1].tofile(str(yol))
    print("Kaydedildi:", yol.relative_to(PROJE), "(solda gerçek, sağda yapay açık iris)")


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "ornek":
        ornek_kaydet()
        return

    temiz_bozma = BOZ = {
        "normal": lambda k: k,
        "daha karanlık (-40)": lambda k: np.clip(k.astype(int) - 40, 0, 255).astype(np.uint8),
        "daha parlak (+40)": lambda k: np.clip(k.astype(int) + 40, 0, 255).astype(np.uint8),
    }
    print("Eğitim verileri hazırlanıyor (yapay ışık değişimleri dahil)...")
    egitim = {k: [o for ad in adlar for o in yeni.veri_hazirla_cogaltilmis(ad)] for k, adlar in yeni.KISILER.items()}

    def model_haric(kisi):
        return yeni.egit([o for k, orn in egitim.items() if k != kisi for o in orn])

    print("\n1) GERÇEK AÇIK RENK GÖZLÜLER (her biri eğitimde yokken)")
    for kisi in ("kisi2", "kisi3"):
        if kisi not in yeni.KISILER:
            continue
        model = model_haric(kisi)
        print(f" {kisi}:")
        for ad_b, f in BOZ.items():
            e, y = olc_kisi(yeni.KISILER[kisi], model, f, False)
            yazdir(ad_b, e, y)

    print("\n2) YAPAY AÇIK RENK İRİS (senin kayıtların, sen eğitimde yokken)")
    model = model_haric("ali")
    for ad_b, f in BOZ.items():
        e, y = olc_kisi(yeni.KISILER["ali"], model, f, False)
        yazdir(f"gerçek (koyu) / {ad_b}", e, y)
        e, y = olc_kisi(yeni.KISILER["ali"], model, f, True)
        yazdir(f"yapay açık / {ad_b}", e, y)


if __name__ == "__main__":
    main()
