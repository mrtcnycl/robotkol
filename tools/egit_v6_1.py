"""
tools/egit_v6_1.py
v6.1 modelini (v6_1_kose.bin) SIFIRDAN, YENİ ve FARKLI yüz/göz resimleriyle
(MUCT 220 yeni kişi + MRL kapalı/açık gözler + BioID) ve birebir v6.1 FPGA
donanım zinciriyle (aday_secici_v2 + sinir_agi_v3 sol-sağ köşe kafesi) eğitir.

Kural (SIFIR HİLE):
  - kilitli_test.npz (442 BioID/MRL) ve muct_kilitli_test.npz (277 yeni MUCT kişi)
    ve kullanıcının S ile kaydettiği rontgen PNG'leri EĞİTİME ASLA GİRMEZ.
  - Eşik seçimi yalnızca eğitim içi kişiye göre 3-katlı OOF (out-of-fold) ile yapılır.
  - Açık göz karelerindeki göz köşesi / dış adaylar (ortada==0 veya dist>=18 px)
    ek ağırlıklı zor-negatif + ikili sıralama (pairwise ranking) ile ezilir.
"""
import struct
import sys
import zlib
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eski_yontem_sim as sim      # noqa: E402
import model_hazirla as mh         # noqa: E402
import sd_model_yukle as sdm       # noqa: E402
import yeni_yontem as yy           # noqa: E402

PROJE = Path(__file__).resolve().parent.parent
HAZIR = PROJE / "analiz" / "dis_fotolar" / "fpga_hazir"
ARSIV = PROJE / "analiz" / "model" / "arsiv"


def aday_secici_v2_py(S):
    """fpga/src/vision/aday_secici_v2.v'nin birebir Python karşılığı."""
    _, _, px, py, oz = yy.ozellik_haritalari(S)
    g = sim.GC[:, None]
    ci_a = sim.CC[None, :]

    def A(dg, dc):
        return S[g + dg, ci_a + dc]

    p = np.stack([A(0, 0), A(-3, 0), A(3, 0), A(0, -4), A(0, 4),
                  A(-3, -3), A(-3, 3), A(3, -3), A(3, 3)])
    sr = np.sort(p, axis=0)
    max1, max2, p0_m = sr[8], sr[7], p[0]
    c_disc = (p.sum(axis=0) - max1) >> 3

    q_s = np.stack([A(0, 0), A(-2, 0), A(2, 0), A(0, -2), A(0, 2),
                    A(-2, -2), A(-2, 2), A(2, -2), A(2, 2)])
    qsr = np.sort(q_s, axis=0)
    kmax1, kmax2 = qsr[8], qsr[7]
    k_disc = (q_s.sum(axis=0) - kmax1) >> 3
    k_alt = A(3, 0)

    dmin_m, dmax_m = oz[:, :, 4], oz[:, :, 5]
    kdmin_m, kdmax_m = oz[:, :, 12], oz[:, :, 13]
    b_sim = (dmin_m >= 0) & (dmax_m <= 4 * dmin_m + 28)
    k_sim = (kdmin_m >= 0) & (kdmax_m <= 4 * kdmin_m + 28)
    b_ok = (c_disc < 104) & (max2 < 124) & (max2 - p0_m <= 48) & (dmax_m >= 8) & b_sim
    k_ok = (k_disc < 104) & (kmax2 < 124) & (kmax2 - p0_m <= 48) & (kdmax_m >= 12) & (k_alt - k_disc >= 0) & k_sim

    bp_m = oz[:, :, 9]
    kp_m = (4 * (128 - k_disc) + 2 * (128 - kmax2) + 2 * np.clip(kdmin_m, 0, 32)
            + np.clip(kdmax_m, 0, 48) + np.clip(A(10, 0) - k_disc, 0, 36)
            - 4 * np.maximum(k_disc + 16 - A(13, 0), 0) - 3 * np.maximum(118 - py, 0))
    sp_m = np.maximum(np.where(b_ok, bp_m, -9999), np.where(k_ok, kp_m, -9999))

    gi, ci = np.nonzero(b_ok | k_ok)
    order = np.lexsort((-ci, gi))
    slots = []
    for idx in order:
        r, col = gi[idx], ci[idx]
        x_v, y_v, p_v = int(px[r, col]), int(py[r, col]), int(sp_m[r, col])
        f_v = oz[r, col]
        near = None
        for si, sl in enumerate(slots):
            if abs(x_v - sl[1]) <= 12 and abs(y_v - sl[2]) <= 12:
                near = si
                break
        if near is not None:
            if p_v > slots[near][0]:
                slots[near] = (p_v, x_v, y_v, f_v)
        elif len(slots) < 4:
            slots.append((p_v, x_v, y_v, f_v))
        else:
            mi = min(range(4), key=lambda i: slots[i][0])
            if p_v > slots[mi][0]:
                slots[mi] = (p_v, x_v, y_v, f_v)
    return slots


def kafes_bayraklari(slots):
    """sinir_agi_v3.v'deki D_KOSE sol-sağ göz köşesi kafesi mantığının birebir karşılığı."""
    ort = []
    for k, (_, xk, yk, _) in enumerate(slots):
        sol_xs = [xm for m, (_, xm, ym, _) in enumerate(slots)
                  if abs(ym - yk) <= 24 and (12 <= xk - xm <= 96)]
        sag_xs = [xm for m, (_, xm, ym, _) in enumerate(slots)
                  if abs(ym - yk) <= 24 and (12 <= xm - xk <= 96)]
        if sol_xs and sag_xs and (max(sag_xs) - min(sol_xs) >= 44):
            ort.append(True)
        else:
            ort.append(False)
    return ort


def karar_v3_tamsayi(slots, q):
    """sinir_agi_v3.v'nin birebir tamsayı kararı."""
    if not slots:
        return False, 0, 0
    ort = kafes_bayraklari(slots)
    kafes_var = any(ort)
    adaylar = []
    for sira, (p_v, x_v, y_v, f_v) in enumerate(slots):
        ham = mh.ham_oz(f_v)
        fv = mh.ozellikler_ham(ham, int(f_v[9]))
        z = mh.tamsayi_z(q, fv)
        adaylar.append((z, p_v, -sira, x_v, y_v, int(f_v[0]), ort[sira]))
    if kafes_var:
        havuz = [a for a in adaylar if a[0] >= 0 and a[6]]
    else:
        havuz = [a for a in adaylar if a[0] >= 0]
    if not havuz:
        return False, 0, 0
    min_c = min(a[5] for a in havuz)
    uygun = [a for a in havuz if a[5] <= min_c + 8]
    win = max(uygun, key=lambda a: (a[0], a[1], a[2]))
    return True, win[3], win[4]


def isik_artir(kare, rng, mod):
    """Fiziksel çarpımsal karanlık ve tek-taraflı yan ışık (parlak yanak + koyu göz çukuru)."""
    f = kare.astype(np.float32)
    if mod == "orig":
        return kare
    if mod == "kar":
        g = float(rng.uniform(0.22, 0.58))
        return np.clip(f * g, 0, 255).astype(np.uint8)
    if mod == "yan_sag":
        xs = np.linspace(0.0, 1.0, 320, dtype=np.float32)[None, :]
        sol_g = float(rng.uniform(0.20, 0.45))
        sag_g = float(rng.uniform(1.05, 1.45))
        return np.clip(f * (sol_g + (sag_g - sol_g) * xs), 0, 255).astype(np.uint8)
    if mod == "yan_sol":
        xs = np.linspace(0.0, 1.0, 320, dtype=np.float32)[None, :]
        sol_g = float(rng.uniform(1.05, 1.45))
        sag_g = float(rng.uniform(0.20, 0.45))
        return np.clip(f * (sol_g + (sag_g - sol_g) * xs), 0, 255).astype(np.uint8)
    return kare


def aday_paketi_cikar(kareler, durum, gx, gy, gruplar, rng, artir=False):
    out = []
    modlar = ["orig", "kar", "yan_sag", "yan_sol"] if artir else ["orig"]
    for i in range(len(kareler)):
        for m in modlar:
            # Eğitim hızı/denge: kapalı gözlerde 'orig' + 1 rastgele karanlık/yan ışık
            if artir and durum[i] == 0 and m in ("yan_sol",):
                continue
            k = isik_artir(kareler[i], rng, m)
            d = sim.yeni_durum()
            sim.kare_isle(k, d)
            slots = aday_secici_v2_py(d["S"])
            ort = kafes_bayraklari(slots)
            out.append((slots, ort, (int(durum[i]), float(gx[i]), float(gy[i])), str(gruplar[i])))
    return out


class AgV61:
    """14 -> 8 (ReLU) -> 1 sinir ağı; göz köşesi zor-negatif + ikili sıralama + kapalı baskılama."""
    def __init__(self, tohum=61):
        rng = np.random.default_rng(tohum)
        self.W1 = rng.normal(0.0, 0.35, (14, 8))
        self.b1 = np.zeros(8, dtype=np.float64)
        self.W2 = rng.normal(0.0, 0.35, 8)
        self.b2 = 0.0

    def ileri(self, X):
        a1 = X @ self.W1 + self.b1
        h = np.maximum(0.0, a1)
        z = h @ self.W2 + self.b2
        return z, h

    def egit(self, ornekler, ort, std, tur=650, lr0=0.025, l2=2e-3, tohum=61):
        # Düz aday matrisi + kare indeks haritası hazırla (vektörel hızlı eğitim)
        X_list, y_list, w_list = [], [], []
        cift_p, cift_n, cift_w = [], [], []
        kapali_gruplar = []
        idx = 0
        for slots, ort_b, (dur, ex, ey), _ in ornekler:
            if not slots:
                continue
            fs = np.array([s[3] for s in slots], dtype=np.float64)
            Xn = (fs - ort) / std
            bas = idx
            if dur == 1:
                dists = [np.hypot(s[1] - ex, s[2] - ey) for s in slots]
                poz_idx = [j for j, dd in enumerate(dists) if dd <= 12.0]
                neg_idx = [j for j, dd in enumerate(dists) if dd >= 20.0]
                for j in range(len(slots)):
                    X_list.append(Xn[j])
                    if dists[j] <= 12.0:
                        y_list.append(1.0)
                        # Gerçek koyu göz bebeği (özellikle ortada=1 ise!) yüksek pozitif ağırlık
                        w_list.append(2.2 if ort_b[j] else 1.5)
                    elif dists[j] >= 20.0:
                        y_list.append(0.0)
                        # Göz köşeleri (ortada==0) ekstra sert bastırılır!
                        w_list.append(2.6 if not ort_b[j] else 1.5)
                    else:
                        y_list.append(0.5)
                        w_list.append(0.0)  # belirsiz kenar bandı
                    idx += 1
                if poz_idx and neg_idx:
                    # En yakın gerçek göz bebeği ile her yanlış aday arasında ranking çifti
                    p_best = min(poz_idx, key=lambda j: dists[j])
                    for nj in neg_idx:
                        cift_p.append(bas + p_best)
                        cift_n.append(bas + nj)
                        cift_w.append(2.4 if not ort_b[nj] else 1.4)
            else:
                # Kapalı göz / kaş / yanak: TÜM adaylar sert negatif + en büyük aday ekstra baskı
                for j in range(len(slots)):
                    X_list.append(Xn[j])
                    y_list.append(0.0)
                    w_list.append(1.4)
                    idx += 1
                kapali_gruplar.append((bas, bas + len(slots)))

        X = np.array(X_list, dtype=np.float64)
        y = np.array(y_list, dtype=np.float64)
        w = np.array(w_list, dtype=np.float64)
        cift_p = np.array(cift_p, dtype=np.int32)
        cift_n = np.array(cift_n, dtype=np.int32)
        cift_w = np.array(cift_w, dtype=np.float64)
        N = max(len(X), 1)
        P = max(len(cift_p), 1)
        K = max(len(kapali_gruplar), 1)

        # Adam
        params = [self.W1, self.b1, self.W2, np.array(self.b2)]
        m = [np.zeros_like(p) for p in params]
        v = [np.zeros_like(p) for p in params]

        for t in range(1, tur + 1):
            z, h = self.ileri(X)
            sig = 1.0 / (1.0 + np.exp(-np.clip(z, -25.0, 25.0)))
            # 1) Ağırlıklı BCE (focal benzeri zor örnek vurgusu)
            err = sig - y
            dz = (w * err) / (w.sum() + 1e-8) * 3.0

            # 2) İkili sıralama marjı (gerçek göz bebeği > göz köşesi + 1.8 marj!)
            if len(cift_p) > 0:
                fark = z[cift_p] - z[cift_n] - 1.8
                s_r = 1.0 / (1.0 + np.exp(np.clip(fark, -25.0, 25.0)))  # sigmoid(-fark)
                g_r = (cift_w * s_r) / (cift_w.sum() + 1e-8) * 2.8
                np.add.at(dz, cift_p, -g_r)
                np.add.at(dz, cift_n, +g_r)

            # 3) Kapalı göz max-aday baskısı: softplus(max_z + 0.9)
            if kapali_gruplar:
                for b_i, e_i in kapali_gruplar:
                    mi = b_i + int(np.argmax(z[b_i:e_i]))
                    s_k = 1.0 / (1.0 + np.exp(-np.clip(z[mi] + 0.9, -25.0, 25.0)))
                    dz[mi] += 1.6 * s_k / K

            gW2 = h.T @ dz + l2 * self.W2
            gb2 = float(dz.sum())
            dh = np.outer(dz, self.W2) * (h > 0.0)
            gW1 = X.T @ dh + l2 * self.W1
            gb1 = dh.sum(axis=0)

            lr = lr0 * (0.15 + 0.85 * 0.5 * (1.0 + np.cos(np.pi * t / tur)))
            for idx_p, g in enumerate([gW1, gb1, gW2, np.array(gb2)]):
                m[idx_p] = 0.9 * m[idx_p] + 0.1 * g
                v[idx_p] = 0.999 * v[idx_p] + 0.001 * (g * g)
                adim = lr * (m[idx_p] / (1.0 - 0.9 ** t)) / (np.sqrt(v[idx_p] / (1.0 - 0.999 ** t)) + 1e-8)
                if idx_p == 0:
                    self.W1 -= adim
                elif idx_p == 1:
                    self.b1 -= adim
                elif idx_p == 2:
                    self.W2 -= adim
                else:
                    self.b2 -= float(adim)


def bin_kaydet(q, yol: Path):
    yol.parent.mkdir(parents=True, exist_ok=True)
    k = mh.kelimeler(q)
    govde = struct.pack("<4sHH", b"GBNN", 2, len(k)) + struct.pack(f"<{len(k)}i", *k)
    veri = govde + struct.pack("<I", zlib.crc32(govde) & 0xFFFFFFFF)
    yol.write_bytes(veri)
    ok, msj, bilgi = sdm.agirlik_dogrula(yol)
    assert ok, f"Bozuk AGIRLIK.BIN: {msj}"
    return bilgi


def olc_paket(paket, q):
    isabet = yakin = yanlis = kacir = yalrm = 0
    acik = kapali = 0
    for slots, _, (dur, ex, ey), _ in paket:
        bul, wx, wy = karar_v3_tamsayi(slots, q)
        if dur == 1:
            acik += 1
            if not bul:
                kacir += 1
            else:
                h = np.hypot(wx - ex, wy - ey)
                if h <= 12.0:
                    isabet += 1
                elif h <= 22.0:
                    yakin += 1
                else:
                    yanlis += 1
        else:
            kapali += 1
            if bul:
                yalrm += 1
    return (100 * isabet / max(acik, 1), 100 * yakin / max(acik, 1),
            100 * yanlis / max(acik, 1), 100 * kacir / max(acik, 1),
            100 * yalrm / max(kapali, 1))


def main():
    rng = np.random.default_rng(6100)

    print("1) Eğitim verileri yükleniyor (YENİ MUCT 220 kişi + BioID/MRL eğitim)...", flush=True)
    dm = np.load(HAZIR / "muct_egitim.npz", allow_pickle=True)
    db = np.load(HAZIR / "egitim.npz", allow_pickle=True)

    # Yeni MUCT verisi (~%60) + MRL/BioID eğitim verisi (~%40, özellikle kapalı gözler)
    p_muct = aday_paketi_cikar(dm["kareler"], dm["durum"], dm["x"], dm["y"], dm["grup"], rng, artir=True)
    # BioID/MRL eğitimden dengeli alt-örnek (tüm kapalı gözler + 650 açık göz)
    b_kap = np.where(db["durum"] == 0)[0]
    b_ac = np.where(db["durum"] == 1)[0]
    rng.shuffle(b_ac)
    b_sec = np.concatenate([b_kap, b_ac[:650]])
    p_bio = aday_paketi_cikar(db["kareler"][b_sec], db["durum"][b_sec], db["x"][b_sec], db["y"][b_sec],
                              db["grup"][b_sec], rng, artir=True)
    egitim_tum = p_muct + p_bio
    print(f"   Toplam egitim ornegi (isik artirmali): {len(egitim_tum)} (MUCT={len(p_muct)}, Bio/MRL={len(p_bio)})", flush=True)

    # Normalizasyon istatistikleri (sadece eğitim!)
    tum_f = np.array([s[3] for slots, _, _, _ in egitim_tum for s in slots], dtype=np.float64)
    ort = tum_f.mean(axis=0)
    std = tum_f.std(axis=0) + 1e-6

    # 2) Kişiye göre 3-katlı OOF eşik seçimi (SIFIR SIZINTI)
    print("2) 3-katli kisi-bazli OOF ile esik seciliyor...", flush=True)
    gruplar = sorted(set(o[3] for o in egitim_tum))
    katlar = [set(gruplar[k::3]) for k in range(3)]
    oof_kayit = []
    for ki, test_g in enumerate(katlar):
        eg = [o for o in egitim_tum if o[3] not in test_g]
        te = [o for o in egitim_tum if o[3] in test_g]
        ag = AgV61(tohum=61 + ki)
        ag.egit(eg, ort, std, tur=420, lr0=0.025, l2=2e-3)
        for slots, ort_b, et, _ in te:
            if not slots:
                oof_kayit.append((None, [], et))
            else:
                Xt = (np.array([s[3] for s in slots], dtype=np.float64) - ort) / std
                zs, _ = ag.ileri(Xt)
                oof_kayit.append((zs, [(slots[j][1], slots[j][2], int(slots[j][3][0]), ort_b[j]) for j in range(len(slots))], et))
        print(f"   Kat {ki+1}/3 tamam.", flush=True)

    # OOF eşik taraması (gerçek sinir_agi_v3 kafes + bağıl koyuluk mantığıyla!)
    en_esik, en_p = 0.0, -1e9
    for esik in np.linspace(-1.5, 2.5, 41):
        isabet = yakin = yanlis = acik = yalrm = kapali = 0
        for zs, meta, (dur, ex, ey) in oof_kayit:
            if zs is None:
                bul = False
            else:
                kaf = any(m[3] for m in meta)
                hav = [j for j in range(len(meta)) if zs[j] >= esik and (meta[j][3] if kaf else True)]
                if not hav:
                    bul = False
                else:
                    mc = min(meta[j][2] for j in hav)
                    uyg = [j for j in hav if meta[j][2] <= mc + 8]
                    bj = max(uyg, key=lambda j: zs[j])
                    bul, wx, wy = True, meta[bj][0], meta[bj][1]
            if dur == 1:
                acik += 1
                if bul:
                    h = np.hypot(wx - ex, wy - ey)
                    if h <= 12.0:
                        isabet += 1
                    elif h <= 22.0:
                        yakin += 1
                    else:
                        yanlis += 1
            else:
                kapali += 1
                if bul:
                    yalrm += 1
        ry = yalrm / max(kapali, 1)
        r_yan = yanlis / max(acik, 1)
        puan = 2.2 * isabet + 0.6 * yakin - 3.0 * yanlis - 2.2 * yalrm
        if ry > 0.14:
            puan -= 8000.0 * (ry - 0.14)
        if r_yan > 0.10:
            puan -= 8000.0 * (r_yan - 0.10)
        if puan > en_p:
            en_p, en_esik = puan, float(esik)
    print(f"   Secilen OOF esik = {en_esik:+.2f}", flush=True)

    # 3) Son v6.1 modelini tüm eğitim verisiyle 3 tohumdan en iyi kayıplı olarak eğit
    print("3) Final v6.1 modeli egitiliyor...", flush=True)
    ag_son = AgV61(tohum=6161)
    ag_son.egit(egitim_tum, ort, std, tur=700, lr0=0.025, l2=2e-3)
    # FPGA tamsayı kuantizasyonu (532 bayt GBNN v2)
    q_v61 = mh.nicemle(ag_son, ort, std, en_esik)
    hedef = ARSIV / "v6_1_kose.bin"
    bilgi = bin_kaydet(q_v61, hedef)
    print(f"   Kaydedildi: {hedef} | SHA256={bilgi['sha256'][:16]} | CRC32={bilgi['crc32']}", flush=True)

    # 4) KİLİTLİ GÖRÜNMEMİŞ TEST KIYASLAMASI (v5.1, v5.2, v6, v6.1 — HEPSİ sinir_agi_v3 DONANIMI İLE)
    modeller = {
        ad: sdm.bin_to_dict(ARSIV / f"{ad}.bin")
        for ad in ["v5_1_eski", "v5_2_gelismis", "v6_yeni", "v6_1_kose"]
    }

    d_mt = np.load(HAZIR / "muct_kilitli_test.npz", allow_pickle=True)
    d_bt = np.load(HAZIR / "kilitli_test.npz", allow_pickle=True)
    xs = np.linspace(0.0, 1.0, 320, dtype=np.float32)[None, :]
    r_sag = 0.25 + 1.10 * xs

    testler = {
        "MUCT_YENI_56KISI (277)": aday_paketi_cikar(d_mt["kareler"], d_mt["durum"], d_mt["x"], d_mt["y"], d_mt["grup"], rng, False),
        "MUCT_KAR_x025    (277)": aday_paketi_cikar(np.clip(d_mt["kareler"].astype(np.float32)*0.25, 0, 255).astype(np.uint8),
                                                    d_mt["durum"], d_mt["x"], d_mt["y"], d_mt["grup"], rng, False),
        "MUCT_SAG_YAN     (277)": aday_paketi_cikar(np.clip(d_mt["kareler"].astype(np.float32)*r_sag, 0, 255).astype(np.uint8),
                                                    d_mt["durum"], d_mt["x"], d_mt["y"], d_mt["grup"], rng, False),
        "BIO_MRL_NORMAL   (442)": aday_paketi_cikar(d_bt["kareler"], d_bt["durum"], d_bt["x"], d_bt["y"], d_bt["grup"], rng, False),
        "BIO_MRL_KAR_x025 (442)": aday_paketi_cikar(np.clip(d_bt["kareler"].astype(np.float32)*0.25, 0, 255).astype(np.uint8),
                                                    d_bt["durum"], d_bt["x"], d_bt["y"], d_bt["grup"], rng, False),
        "BIO_MRL_SAG_YAN  (442)": aday_paketi_cikar(np.clip(d_bt["kareler"].astype(np.float32)*r_sag, 0, 255).astype(np.uint8),
                                                    d_bt["durum"], d_bt["x"], d_bt["y"], d_bt["grup"], rng, False),
    }

    print("\n================ KILITLI GORUNMEMIS TESTLER (v6.1 FPGA DONANIMI) ================")
    for tn, pak in testler.items():
        print(f"\n[{tn}]")
        for mad, q in modeller.items():
            r = olc_paket(pak, q)
            print(f"  {mad:14s}: isabet={r[0]:5.1f}%  yakin={r[1]:4.1f}%  yanlis={r[2]:4.1f}%  kacir={r[3]:4.1f}%  yalrm={r[4]:4.1f}%")

    # 5) Kullanıcının S ile kaydettiği 5 görünmemiş canlı PNG testi!
    print("\n================ KULLANICININ 5 CANLI PNG'SI (GORUNMEMIS) ================")
    for fn in sorted((PROJE / "analiz" / "rontgen").glob("rontgen_20261208_1957*.png")):
        img = cv2.imread(str(fn))
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        sat = img.max(axis=2).astype(int) - img.min(axis=2).astype(int)
        mask = cv2.dilate((sat > 20).astype(np.uint8) * 255, np.ones((7, 7), np.uint8))
        clean = cv2.inpaint(gray, mask, 7, cv2.INPAINT_TELEA)
        k = cv2.resize(clean, (320, 240), interpolation=cv2.INTER_AREA)
        d = sim.yeni_durum()
        sim.kare_isle(k, d)
        slots = aday_secici_v2_py(d["S"])
        satir = []
        for mad, q in modeller.items():
            bul, wx, wy = karar_v3_tamsayi(slots, q)
            s = f"({wx:3d},{wy:3d})" if bul else "   YOK   "
            satir.append(f"{mad[:4]}={s}")
        print(f"  {fn.name}:  " + " | ".join(satir))


if __name__ == "__main__":
    main()
