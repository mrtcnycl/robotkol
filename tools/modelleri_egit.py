# tools/modelleri_egit.py
# Amaç: HİLESİZ, sıfır veri sızıntılı iki yeni model üretmek:
#   1) v5_2_gelismis.bin (v5.2): v5.1'in (gerçek OV7670) ağırlıklarından başlar,
#      elastik çapa (v5.1'i unutmadan!) + ikili sıralama kaybı (Ranking Margin Loss)
#      + burun kökü/kaş zor-negatif madenciliği ile ince ayar yapar.
#   2) v6_yeni.bin (v6): Sıfırdan, ikili sıralama kaybı + kapalı göz tepe bastırma
#      + karanlık/sağ-sol yan ışık çoğaltmasıyla eğitilir.
#
# Sıfır hile garantisi:
#   - kilitli_test.npz EĞİTİMDE VE EŞİK SEÇİMİNDE ASLA KULLANILMAZ.
#   - Tüm hiperparametreler ve eşikler SADECE eğitim içi görünmemiş-grup (OOF)
#     doğrulamayla seçilir.
#   - v5_1_eski.bin ASLA değiştirilmez.

import struct
import sys
import zlib
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eski_yontem_sim as sim      # noqa: E402
import model_hazirla as mh         # noqa: E402
import olc                         # noqa: E402
import sd_model_yukle as sdm       # noqa: E402
import yeni_yontem as yeni         # noqa: E402

PROJE = Path(__file__).resolve().parent.parent
HAZIR = PROJE / "analiz" / "dis_fotolar" / "fpga_hazir"
ARSIV = PROJE / "analiz" / "model" / "arsiv"
ROI = (90, 104, 230, 184)


def _parlak(k, fark):
    return np.clip(k.astype(np.int32) + fark, 0, 255).astype(np.uint8)


def _kontrast(k, kat, merkez=128.0):
    return np.clip((k.astype(np.float32) - 128.0) * kat + merkez, 0, 255).astype(np.uint8)


def _yan_isik(k, yon: int, guc: float):
    x = np.linspace(-1.0, 1.0, k.shape[1], dtype=np.float32)[None, :] * (-yon)
    return np.clip(k.astype(np.float32) + x * guc, 0, 255).astype(np.uint8)


def _karanlik_gurultu(k, karart, sigma, rng):
    g = k.astype(np.float32) + karart + rng.normal(0.0, sigma, k.shape).astype(np.float32)
    return np.clip(g, 0, 255).astype(np.uint8)


def _carp_karart(k, kat, sigma=0.0, rng=None):
    """Fiziksel karanlık: çıkarma değil ÇARPMA! (Göz akı-göz bebeği kontrastı da orantılı küçülür.)"""
    g = k.astype(np.float32) * kat
    if sigma > 0.0 and rng is not None:
        g += rng.normal(0.0, sigma, k.shape).astype(np.float32)
    return np.clip(g, 0, 255).astype(np.uint8)


def _yan_isik_carp(k, yon: int, karanlik_uc=0.18, parlak_uc=1.05):
    """Gerçek yan ışık (tek taraf parlak yanak/şakak, göz çukuru karanlık Y~20-35!)."""
    t = np.linspace(0.0, 1.0, k.shape[1], dtype=np.float32)[None, :]
    if yon < 0:
        t = 1.0 - t
    # Üstel eğim: göz çukuru karanlık, tek yanak kenarı aniden parlak (gerçek LED testi!)
    egim = karanlik_uc + (parlak_uc - karanlik_uc) * (t ** 2.0)
    return np.clip(k.astype(np.float32) * egim, 0, 255).astype(np.uint8)


def egitim_cogaltmalari(rng):
    return [
        lambda k: k,
        lambda k: _carp_karart(k, 0.55, 2.0, rng),          # loş oda (Y ~ 65)
        lambda k: _carp_karart(k, 0.35, 3.0, rng),          # karanlık oda (Y ~ 42)
        lambda k: _carp_karart(k, 0.22, 3.5, rng),          # çok karanlık oda (Y ~ 25!)
        lambda k: _parlak(k, +20),                          # parlak ön ışık
        lambda k: _yan_isik_carp(k, +1, 0.18, 1.05),        # sağdan sert yan ışık (sol göz çukuru karanlık)
        lambda k: _yan_isik_carp(k, -1, 0.18, 1.05),        # soldan sert yan ışık (sağ göz çukuru karanlık)
        lambda k: _karanlik_gurultu(_carp_karart(k, 0.40), 0, 6.5, rng),  # karanlık + OV7670 AGC gürültüsü
    ]


def ornek_cikar(kareler, durumlar, xs, ys, gruplar, bozmalar):
    sonuc = []
    for bi, f in enumerate(bozmalar):
        for i in range(len(kareler)):
            d = sim.yeni_durum()
            sim.kare_isle(f(kareler[i]), d)
            adaylar = yeni.adaylari_sec(d["S"])
            et = (int(durumlar[i]), int(xs[i]), int(ys[i]))
            sonuc.append((i, adaylar, et, str(gruplar[i])))
        print(f"   çoğaltma {bi + 1}/{len(bozmalar)} ({len(sonuc)} kare)", flush=True)
    return sonuc


def v5_ondalik_coz():
    """analiz/model/model.npz içindeki v5.1 tamsayı ağırlıklarının BİREBİR ondalıklı karşılığı."""
    d = np.load(str(PROJE / "analiz" / "model" / "model.npz"))
    F1 = int(d["F1"])
    F2 = int(d["F2"])
    W1 = d["W1"].astype(np.float64).T / (2.0 ** F1)          # (14, 8)
    b1 = d["B1"].astype(np.float64) / (2.0 ** F1)            # (8,)
    W2 = d["W2"].astype(np.float64) / (2.0 ** F2)            # (8,)
    b2 = float(d["B2"]) / (2.0 ** (mh.FH + F2))
    return W1, b1, W2, b2


def paketle_egitim(ornekler):
    """Örnek listesini vektörize BCE + İkili Sıralama (Ranking) + Kapalı-Göz Bastırma için hazırlar."""
    X_list, Y_list, W_list = [], [], []
    # İkili sıralama çiftleri (pozitif_idx, zor_negatif_idx)
    pair_pos, pair_neg = [], []
    # Kapalı göz / göz-yok karelerinin aday aralıkları
    yok_gruplar = []

    for _, adaylar, (durum, ex, ey) in ornekler:
        if not adaylar:
            continue
        bas = len(X_list)
        poz_i, zor_neg_i = [], []
        for k, a in enumerate(adaylar):
            idx = bas + k
            X_list.append(a[3])
            if durum == 1:
                h = np.hypot(a[1] - ex, a[2] - ey)
                if h <= 9.0:
                    Y_list.append(1.0)
                    W_list.append(4.2)   # Açık göz bebeğini kaçırmamak için güçlü pozitif ağırlık
                    poz_i.append(idx)
                elif h <= 14.0:
                    Y_list.append(0.0)
                    W_list.append(0.25)
                else:
                    # ZOR NEGATİF (kaş, burun kökü deliği, göz kenarı!)
                    Y_list.append(0.0)
                    W_list.append(2.2)
                    zor_neg_i.append(idx)
            else:
                # Kapalı göz veya saf kaş/burun karesi -> kesinlikle 0!
                Y_list.append(0.0)
                W_list.append(1.6)
        if durum == 1 and poz_i and zor_neg_i:
            # En yakın pozitif ile her zor negatif arasında sıralama çifti kur
            p0 = poz_i[0]
            for ni in zor_neg_i:
                pair_pos.append(p0)
                pair_neg.append(ni)
        elif durum == 0:
            yok_gruplar.append((bas, len(X_list)))

    return (
        np.array(X_list, dtype=np.float64),
        np.array(Y_list, dtype=np.float64),
        np.array(W_list, dtype=np.float64),
        np.array(pair_pos, dtype=np.int64),
        np.array(pair_neg, dtype=np.int64),
        yok_gruplar,
    )


class GelismisAg:
    """sinir_agi.v ile birebir (14->8 ReLU->1) mimari; İkili Sıralama + Elastik Çapa destekli."""
    def __init__(self, W1, b1, W2, b2):
        self.W1 = W1.copy()
        self.b1 = b1.copy()
        self.W2 = W2.copy()
        self.b2 = float(b2)

    @classmethod
    def sifirdan(cls, n_giris, tohum=0):
        r = np.random.default_rng(tohum)
        return cls(
            r.normal(0, 0.35, (n_giris, yeni.GIZLI)),
            np.zeros(yeni.GIZLI),
            r.normal(0, 0.35, yeni.GIZLI),
            0.0,
        )

    def ileri(self, Xn):
        h = np.maximum(Xn @ self.W1 + self.b1, 0.0)
        return h @ self.W2 + self.b2, h

    def egit(self, Xn, Y, w_bce, pair_pos, pair_neg, yok_gruplar,
             tur=1400, ogrenme=0.015, l2=3e-3, rank_w=1.5, margin=1.5,
             yok_w=0.8, capa=None, capa_l=0.0):
        params = [self.W1, self.b1, self.W2]
        m = [np.zeros_like(p) for p in params] + [0.0]
        v = [np.zeros_like(p) for p in params] + [0.0]
        w_sum = max(float(w_bce.sum()), 1.0)
        n_pair = max(len(pair_pos), 1)
        n_yok = max(len(yok_gruplar), 1)

        for t in range(1, tur + 1):
            z, h = self.ileri(Xn)
            zc = np.clip(z, -25.0, 25.0)
            p = 1.0 / (1.0 + np.exp(-zc))

            # 1) Ağırlıklı BCE gradyanı
            dz = (p - Y) * w_bce / w_sum

            # 2) İkili Sıralama (Ranking Margin) gradyanı: z_pos - z_neg > margin
            if len(pair_pos) > 0 and rank_w > 0:
                diff = np.clip(margin - (z[pair_pos] - z[pair_neg]), -25.0, 25.0)
                s = (rank_w / n_pair) / (1.0 + np.exp(-diff))
                np.add.at(dz, pair_pos, -s)
                np.add.at(dz, pair_neg, +s)

            # 3) Kapalı göz / kaş / burun karesinde EN YÜKSEK adayı ayrıca aşağı bastır
            if yok_gruplar and yok_w > 0:
                kats = yok_w / n_yok
                for bas, bit in yok_gruplar:
                    jmax = bas + int(np.argmax(z[bas:bit]))
                    zm = min(max(z[jmax] + 0.8, -25.0), 25.0)
                    dz[jmax] += kats / (1.0 + np.exp(-zm))

            gW2 = h.T @ dz + l2 * self.W2
            gb2 = float(dz.sum())
            dh = np.outer(dz, self.W2) * (h > 0.0)
            gW1 = Xn.T @ dh + l2 * self.W1
            gb1 = dh.sum(axis=0)

            # 4) Elastik çapa (v5.2 için: v5.1 ağırlıklarından kopmayı engeller!)
            if capa is not None and capa_l > 0:
                cW1, cb1, cW2, cb2 = capa
                gW1 += capa_l * (self.W1 - cW1)
                gb1 += capa_l * (self.b1 - cb1)
                gW2 += capa_l * (self.W2 - cW2)
                gb2 += capa_l * 0.25 * (self.b2 - cb2)

            # Cosine öğrenme oranı azalması
            lr = ogrenme * (0.2 + 0.8 * 0.5 * (1.0 + np.cos(np.pi * t / tur)))
            grads = [gW1, gb1, gW2, gb2]
            for i, g in enumerate(grads):
                m[i] = 0.9 * m[i] + 0.1 * g
                v[i] = 0.999 * v[i] + 0.001 * (g * g)
                adim = lr * (m[i] / (1.0 - 0.9 ** t)) / (np.sqrt(v[i] / (1.0 - 0.999 ** t)) + 1e-8)
                if i == 0:
                    self.W1 -= adim
                elif i == 1:
                    self.b1 -= adim
                elif i == 2:
                    self.W2 -= adim
                else:
                    self.b2 -= float(adim)


def sert_puan(oof_tahmin, esik, max_yalrm=0.13, max_yanlis=0.13):
    """Kısıtlı OOF puanı (Neyman-Pearson): görünmemiş gruplarda yanlış alarm <= max_yalrm ve
    yanlış yer <= max_yanlis şartını sağlayan eşikler arasında isabeti en yüksek tutar."""
    isabet = yakin = yanlis = var = yalrm = yok = 0
    for zmax, x, y, (durum, ex, ey) in oof_tahmin:
        bul = (zmax is not None) and (zmax >= esik)
        if durum == 1:
            var += 1
            if bul:
                h = np.hypot(x - ex, y - ey)
                if h <= 8.0:
                    isabet += 1
                elif h <= 15.0:
                    yakin += 1
                else:
                    yanlis += 1
        else:
            yok += 1
            if bul:
                yalrm += 1
    r_yalrm = yalrm / max(yok, 1)
    r_yanlis = yanlis / max(var, 1)
    puan = 2.0 * isabet + 0.8 * yakin - 2.6 * yanlis - 2.0 * yalrm
    # Sınır aşılırsa ağır ceza (OOF kısıtını kesin koru)
    if r_yalrm > max_yalrm:
        puan -= 5000.0 * (r_yalrm - max_yalrm)
    if r_yanlis > max_yanlis:
        puan -= 5000.0 * (r_yanlis - max_yanlis)
    return puan


def oof_degerlendir(ornekler_grup, egit_fn, max_yalrm=0.13, max_yanlis=0.13):
    gruplar = sorted(set(o[3] for o in ornekler_grup))
    katlar = [set(gruplar[k::3]) for k in range(3)]
    oof_tahmin = []
    for test_g in katlar:
        eg = [(i, a, et) for i, a, et, g in ornekler_grup if g not in test_g]
        te = [(i, a, et) for i, a, et, g in ornekler_grup if g in test_g]
        ag, ort, std = egit_fn(eg)
        for _, adaylar, et in te:
            if not adaylar:
                oof_tahmin.append((None, -1, -1, et))
            else:
                Xt = (np.array([a[3] for a in adaylar], dtype=np.float64) - ort) / std
                z, _ = ag.ileri(Xt)
                bi = int(np.argmax(z))
                oof_tahmin.append((float(z[bi]), adaylar[bi][1], adaylar[bi][2], et))
    en_esik, en_p = 0.0, -1e9
    for esik in np.linspace(-2.0, 3.5, 56):
        p = sert_puan(oof_tahmin, esik, max_yalrm=max_yalrm, max_yanlis=max_yanlis)
        if p > en_p:
            en_esik, en_p = float(esik), p
    return en_p, en_esik


def bin_kaydet(q, yol: Path):
    yol.parent.mkdir(parents=True, exist_ok=True)
    k = mh.kelimeler(q)
    govde = struct.pack("<4sHH", b"GBNN", 2, len(k)) + struct.pack(f"<{len(k)}i", *k)
    veri = govde + struct.pack("<I", zlib.crc32(govde) & 0xFFFFFFFF)
    yol.write_bytes(veri)
    ok, msj, bilgi = sdm.agirlik_dogrula(yol)
    assert ok, f"Bozuk AGIRLIK.BIN: {msj}"
    return bilgi


def kilitli_kiyas(te, modeller):
    rng_t = np.random.default_rng(999)
    senaryolar = [
        ("Normal ışık",                lambda k: k),
        ("Loş oda (x0.50)",            lambda k: _carp_karart(k, 0.50)),
        ("Çok karanlık oda (x0.25)",   lambda k: _carp_karart(k, 0.25, 2.5, rng_t)),
        ("Sağdan sert yan ışık",       lambda k: _yan_isik_carp(k, +1, 0.20, 1.00)),
        ("Soldan sert yan ışık",       lambda k: _yan_isik_carp(k, -1, 0.20, 1.00)),
        ("Karanlık + ağır gürültü",    lambda k: _karanlik_gurultu(_carp_karart(k, 0.35), 0, 8.0, rng_t)),
    ]
    kareler, durumlar, xs, ys = te["kareler"], te["durum"], te["x"], te["y"]
    etiketler = {i: (int(durumlar[i]), int(xs[i]), int(ys[i])) for i in range(len(kareler))}

    print("\n=== KİLİTLİ GÖRÜNMEMİŞ-KİŞİLER TESTİ (3 MODEL + ESKİ KURAL) ===", flush=True)
    for s_ad, bozma in senaryolar:
        eski, aday_h = {}, {}
        ys_ort = []
        for i in range(len(kareler)):
            d = sim.yeni_durum()
            k = bozma(kareler[i])
            v, x, y, _ = sim.kare_isle(k, d)
            eski[i] = (v, x, y)
            aday_h[i] = yeni.adaylari_sec(d["S"])
            ys_ort.append(float(k[ROI[1]:ROI[3], ROI[0]:ROI[2]].mean()))
        var_k = [i for i, e in etiketler.items() if e[0] == 1]
        aday_or = 100.0 * sum(
            any(np.hypot(a[1] - etiketler[i][1], a[2] - etiketler[i][2]) <= 10 for a in aday_h[i])
            for i in var_k
        ) / max(len(var_k), 1)
        print(f"[{s_ad}]  (ROI Y={np.mean(ys_ort):5.1f}, aday-ilk4=%{aday_or:5.1f})", flush=True)

        def yaz(ad, karar):
            say, hat, _ = olc.puanla(etiketler, karar)
            var = say["isabet"] + say["yakin"] + say["yanlis_yer"] + say["kacirma"]
            yok = say["yanlis_alarm"] + say["dogru_red"]
            p = lambda n, t: f"%{100 * n / t:5.1f}" if t else "   -  "
            med = f"{np.median(hat):4.1f}px" if hat else "  -   "
            print(f"   {ad:18s} | isabet {p(say['isabet'], var)} | yakin {p(say['yakin'], var)} | "
                  f"yanlis {p(say['yanlis_yer'], var)} | kacir {p(say['kacirma'], var)} | "
                  f"y.alrm {p(say['yanlis_alarm'], yok)} | med {med}", flush=True)

        yaz("ESKİ (kural)", eski)
        for ad, q in modeller:
            karar = {i: mh.karar_tamsayi(q, aday_h[i]) for i in range(len(kareler))}
            yaz(ad, karar)
        print(flush=True)


def main():
    eg = np.load(str(HAZIR / "egitim.npz"))
    te = np.load(str(HAZIR / "kilitli_test.npz"))
    rng = np.random.default_rng(77)

    print("1) Eğitim örnekleri çıkarılıyor (burun kökü + kaş + kapalı göz + karanlık/yan ışık)...", flush=True)
    # 900 dengeli eğitim karesi x 8 ışık = 7200 örnek
    eg_ind = np.arange(0, len(eg["kareler"]), 2)
    eg_orn = ornek_cikar(eg["kareler"][eg_ind], eg["durum"][eg_ind], eg["x"][eg_ind],
                         eg["y"][eg_ind], eg["grup"][eg_ind], egitim_cogaltmalari(rng))
    eg_duz = [(i, a, et) for i, a, et, _ in eg_orn]

    # =========================================================================
    # MODEL A: v5.2 (v5.1 ağırlıklarından elastik çapalı ince ayar)
    # =========================================================================
    print("\n2) v5.2 eğitiliyor (v5.1 elastik çapa + burun kökü / kaş sıralama kaybı)...", flush=True)
    W1_v5, b1_v5, W2_v5, b2_v5 = v5_ondalik_coz()

    def v52_egit_fn(eg_liste, capa_l, rank_w):
        X, Y, w_bce, pp, pn, yg = paketle_egitim(eg_liste)
        ort, std = X.mean(axis=0), X.std(axis=0) + 1e-6
        Xn = (X - ort) / std
        # v5.1 ağırlıklarını normalize uzaya tam eşdeğer taşı (başlangıçta %100 v5.1!)
        W1_0 = W1_v5 * std[:, None]
        b1_0 = b1_v5 + ort @ W1_v5
        W2_0 = W2_v5.copy()
        b2_0 = float(b2_v5)
        ag = GelismisAg(W1_0, b1_0, W2_0, b2_0)
        ag.egit(Xn, Y, w_bce, pp, pn, yg, tur=950, ogrenme=0.009, l2=0.0,
                rank_w=rank_w, margin=1.8, yok_w=0.55,
                capa=(W1_0, b1_0, W2_0, b2_0), capa_l=capa_l)
        return ag, ort, std

    en_v52 = None
    for capa_l in (0.03, 0.10):
        for rank_w in (2.0, 3.2):
            p, esik = oof_degerlendir(eg_orn, lambda lst, cl=capa_l, rw=rank_w: v52_egit_fn(lst, cl, rw),
                                      max_yalrm=0.12, max_yanlis=0.13)
            print(f"   [v5.2 OOF] capa={capa_l:<4} rank={rank_w:<3} -> esik={esik:+.2f} puan={p:.1f}", flush=True)
            if en_v52 is None or p > en_v52[0]:
                en_v52 = (p, capa_l, rank_w, esik)

    _, cl_best, rw_best, esik_v52 = en_v52
    ag_v52, ort52, std52 = v52_egit_fn(eg_duz, cl_best, rw_best)
    q_v52 = mh.nicemle(ag_v52, ort52, std52, esik_v52)
    b52 = bin_kaydet(q_v52, ARSIV / "v5_2_gelismis.bin")
    print(f"   >>> YAZILDI: v5_2_gelismis.bin  SHA256={b52['sha256']}  CRC32=0x{b52['crc32']:08X}", flush=True)

    # =========================================================================
    # MODEL B: YENİ v6 (sıfırdan, ikili sıralama + zor negatif + kapalı göz bastırma)
    # =========================================================================
    print("\n3) YENİ v6 eğitiliyor (sıfırdan, sıralama kaybı + zor-negatif madenciliği)...", flush=True)

    def v6_egit_fn(eg_liste, l2, rank_w, tohum):
        X, Y, w_bce, pp, pn, yg = paketle_egitim(eg_liste)
        ort, std = X.mean(axis=0), X.std(axis=0) + 1e-6
        Xn = (X - ort) / std
        ag = GelismisAg.sifirdan(X.shape[1], tohum=tohum)
        ag.egit(Xn, Y, w_bce, pp, pn, yg, tur=1400, ogrenme=0.015, l2=l2,
                rank_w=rank_w, margin=2.0, yok_w=0.95)
        return ag, ort, std

    en_v6 = None
    for l2 in (4e-3, 1e-2):
        for rank_w in (2.2, 3.5):
            for tohum in (0, 1):
                p, esik = oof_degerlendir(eg_orn, lambda lst, l=l2, rw=rank_w, th=tohum: v6_egit_fn(lst, l, rw, th),
                                          max_yalrm=0.09, max_yanlis=0.10)
                print(f"   [v6 OOF] l2={l2:<5} rank={rank_w:<3} tohum={tohum} -> esik={esik:+.2f} puan={p:.1f}", flush=True)
                if en_v6 is None or p > en_v6[0]:
                    en_v6 = (p, l2, rank_w, tohum, esik)

    _, l2_b, rw6_b, th_b, esik_v6 = en_v6
    ag_v6, ort6, std6 = v6_egit_fn(eg_duz, l2_b, rw6_b, th_b)
    q_v6 = mh.nicemle(ag_v6, ort6, std6, esik_v6)
    b6 = bin_kaydet(q_v6, ARSIV / "v6_yeni.bin")
    print(f"   >>> YAZILDI: v6_yeni.bin  SHA256={b6['sha256']}  CRC32=0x{b6['crc32']:08X}", flush=True)

    # Kilitli test setinde şeffaf kıyaslama
    q_v51 = sdm.bin_to_dict(ARSIV / "v5_1_eski.bin")
    kilitli_kiyas(te, [("v5.1 (eski)", q_v51), ("v5.2 (gelişmiş)", q_v52), ("v6 (yeni)", q_v6)])


if __name__ == "__main__":
    main()
