# tools/aday_deneyi.py
# Amaç: Aday üretme filtresini değiştirmenin etkisini bilgisayarda ölçmek.
# Sorun: Mevcut aday filtresi 16x12 piksellik koyu bir disk arıyor. Açık renk gözde
# göz bebeği bu diskten küçük olduğu için aday bile olamıyor (kisi3'te 34 karenin 19'u).
#
# Denenen seçenekler (hepsi FPGA'da yapılabilecek şekilde):
#   A) MEVCUT     : bugünkü filtre (yeni_yontem.py)
#   B) GEVŞEK     : aynı büyük disk, şartlar gevşetilmiş (max2 < 150, yayılma <= 80)
#   C) KÜÇÜK DİSK : büyük diske EK olarak göz bebeği boyutunda küçük bir disk.
#                   Küçük disk 9 nokta: merkez, (0,±2), (±2,0), (±2,±2) alt-hücre (1 alt-hücre = 2 piksel).
#                   Çevre: aynı satırda ±5 alt-hücre. Aday = büyük disk şartı VEYA küçük disk şartı.
#                   Sinir ağına 4 ek özellik verilir (14 özellik -> 8 -> 1, 129 ağırlık).
#
# Her seçenek için eğitim/test KİŞİYE GÖRE ayrılır (test kişisi eğitimde hiç yok) ve
# eski yöntemle aynı ölçütlerle puanlanır.
#
# Kullanım (proje klasöründen):
#   py -3.9 tools\aday_deneyi.py

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eski_yontem_sim as sim   # noqa: E402
import olc                      # noqa: E402
import yeni_yontem as yeni      # noqa: E402


def haritalar(S, secenek):
    g = sim.GC[:, None]
    c = sim.CC[None, :]

    def A(dg, dc):
        return S[g + dg, c + dc]

    # --- büyük disk (mevcut) ---
    p = np.stack([A(0, 0), A(-3, 0), A(3, 0), A(0, -4), A(0, 4), A(-3, -3), A(-3, 3), A(3, -3), A(3, 3)])
    s = np.sort(p, axis=0)
    max1, max2, p0 = s[8], s[7], p[0]
    cd = (p.sum(axis=0) - max1) >> 3
    ya = np.maximum(A(0, -11), A(0, -14))
    yb = np.maximum(A(0, 11), A(0, 14))
    ymin, ymax = np.minimum(ya, yb), np.maximum(ya, yb)
    alt, kas = A(10, 0), A(13, 0)
    py = np.broadcast_to(2 * g + 2, cd.shape)
    px = np.broadcast_to(2 * c + 36, cd.shape)
    kasfark = np.maximum(cd + 16 - kas, 0)
    puan = (4 * (128 - cd) + 2 * (128 - max2) + 2 * np.clip(ymin - cd, 0, 32) + np.clip(ymax - cd, 0, 48)
            + np.clip(alt - cd, 0, 36) - 4 * kasfark - 3 * np.maximum(118 - py, 0))
    oz = [cd, max2, p0, max2 - p0, ymin - cd, ymax - cd, alt - cd, kas - cd, kasfark, puan]

    if secenek == "A":
        aday = (cd < 104) & (max2 < 124) & (max2 - p0 <= 48) & (ymax - cd >= 8)
        return aday, puan, px, py, np.stack(oz, axis=-1)
    if secenek == "B":
        aday = (cd < 110) & (max2 < 150) & (max2 - p0 <= 80) & (ymax - cd >= 8)
        return aday, puan, px, py, np.stack(oz, axis=-1)

    # --- C: küçük disk ---
    q = np.stack([A(0, 0), A(-2, 0), A(2, 0), A(0, -2), A(0, 2), A(-2, -2), A(-2, 2), A(2, -2), A(2, 2)])
    t = np.sort(q, axis=0)
    kmax1, kmax2 = t[8], t[7]
    kc = (q.sum(axis=0) - kmax1) >> 3
    ka = np.maximum(A(0, -5), A(0, -6))
    kb = np.maximum(A(0, 5), A(0, 6))
    kmin, kmax = np.minimum(ka, kb), np.maximum(ka, kb)
    kalt = A(3, 0)                                  # 6 piksel aşağısı (alt kapak / iris)
    kpuan = (4 * (128 - kc) + 2 * (128 - kmax2) + 2 * np.clip(kmin - kc, 0, 32) + np.clip(kmax - kc, 0, 48)
             + np.clip(alt - kc, 0, 36) - 4 * np.maximum(kc + 16 - kas, 0) - 3 * np.maximum(118 - py, 0))
    buyuk_ok = (cd < 104) & (max2 < 124) & (max2 - p0 <= 48) & (ymax - cd >= 8)
    kucuk_ok = (kc < 104) & (kmax2 < 124) & (kmax2 - q[0] <= 48) & (kmax - kc >= 12) & (kalt - kc >= 0)
    aday = buyuk_ok | kucuk_ok
    birlesik = np.maximum(np.where(buyuk_ok, puan, -9999), np.where(kucuk_ok, kpuan, -9999))
    oz += [kc, kmax2 - q[0], kmin - kc, kmax - kc]
    return aday, birlesik, px, py, np.stack(oz, axis=-1)


def deney(secenek, kareler_onbellek):
    yeni.ozellik_haritalari = lambda S: haritalar(S, secenek)
    veri = {}
    for kisi, adlar in yeni.KISILER.items():
        veri[kisi] = {}
        for ad in adlar:
            S_listesi, etiketler = kareler_onbellek[ad]
            veri[kisi][ad] = [(i, yeni.adaylari_sec(S), et) for i, S, et in zip(*S_listesi, etiketler)]
    sonuc = {}
    for test in veri:
        egitim = [o for k, kay in veri.items() if k != test for orn in kay.values() for o in orn]
        ag, ort, std, esik, _ = yeni.egit(egitim)
        T = dict(isabet=0, yakin=0, yanlis_yer=0, kacirma=0, yanlis_alarm=0, dogru_red=0)
        listede = var = 0
        for ad, orn in veri[test].items():
            karar = {}
            for i, adaylar, et in orn:
                karar[i] = yeni.karar_ver(ag, ort, std, adaylar, esik)
                if et[0] == 1:
                    var += 1
                    listede += any(np.hypot(a[1] - et[1], a[2] - et[2]) <= 10 for a in adaylar)
            s, _, _ = olc.puanla({i: et for i, _, et in orn}, karar)
            for k in T:
                T[k] += s[k]
        sonuc[test] = (T, listede, var)
    return sonuc


def main():
    print("Kareler bir kez işleniyor (alt-örnekli tamponlar)...")
    onbellek = {}
    for adlar in yeni.KISILER.values():
        for ad in adlar:
            kareler = yeni.kareleri_oku(ad)
            etiketler = yeni.etiketleri_oku(ad)
            d = sim.yeni_durum()
            nolar, Sler, ets = [], [], []
            for i, kare in enumerate(kareler):
                sim.kare_isle(kare, d)
                if i in etiketler:
                    nolar.append(i)
                    Sler.append(d["S"].copy())
                    ets.append(etiketler[i])
            onbellek[ad] = ((nolar, Sler), ets)

    adlar_sec = {"A": "MEVCUT", "B": "GEVŞEK", "C": "KÜÇÜK DİSK"}
    tum = {}
    for sec in "ABC":
        print(f"\n=== {sec}) {adlar_sec[sec]} ===")
        sonuc = deney(sec, onbellek)
        tum[sec] = sonuc
        top = dict(isabet=0, yakin=0, yanlis_yer=0, kacirma=0, yanlis_alarm=0, dogru_red=0)
        tl = tv = 0
        for kisi, (T, listede, var) in sonuc.items():
            v = T["isabet"] + T["yakin"] + T["yanlis_yer"] + T["kacirma"]
            n = T["yanlis_alarm"] + T["dogru_red"]
            print(f"   {kisi:8s} isabet %{100*T['isabet']/v:5.1f}  yanlış yer %{100*T['yanlis_yer']/v:5.1f}"
                  f"  kaçırma %{100*T['kacirma']/v:5.1f}  yanlış alarm %{100*T['yanlis_alarm']/max(n,1):5.1f}"
                  f"  doğru aday ilk 4'te %{100*listede/max(var,1):5.1f}  (n={v}/{n})")
            for k in top:
                top[k] += T[k]
            tl += listede
            tv += var
        v = top["isabet"] + top["yakin"] + top["yanlis_yer"] + top["kacirma"]
        n = top["yanlis_alarm"] + top["dogru_red"]
        print(f"   {'TOPLAM':8s} isabet %{100*top['isabet']/v:5.1f}  yanlış yer %{100*top['yanlis_yer']/v:5.1f}"
              f"  kaçırma %{100*top['kacirma']/v:5.1f}  yanlış alarm %{100*top['yanlis_alarm']/max(n,1):5.1f}"
              f"  doğru aday ilk 4'te %{100*tl/max(tv,1):5.1f}")


if __name__ == "__main__":
    main()
