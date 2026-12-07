# tools/cogaltma_deneyi.py
# Amaç: Eğitime ek çoğaltma (çok yüksek kontrast + farklı uzaklık) eklemenin etkisini ölçmek.
#   A) mevcut eğitim: temiz + 6 ışık değişimi
#   B) yeni eğitim : A + güçlü kontrast (x1.7, x2.2) + ölçek (x1.25, x0.8)
# Ölçüm:
#   1) GERÇEK kişiler (FPGA kamerası): her kişi, o kişi hariç eğitilmiş modelle.
#      Bozulmamış görüntüler + "daha yakın/uzak" ve "yüksek kontrast" bozulmaları.
#   2) YAPAY kaşlı açık göz görüntüleri (yapay_ir_kasli): bütün gerçek kişilerle eğitilmiş model.
# Kullanım:  py -3.9 tools\cogaltma_deneyi.py   (20-30 dakika)

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dayaniklilik_testi as dt   # noqa: E402
import eski_yontem_sim as sim     # noqa: E402
import olc                        # noqa: E402
import yeni_yontem as yeni        # noqa: E402

TEST_BOZULMA = [b for b in dt.BOZULMALAR if b[0] in
                ("bozulmamış", "yüksek kontrast (x1.4)", "%15 daha yakın", "%15 daha uzak", "daha parlak (+40)")]


def yapay_ornekler():
    k = yeni.kareleri_oku("yapay_ir_kasli")
    et = yeni.etiketleri_oku("yapay_ir_kasli")
    d = sim.yeni_durum()
    out = []
    for i, kare in enumerate(k):
        sim.kare_isle(kare, d)
        if i in et:
            out.append((i, yeni.adaylari_sec(d["S"]), et[i]))
    return out


def puan(model, ornekler):
    ag, ort, std, esik, _ = model
    karar = {i: yeni.karar_ver(ag, ort, std, a, esik) for i, a, _ in ornekler}
    T = dt.bos()
    dt.topla(T, olc.puanla({i: e for i, _, e in ornekler}, karar)[0])
    return T


def main():
    rng = np.random.default_rng(0)
    kisiler = {k: v for k, v in yeni.KISILER.items() if k != "arkadas"}
    print("Eğitim verileri (A ve B) hazırlanıyor...")
    A = {k: [o for ad in adlar for o in yeni.veri_hazirla_cogaltilmis(ad, ek=False)] for k, adlar in yeni.KISILER.items()}
    print("   A hazır")
    B = {k: [o for ad in adlar for o in yeni.veri_hazirla_cogaltilmis(ad, ek=True)] for k, adlar in yeni.KISILER.items()}
    print("   B hazır")

    print("Test görüntüleri hazırlanıyor...")
    testler = {}
    for ad_b, bozma, s in TEST_BOZULMA:
        testler[ad_b] = {}
        for kisi, adlar in kisiler.items():
            liste = []
            for ad in adlar:
                _, ornek, _ = dt.kayit_isle(ad, bozma, s, rng)
                liste += ornek
            testler[ad_b][kisi] = liste
    yapay = yapay_ornekler()

    for ad_v, V in (("A) mevcut eğitim", A), ("B) + güçlü kontrast ve ölçek", B)):
        print(f"\n=== {ad_v} ===")
        modeller = {k: yeni.egit([o for kk, orn in V.items() if kk != k for o in orn]) for k in kisiler}
        print(f"{'Gerçek kişiler (kişi hariç)':30s} isabet  yanlış yer  kaçırma  y.alarm")
        for ad_b, _, _ in TEST_BOZULMA:
            T = dt.bos()
            for kisi in kisiler:
                dt.topla(T, puan(modeller[kisi], testler[ad_b][kisi]))
            r = dt.oranlar(T)
            print(f"   {ad_b:27s} %{r[0]:5.1f}  %{r[1]:5.1f}     %{r[2]:5.1f}   %{r[3]:5.1f}")
        hepsi = yeni.egit([o for orn in V.values() for o in orn])
        r = dt.oranlar(puan(hepsi, yapay))
        print(f"   {'YAPAY kaşlı açık göz':27s} %{r[0]:5.1f}  %{r[1]:5.1f}     %{r[2]:5.1f}   %{r[3]:5.1f}")


if __name__ == "__main__":
    main()
