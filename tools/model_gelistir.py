# tools/model_gelistir.py
# Amaç: Karanlık + yan ışık (sağ/sol gölge) + gürültü dayanıklı YENİ FPGA sinir ağı
#       modelini (v6_isik_dayanikli) HİLESİZ, sıfır veri sızıntısıyla eğitip,
#       KİLİTLİ görünmemiş-kişiler test setinde mevcut v5_mevcut modeliyle şeffaf
#       biçimde kıyaslamak.
#
# Sıfır hile kuralları:
#   1) Eğitim SADECE analiz\dis_fotolar\fpga_hazir\egitim.npz (+ varsa analiz\kayitlar) ile yapılır.
#   2) kilitli_test.npz ve analiz\isik_testi\ EĞİTİMDE VE EŞİK SEÇİMİNDE ASLA KULLANILMAZ.
#   3) Hiperparametre (L2, tohum) ve 'yok' eşiği, eğitim grupları içinde K-katlı
#      (görünmemiş grup) çapraz doğrulamayla seçilir.
#   4) Çıktı model analiz\model\arsiv\v6_isik_dayanikli.bin olarak kaydedilir;
#      eski v5_mevcut.bin ASLA silinmez veya ezilmez.
#
# Kullanım:
#   python tools\model_gelistir.py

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


# ---------------------------------------------------------------------------
# Işık ve karanlık dönüşümleri (eğitim çoğaltma + test senaryoları FARKLI parametrelerle)
# ---------------------------------------------------------------------------
def _parlak(k, fark):
    return np.clip(k.astype(np.int32) + fark, 0, 255).astype(np.uint8)


def _kontrast(k, kat, merkez=128.0):
    return np.clip((k.astype(np.float32) - 128.0) * kat + merkez, 0, 255).astype(np.uint8)


def _yan_isik(k, yon: int, guc: float):
    """yon=+1: sol parlak / sağ gölge, yon=-1: sağ parlak / sol gölge."""
    x = np.linspace(-1.0, 1.0, k.shape[1], dtype=np.float32)[None, :] * (-yon)
    egim = x * guc
    return np.clip(k.astype(np.float32) + egim, 0, 255).astype(np.uint8)


def _karanlik_gurultu(k, karart, sigma, rng):
    g = k.astype(np.float32) + karart + rng.normal(0.0, sigma, k.shape).astype(np.float32)
    return np.clip(g, 0, 255).astype(np.uint8)


def egitim_cogaltmalari(rng):
    """Karanlık + yan ışık + kontrast + gürültü çoğaltmaları (test parametrelerinden ayrı)."""
    return [
        lambda k: k,
        lambda k: _parlak(k, -35),
        lambda k: _parlak(k, -75),
        lambda k: _parlak(k, +25),
        lambda k: _kontrast(k, 0.65, 115.0),
        lambda k: _yan_isik(k, +1, 45.0),   # soldan ışık
        lambda k: _yan_isik(k, -1, 45.0),   # sağdan ışık
        lambda k: _karanlik_gurultu(k, -50, 8.0, rng),
    ]


def ornek_cikar(kareler, durumlar, xs, ys, gruplar, bozmalar):
    """Her kare için aday listelerini çıkarır (tek karelik bağımsız durumla)."""
    sonuc = []
    for bi, f in enumerate(bozmalar):
        for i in range(len(kareler)):
            d = sim.yeni_durum()
            k = f(kareler[i])
            sim.kare_isle(k, d)
            adaylar = yeni.adaylari_sec(d["S"])
            et = (int(durumlar[i]), int(xs[i]), int(ys[i]))
            sonuc.append((i, adaylar, et, str(gruplar[i])))
        print(f"   çoğaltma {bi + 1}/{len(bozmalar)} tamam ({len(sonuc)} kare)", flush=True)
    return sonuc


def esik_sec_oof(ag_fn, ornekler_grup):
    """Out-of-fold (görünmemiş grup) doğrulama ile en iyi (l2, tohum, esik) seçer."""
    gruplar = sorted(set(o[3] for o in ornekler_grup))
    katlar = [set(gruplar[k::3]) for k in range(3)]

    en_iyi = None
    for l2 in (1e-3, 5e-3, 2e-2):
        for tohum in (0, 1):
            oof_tahmin = []
            for test_g in katlar:
                eg = [(i, a, et) for i, a, et, g in ornekler_grup if g not in test_g]
                te = [(i, a, et) for i, a, et, g in ornekler_grup if g in test_g]
                X, Y, _ = yeni.ozellik_matrisi(eg)
                ort, std = X.mean(axis=0), X.std(axis=0) + 1e-6
                ag = yeni.KucukAg(X.shape[1], tohum=tohum)
                ag.egit((X - ort) / std, Y, tur=1000, ogrenme=0.02, l2=l2)
                for _, adaylar, et in te:
                    if not adaylar:
                        oof_tahmin.append((None, -1, -1, et))
                    else:
                        Xt = (np.array([a[3] for a in adaylar], dtype=np.float64) - ort) / std
                        z, _ = ag.ileri(Xt)
                        bi = int(np.argmax(z))
                        oof_tahmin.append((float(z[bi]), adaylar[bi][1], adaylar[bi][2], et))

            # Eşiği SADECE görünmemiş (out-of-fold) tahminlerde tara
            for esik in np.linspace(-3.0, 3.0, 25):
                puan = 0.0
                for zmax, x, y, (durum, ex, ey) in oof_tahmin:
                    bul = (zmax is not None) and (zmax >= esik)
                    if not bul:
                        continue
                    if durum == 1:
                        h = np.hypot(x - ex, y - ey)
                        if h <= 8:
                            puan += 1.2
                        elif h <= 15:
                            puan += 0.6
                        else:
                            puan -= 1.5
                    else:
                        puan -= 1.2
                if en_iyi is None or puan > en_iyi[0]:
                    en_iyi = (puan, l2, tohum, float(esik))
        print(f"   OOF tarama bitti: L2={l2} -> şu ana kadar en iyi puan={en_iyi[0]:.1f}", flush=True)
    return en_iyi


def bin_kaydet(q, yol: Path):
    yol.parent.mkdir(parents=True, exist_ok=True)
    k = mh.kelimeler(q)
    govde = struct.pack("<4sHH", b"GBNN", 2, len(k)) + struct.pack(f"<{len(k)}i", *k)
    veri = govde + struct.pack("<I", zlib.crc32(govde) & 0xFFFFFFFF)
    yol.write_bytes(veri)
    ok, msj, bilgi = sdm.agirlik_dogrula(yol)
    assert ok, f"Kaydedilen AGIRLIK.BIN bozuk: {msj}"
    return bilgi


def test_senaryosu_olc(senaryo_adi, bozma, kareler, durumlar, xs, ys, modeller):
    etiketler = {i: (int(durumlar[i]), int(xs[i]), int(ys[i])) for i in range(len(kareler))}
    eski = {}
    aday_h = {}
    ys_ort, ys_std = [], []
    for i in range(len(kareler)):
        d = sim.yeni_durum()
        k = bozma(kareler[i])
        v, x, y, _ = sim.kare_isle(k, d)
        eski[i] = (v, x, y)
        aday_h[i] = yeni.adaylari_sec(d["S"])
        rk = k[ROI[1]:ROI[3], ROI[0]:ROI[2]]
        ys_ort.append(float(rk.mean()))
        ys_std.append(float(rk.std()))

    var_k = [i for i, e in etiketler.items() if e[0] == 1]
    listede = sum(
        any(np.hypot(a[1] - etiketler[i][1], a[2] - etiketler[i][2]) <= 10 for a in aday_h[i])
        for i in var_k
    )
    aday_or = 100.0 * listede / max(len(var_k), 1)
    my, sy = float(np.mean(ys_ort)), float(np.mean(ys_std))

    print(f"[{senaryo_adi}]  (ROI Y={my:5.1f}, std={sy:4.1f}, aday-ilk4=%{aday_or:5.1f})")
    def yaz(ad, karar):
        say, hat, _ = olc.puanla(etiketler, karar)
        var = say["isabet"] + say["yakin"] + say["yanlis_yer"] + say["kacirma"]
        yok = say["yanlis_alarm"] + say["dogru_red"]
        p = lambda n, t: f"%{100 * n / t:5.1f}" if t else "   -  "
        med = f"{np.median(hat):4.1f}px" if hat else "  -   "
        print(f"   {ad:22s} | isabet {p(say['isabet'], var)} | yakin {p(say['yakin'], var)} | "
              f"yanlis {p(say['yanlis_yer'], var)} | kacir {p(say['kacirma'], var)} | "
              f"y.alrm {p(say['yanlis_alarm'], yok)} | med {med}")

    yaz("ESKİ (kural)", eski)
    for ad, q in modeller:
        karar = {i: mh.karar_tamsayi(q, aday_h[i]) for i in range(len(kareler))}
        yaz(ad, karar)
    print()


def main():
    eg_yol = HAZIR / "egitim.npz"
    te_yol = HAZIR / "kilitli_test.npz"
    if not eg_yol.exists() or not te_yol.exists():
        raise SystemExit("HATA: Önce python tools\\foto_fpga_hazirla.py çalıştır.")

    rng = np.random.default_rng(123)
    eg = np.load(str(eg_yol))
    te = np.load(str(te_yol))

    print("1) Eğitim örnekleri çıkarılıyor (karanlık + sağ/sol yan ışık + gürültü çoğaltmalı)...", flush=True)
    # Dengeli alt-örnekleme (her 2. eğitim karesi = 768 kare x 8 ışık = 6144 örnek -> hızlı ve dengeli)
    eg_ind = np.arange(0, len(eg["kareler"]), 2)
    eg_orn = ornek_cikar(eg["kareler"][eg_ind], eg["durum"][eg_ind], eg["x"][eg_ind],
                         eg["y"][eg_ind], eg["grup"][eg_ind], egitim_cogaltmalari(rng))
    print(f"   Toplam eğitim örneği: {len(eg_orn)} (kilitli_test HİÇ dokunulmadı)", flush=True)

    print("2) K-katlı görünmemiş-grup doğrulama ile L2, tohum ve eşik seçiliyor...", flush=True)
    oof_puan, en_l2, en_tohum, en_esik = esik_sec_oof(None, eg_orn)
    print(f"   Seçilen: L2={en_l2}, tohum={en_tohum}, esik={en_esik:+.2f} (OOF puan={oof_puan:.1f})", flush=True)

    print("3) Son v6 modeli tüm eğitim setiyle eğitilip tamsayıya nicemleniyor...", flush=True)
    eg_duz = [(i, a, et) for i, a, et, _ in eg_orn]
    X, Y, _ = yeni.ozellik_matrisi(eg_duz)
    ort, std = X.mean(axis=0), X.std(axis=0) + 1e-6
    ag = yeni.KucukAg(X.shape[1], tohum=en_tohum)
    ag.egit((X - ort) / std, Y, tur=2000, ogrenme=0.015, l2=en_l2)

    q = mh.nicemle(ag, ort, std, en_esik)
    ayni = sum(yeni.karar_ver(ag, ort, std, a, en_esik) == mh.karar_tamsayi(q, a) for _, a, _ in eg_duz)
    print(f"   Ondalıklı vs Tamsayı uyum: {ayni}/{len(eg_duz)} (%{100 * ayni / len(eg_duz):.2f})")

    v6_yol = ARSIV / "v6_isik_dayanikli.bin"
    b6 = bin_kaydet(q, v6_yol)
    print(f"   Kaydedildi: {v6_yol.relative_to(PROJE)}  SHA256={b6['sha256']}  CRC32=0x{b6['crc32']:08X}\n")

    # 4) KİLİTLİ GÖRÜNMEMİŞ KİŞİLER TESTİ: v5_mevcut vs v6_isik_dayanikli
    v5_yol = ARSIV / "v5_mevcut.bin"
    modeller = []
    if v5_yol.exists():
        modeller.append(("v5_mevcut (eski SD)", sdm.bin_to_dict(v5_yol)))
    modeller.append(("v6_isik_dayanikli", q))

    print("=== KİLİTLİ TEST SETİ (GÖRÜNMEMİŞ KİŞİLER) — DÜRÜST KIYASLAMA ===")
    rng_t = np.random.default_rng(999)
    senaryolar = [
        ("Normal ışık",            lambda k: k),
        ("Orta karanlık (-35)",    lambda k: _parlak(k, -35)),
        ("Ağır karanlık (-70)",    lambda k: _parlak(k, -70)),
        ("Soldan yan ışık (gölge)", lambda k: _yan_isik(k, +1, 55.0)),
        ("Sağdan yan ışık (gölge)", lambda k: _yan_isik(k, -1, 55.0)),
        ("Karanlık + ağır gürültü", lambda k: _karanlik_gurultu(k, -50, 11.0, rng_t)),
    ]
    for s_ad, f in senaryolar:
        test_senaryosu_olc(s_ad, f, te["kareler"], te["durum"], te["x"], te["y"], modeller)


if __name__ == "__main__":
    main()
