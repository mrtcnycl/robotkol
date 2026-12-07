# tools/dayaniklilik_testi.py
# Amaç: "En ufak farklılıkta model bozulur mu?" sorusunu ölçmek.
# Etiketli kayıtlarımızın görüntüleri bilerek bozulur (daha karanlık, daha parlak,
# düşük/yüksek kontrast, bulanık, gürültülü, yakın, uzak...) ve eski ve yeni yöntem
# bu bozulmuş görüntülerde ölçülür.
#
#   - Eski yöntem: pupil_detector.v'nin birebir Python kopyası (eski_yontem_sim.py)
#   - Yeni yöntem: kartla birebir aynı karar veren Python modeli; her kişi için
#     O KİŞİ HARİÇ, BOZULMAMIŞ verilerle eğitilir (bozulmuş görüntüleri hiç görmez).
#
# Kullanım (proje klasöründen):
#   py -3.9 tools\dayaniklilik_testi.py          (birkaç dakika sürer)

import sys
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eski_yontem_sim as sim   # noqa: E402
import olc                      # noqa: E402
import yeni_yontem as yeni      # noqa: E402

MERKEZ = (160.0, 144.0)          # arama kutusunun merkezi (320x240)
ROI = (90, 104, 230, 184)


def olcekle(kare, s):
    """Kutunun merkezi etrafında s kat büyüt (s>1 yakın) / küçült (s<1 uzak)."""
    M = np.float32([[s, 0, MERKEZ[0] * (1 - s)], [0, s, MERKEZ[1] * (1 - s)]])
    return cv2.warpAffine(kare, M, (320, 240), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)


BOZULMALAR = [
    ("bozulmamış",             lambda k, r: k, 1.0),
    ("daha karanlık (-40)",    lambda k, r: np.clip(k.astype(int) - 40, 0, 255).astype(np.uint8), 1.0),
    ("daha parlak (+40)",      lambda k, r: np.clip(k.astype(int) + 40, 0, 255).astype(np.uint8), 1.0),
    ("düşük kontrast (x0.6)",  lambda k, r: np.clip((k.astype(float) - 128) * 0.6 + 128, 0, 255).astype(np.uint8), 1.0),
    ("yüksek kontrast (x1.4)", lambda k, r: np.clip((k.astype(float) - 128) * 1.4 + 128, 0, 255).astype(np.uint8), 1.0),
    ("bulanık",                lambda k, r: cv2.GaussianBlur(k, (0, 0), 1.2), 1.0),
    ("gürültülü",              lambda k, r: np.clip(k.astype(int) + r.normal(0, 10, k.shape), 0, 255).astype(np.uint8), 1.0),
    ("%15 daha yakın",         lambda k, r: olcekle(k, 1.15), 1.15),
    ("%15 daha uzak",          lambda k, r: olcekle(k, 1 / 1.15), 1 / 1.15),
]


def etiket_donustur(et, s):
    durum, x, y = et
    if durum != 1 or s == 1.0:
        return et
    nx = int(round(MERKEZ[0] + s * (x - MERKEZ[0])))
    ny = int(round(MERKEZ[1] + s * (y - MERKEZ[1])))
    if not (ROI[0] <= nx < ROI[2] and ROI[1] <= ny < ROI[3]):
        return (0, -1, -1)       # büyütünce kutunun dışına çıktı -> kutuda göz bebeği yok
    return (1, nx, ny)


def kayit_isle(ad, bozma, s, rng):
    """Bütün kareleri sırayla eski yönteme verir; etiketli karelerde eski kararı ve adayları toplar."""
    kareler = yeni.kareleri_oku(ad)
    etiketler = yeni.etiketleri_oku(ad)
    d = sim.yeni_durum()
    eski, ornek, ets = {}, [], {}
    for i, kare in enumerate(kareler):
        v, x, y, _ = sim.kare_isle(bozma(kare, rng), d)
        if i in etiketler:
            et = etiket_donustur(etiketler[i], s)
            ets[i] = et
            eski[i] = (v, x, y)
            ornek.append((i, yeni.adaylari_sec(d["S"]), et))
    return eski, ornek, ets


def topla(T, s):
    for k in T:
        T[k] += s[k]


def oranlar(T):
    v = T["isabet"] + T["yakin"] + T["yanlis_yer"] + T["kacirma"]
    n = T["yanlis_alarm"] + T["dogru_red"]
    return (100 * T["isabet"] / v, 100 * T["yanlis_yer"] / v, 100 * T["kacirma"] / v, 100 * T["yanlis_alarm"] / max(n, 1))


def bos():
    return dict(isabet=0, yakin=0, yanlis_yer=0, kacirma=0, yanlis_alarm=0, dogru_red=0)


def main():
    rng = np.random.default_rng(0)
    # Sadece FPGA kamerasıyla alınmış kişiler (telefon videoları hedef kameramız değil)
    kisiler = {k: v for k, v in yeni.KISILER.items() if k != "arkadas"}
    print("Kişiye göre modeller bozulmamış veriyle eğitiliyor...")
    temiz = {k: [o for ad in adlar for o in yeni.veri_hazirla(ad)] for k, adlar in yeni.KISILER.items()}
    modeller = {}
    for test in kisiler:
        egitim = [o for k, orn in temiz.items() if k != test for o in orn]
        modeller[test] = yeni.egit(egitim)

    print(f"\n{'Bozulma':24s} | {'ESKİ: isabet  yanlış yer  kaçırma  y.alarm':44s} | {'YENİ: isabet  yanlış yer  kaçırma  y.alarm'}")
    print("-" * 118)
    for ad_b, bozma, s in BOZULMALAR:
        T_eski, T_yeni = bos(), bos()
        for kisi, adlar in kisiler.items():
            ag, ort, std, esik, _ = modeller[kisi]
            for ad in adlar:
                eski, ornek, ets = kayit_isle(ad, bozma, s, rng)
                topla(T_eski, olc.puanla(ets, eski)[0])
                karar = {i: yeni.karar_ver(ag, ort, std, adaylar, esik) for i, adaylar, _ in ornek}
                topla(T_yeni, olc.puanla(ets, karar)[0])
        e, y = oranlar(T_eski), oranlar(T_yeni)
        print(f"{ad_b:24s} | %{e[0]:5.1f}      %{e[1]:5.1f}     %{e[2]:5.1f}   %{e[3]:5.1f}"
              f"       | %{y[0]:5.1f}      %{y[1]:5.1f}     %{y[2]:5.1f}   %{y[3]:5.1f}")


if __name__ == "__main__":
    main()
