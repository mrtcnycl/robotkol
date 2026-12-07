# tools/parlaklik_deneyi.py
# Amaç: Yeni yöntemin parlaklık/kontrast değişimlerine dayanıklılığını artıracak
# seçenekleri bilgisayarda karşılaştırmak (FPGA'ya geçmeden).
#
# Seçenekler:
#   MEVCUT   : bugünkü aday filtresi (sabit eşikler: disk < 104, max2 < 124 ...)
#   GÖRELİ   : sabit eşikler yerine diskin ÇEVRESİNE göre şartlar
#              (disk, çevrenin açık tarafından yeterince koyu mu?)
#   +ÇOĞALT  : sinir ağı eğitilirken görüntüler yapay olarak karartılıp aydınlatılır,
#              kontrastı değiştirilir (test bozulmalarından FARKLI değerlerle).
#
# Test: dayaniklilik_testi.py ile aynı bozulmalar; her kişi, o kişi hariç verilerle
# eğitilmiş modelle ölçülür. Sadece FPGA kamerası kayıtları (telefon videoları hariç).
#
# Kullanım (proje klasöründen):
#   py -3.9 tools\parlaklik_deneyi.py        (10-20 dakika sürebilir)

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dayaniklilik_testi as dt   # noqa: E402
import eski_yontem_sim as sim     # noqa: E402
import olc                        # noqa: E402
import yeni_yontem as yeni        # noqa: E402

ORIJINAL_HARITA = yeni.ozellik_haritalari


def gorece_harita(S):
    """Sabit parlaklık eşikleri yerine çevreye göre (göreli) aday şartları."""
    aday, sira, px, py, oz = ORIJINAL_HARITA(S)
    c, max2, p0 = oz[..., 0], oz[..., 1], oz[..., 2]
    ymin, ymax = oz[..., 4] + c, oz[..., 5] + c
    kc = oz[..., 10]
    kmax2 = oz[..., 11] + p0
    kmin, kmax = oz[..., 12] + kc, oz[..., 13] + kc
    g = sim.GC[:, None]
    cc = sim.CC[None, :]
    k_alt = S[g + 3, cc]
    buyuk = (ymax - c >= 8) & (max2 - p0 <= 48) & (max2 < ymax) & (c < 200)
    kucuk = (kmax - kc >= 10) & (kmax2 - p0 <= 48) & (kmax2 < kmax) & (k_alt - kc >= 0) & (kc < 200)
    return buyuk | kucuk, sira, px, py, oz


# Eğitimde kullanılan yapay değişimler (testtekilerden farklı değerler)
COGALTMA = [
    lambda k, r: np.clip(k.astype(int) - 25, 0, 255).astype(np.uint8),
    lambda k, r: np.clip(k.astype(int) - 60, 0, 255).astype(np.uint8),
    lambda k, r: np.clip(k.astype(int) + 25, 0, 255).astype(np.uint8),
    lambda k, r: np.clip((k.astype(float) - 128) * 0.75 + 128, 0, 255).astype(np.uint8),
    lambda k, r: np.clip((k.astype(float) - 128) * 0.5 + 100, 0, 255).astype(np.uint8),
    lambda k, r: np.clip((k.astype(float) - 128) * 1.25 + 128, 0, 255).astype(np.uint8),
]


def S_onbellek(adlar, bozma, s, rng):
    """Her etiketli kare için (no, S, etiket) ve eski yöntem kararları."""
    sonuc = {}
    for ad in adlar:
        kareler = yeni.kareleri_oku(ad)
        etiketler = yeni.etiketleri_oku(ad)
        d = sim.yeni_durum()
        liste, eski = [], {}
        for i, kare in enumerate(kareler):
            v, x, y, _ = sim.kare_isle(bozma(kare, rng), d)
            if i in etiketler:
                et = dt.etiket_donustur(etiketler[i], s)
                liste.append((i, d["S"].astype(np.uint8).copy(), et))
                eski[i] = (v, x, y)
        sonuc[ad] = (liste, eski)
    return sonuc


def ornekler(onbellek, harita):
    yeni.ozellik_haritalari = harita
    return {ad: [(i, yeni.adaylari_sec(S.astype(np.int32)), et) for i, S, et in liste]
            for ad, (liste, _) in onbellek.items()}


def main():
    rng = np.random.default_rng(0)
    kisiler = {k: v for k, v in yeni.KISILER.items() if k != "arkadas"}
    tum_adlar = [ad for v in yeni.KISILER.values() for ad in v]

    print("Test bozulmaları için tamponlar hazırlanıyor...")
    test_onb = {ad_b: S_onbellek([a for v in kisiler.values() for a in v], bozma, s, rng)
                for ad_b, bozma, s in dt.BOZULMALAR}
    print("Eğitim (temiz + çoğaltma) tamponları hazırlanıyor...")
    egitim_onb = [S_onbellek(tum_adlar, lambda k, r: k, 1.0, rng)]
    egitim_onb += [S_onbellek(tum_adlar, f, 1.0, rng) for f in COGALTMA]

    secenekler = [("MEVCUT", ORIJINAL_HARITA, False), ("MEVCUT + ÇOĞALT", ORIJINAL_HARITA, True),
                  ("GÖRELİ", gorece_harita, False), ("GÖRELİ + ÇOĞALT", gorece_harita, True)]

    kisi_ad = {ad: k for k, v in yeni.KISILER.items() for ad in v}
    for sec_ad, harita, cogalt in secenekler:
        egitim_orn = [ornekler(onb, harita) for onb in (egitim_onb if cogalt else egitim_onb[:1])]
        modeller = {}
        for test in kisiler:
            egitim = [o for orn in egitim_orn for ad, liste in orn.items() if kisi_ad[ad] != test for o in liste]
            modeller[test] = yeni.egit(egitim)
        print(f"\n=== {sec_ad} ===")
        print(f"{'Bozulma':24s}  isabet  yanlış yer  kaçırma  y.alarm  aday-ilk4")
        for ad_b, _, _ in dt.BOZULMALAR:
            orn = ornekler(test_onb[ad_b], harita)
            T = dt.bos()
            listede = var = 0
            for ad, liste in orn.items():
                ag, ort, std, esik, _ = modeller[kisi_ad[ad]]
                karar = {i: yeni.karar_ver(ag, ort, std, a, esik) for i, a, _ in liste}
                dt.topla(T, olc.puanla({i: et for i, _, et in liste}, karar)[0])
                for _, a, et in liste:
                    if et[0] == 1:
                        var += 1
                        listede += any(np.hypot(x[1] - et[1], x[2] - et[2]) <= 10 for x in a)
            r = dt.oranlar(T)
            print(f"{ad_b:24s}  %{r[0]:5.1f}  %{r[1]:5.1f}     %{r[2]:5.1f}   %{r[3]:5.1f}   %{100*listede/max(var,1):5.1f}")
    yeni.ozellik_haritalari = ORIJINAL_HARITA


if __name__ == "__main__":
    main()
