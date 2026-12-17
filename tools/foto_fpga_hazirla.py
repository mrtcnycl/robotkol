# tools/foto_fpga_hazirla.py
# Amaç: Halka açık BioID (gerçek yüzler + elle işaretli göz bebeği merkezi + gerçek kaş)
#       ve MRL Eyes (37 farklı kişiden gerçek kapalı ve loş gözler) fotoğraflarını
#       OV7670 + Tang Nano 9K FPGA kamera görüntüsüne (320x240, 160x120 karakteri,
#       3-piksel yatay medyan, hafif bulanıklık ve sensör gürültüsü) benzetip
#       EĞİTİM ve KİLİTLİ TEST olarak iki tamamen ayrı sete böler.
#
# Kullanım:
#   python tools\foto_fpga_hazirla.py

import csv
from pathlib import Path

import cv2
import numpy as np

PROJE = Path(__file__).resolve().parent.parent
HAM = PROJE / "analiz" / "dis_fotolar" / "ham"
CIKTI = PROJE / "analiz" / "dis_fotolar" / "fpga_hazir"
ROI = (90, 104, 230, 184)


def yatay_medyan3(g: np.ndarray) -> np.ndarray:
    """dvp_capture.v içindeki 3 piksellik yatay medyan filtrenin birebir karşılığı."""
    sol = np.pad(g[:, :-1], ((0, 0), (1, 0)), mode="edge")
    sag = np.pad(g[:, 1:], ((0, 0), (0, 1)), mode="edge")
    return np.median(np.stack([sol, g, sag], axis=0), axis=0).astype(np.uint8)


def ov7670_benzet(kare_320: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Bir 320x240 gri görüntüyü OV7670 + DVP yakalama karakterine benzetir."""
    # Hafif lens yumuşaklığı
    k = cv2.GaussianBlur(kare_320, (0, 0), 0.65)
    # 160x120 alt-örnekleme (kamera_kayit.py / frame_buffer_bram karakteri)
    k160 = cv2.resize(k, (160, 120), interpolation=cv2.INTER_AREA).astype(np.float32)
    # Hafif sensör gürültüsü
    sigma = float(rng.uniform(2.0, 4.5))
    k160 = np.clip(k160 + rng.normal(0.0, sigma, k160.shape), 0, 255).astype(np.uint8)
    # Yatay 3-piksel medyan filtre
    k160 = yatay_medyan3(k160)
    # Tekrar 320x240 (donanım simülatörüyle aynı)
    return np.repeat(np.repeat(k160, 2, axis=0), 2, axis=1)


def bioid_oku():
    """BioID .pgm ve .eye çiftlerini sıralı döndürür."""
    img_dir = HAM / "bioid_img"
    eye_dir = HAM / "bioid_eye"
    kayitlar = []
    for pgm in sorted(img_dir.glob("BioID_*.pgm")):
        eye = eye_dir / f"{pgm.stem}.eye"
        if not eye.exists():
            eye = img_dir / f"{pgm.stem}.eye"
        if not eye.exists():
            continue
        satirlar = [s.strip() for s in eye.read_text(encoding="ascii", errors="ignore").splitlines()
                    if s.strip() and not s.startswith("#")]
        if not satirlar:
            continue
        parca = satirlar[0].split()
        if len(parca) < 4:
            continue
        lx, ly, rx, ry = map(float, parca[:4])
        kayitlar.append((pgm, lx, ly, rx, ry))
    return kayitlar


def bioid_tek_goz_kirp(g: np.ndarray, ex: float, ey: float, d_goz: float,
                       rng: np.random.Generator, mod: str = "acik", diger_x: float = None):
    """BioID yüzünden tek gözü (ve üzerindeki kaşı + göz-burun kökü gölgesini) FPGA 320x240 ROI ölçeğine yerleştirir.
    mod='acik': göz bebeği ROI içinde (durum=1).
    mod='kas_negatif': sadece kaş/alın bölgesi ROI içinde, göz kutunun altında (durum=0).
    mod='burun_negatif': gözle burun arasındaki karanlık gölge/pınar ROI ortasında, göz bebeği dışarıda (durum=0).
    """
    hedef_d = float(rng.uniform(115.0, 155.0))
    s = hedef_d / max(d_goz, 25.0)
    if mod == "acik":
        tx = float(rng.uniform(130.0, 190.0))
        ty = float(rng.uniform(140.0, 166.0))
        M = np.float32([[s, 0, tx - s * ex], [0, s, ty - s * ey]])
        k = cv2.warpAffine(g, M, (320, 240), flags=cv2.INTER_LINEAR,
                           borderMode=cv2.BORDER_REPLICATE)
        return ov7670_benzet(k, rng), (1, int(round(tx)), int(round(ty)))
    elif mod == "burun_negatif" and diger_x is not None:
        # İki göz arası (burun kökü / göz pınarı gölgesi) tam ROI ortasında, her iki göz kutunun kenar/dışında
        bx = 0.5 * (ex + diger_x)
        by = ey + 0.08 * d_goz
        # Biraz daha yakın ölçekle ki iki göz ROI dışında (x < 85 ve x > 235) kalsın, ortada burun gölgesi olsun
        s_b = float(rng.uniform(175.0, 210.0)) / max(d_goz, 25.0)
        tx = float(rng.uniform(148.0, 172.0))
        ty = float(rng.uniform(136.0, 156.0))
        M = np.float32([[s_b, 0, tx - s_b * bx], [0, s_b, ty - s_b * by]])
        k = cv2.warpAffine(g, M, (320, 240), flags=cv2.INTER_LINEAR,
                           borderMode=cv2.BORDER_REPLICATE)
        return ov7670_benzet(k, rng), (0, -1, -1)
    else:
        tx = float(rng.uniform(135.0, 185.0))
        ty = float(rng.uniform(210.0, 228.0))
        M = np.float32([[s, 0, tx - s * ex], [0, s, ty - s * ey]])
        k = cv2.warpAffine(g, M, (320, 240), flags=cv2.INTER_LINEAR,
                           borderMode=cv2.BORDER_REPLICATE)
        return ov7670_benzet(k, rng), (0, -1, -1)


def mrl_kapali_yerlestir(goz_img: np.ndarray, rng: np.random.Generator):
    """MRL Eyes kapalı göz (~80x80) kırpmasını yumuşak geçişli ten rengi 320x240 kareye gömer."""
    h, w = goz_img.shape
    olcek = float(rng.uniform(1.05, 1.45))
    nh, nw = int(round(h * olcek)), int(round(w * olcek))
    goz = cv2.resize(goz_img, (nw, nh), interpolation=cv2.INTER_LINEAR)

    # Kenar tonuyla uyumlu doğal arka plan (hafif pürüzlü ten)
    kenar = np.concatenate([goz[0, :], goz[-1, :], goz[:, 0], goz[:, -1]])
    zemin_ton = float(np.median(kenar))
    zemin = np.full((240, 320), zemin_ton, dtype=np.float32)
    zemin += rng.normal(0.0, 3.0, zemin.shape).astype(np.float32)

    cx = int(rng.integers(136, 185))
    cy = int(rng.integers(136, 162))
    x0, y0 = cx - nw // 2, cy - nh // 2
    x1, y1 = x0 + nw, y0 + nh
    sx0, sy0 = max(0, -x0), max(0, -y0)
    dx0, dy0 = max(0, x0), max(0, y0)
    dx1, dy1 = min(320, x1), min(240, y1)
    sw, sh = dx1 - dx0, dy1 - dy0

    # Yumuşak elips/kosinüs geçiş maskesi (sert yapıştırma kenarı oluşmasın!)
    yy = np.linspace(-1.0, 1.0, nh)[:, None]
    xx = np.linspace(-1.0, 1.0, nw)[None, :]
    r = np.maximum(np.abs(xx), np.abs(yy))
    maske = np.clip((1.0 - r) / 0.28, 0.0, 1.0).astype(np.float32)
    maske = maske * maske * (3.0 - 2.0 * maske)

    parca = goz[sy0:sy0 + sh, sx0:sx0 + sw].astype(np.float32)
    m = maske[sy0:sy0 + sh, sx0:sx0 + sw]
    zemin[dy0:dy1, dx0:dx1] = parca * m + zemin[dy0:dy1, dx0:dx1] * (1.0 - m)
    k = np.clip(zemin, 0, 255).astype(np.uint8)
    return ov7670_benzet(k, rng), (0, -1, -1)


def set_kaydet(ad: str, kareler: list, etiketler: list, gruplar: list):
    CIKTI.mkdir(parents=True, exist_ok=True)
    dizi = np.stack(kareler)
    np.savez_compressed(
        str(CIKTI / f"{ad}.npz"),
        kareler=dizi,
        durum=np.array([e[0] for e in etiketler], dtype=np.int8),
        x=np.array([e[1] for e in etiketler], dtype=np.int16),
        y=np.array([e[2] for e in etiketler], dtype=np.int16),
        grup=np.array(gruplar),
    )
    var = sum(1 for e in etiketler if e[0] == 1)
    yok = len(etiketler) - var
    print(f"   Yazıldı: {ad}.npz -> {len(kareler)} kare ({var} açık göz, {yok} kapalı/kaş-yok, {len(set(gruplar))} grup)")


def kontrol_paneli_yaz(kareler, etiketler, yol: Path):
    """8 açık + 8 kapalı/negatif örneği 4x4 kontrol resmi olarak kaydeder."""
    acik = [i for i, e in enumerate(etiketler) if e[0] == 1]
    kapali = [i for i, e in enumerate(etiketler) if e[0] == 0]
    sec_a = [acik[i] for i in np.linspace(0, len(acik) - 1, min(8, len(acik))).astype(int)] if acik else []
    sec_k = [kapali[i] for i in np.linspace(0, len(kapali) - 1, min(8, len(kapali))).astype(int)] if kapali else []
    sec = sec_a + sec_k
    kutular = []
    for idx in sec:
        r = cv2.cvtColor(kareler[idx], cv2.COLOR_GRAY2BGR)
        cv2.rectangle(r, (ROI[0], ROI[1]), (ROI[2], ROI[3]), (0, 220, 255), 1)
        d, x, y = etiketler[idx]
        if d == 1:
            cv2.circle(r, (x, y), 6, (0, 0, 255), 1)
            cv2.circle(r, (x, y), 1, (0, 255, 0), -1)
            cv2.putText(r, f"ACIK ({x},{y})", (4, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 255, 0), 1)
        else:
            cv2.putText(r, "YOK (kapali/kas)", (4, 15), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 120, 255), 1)
        kutular.append(r)
    while len(kutular) < 16:
        kutular.append(np.zeros((240, 320, 3), dtype=np.uint8))
    tablo = np.vstack([np.hstack(kutular[r * 4:(r + 1) * 4]) for r in range(4)])
    yol.parent.mkdir(parents=True, exist_ok=True)
    cv2.imencode(".png", tablo)[1].tofile(str(yol))
    print(f"   Kontrol görseli: {yol.relative_to(PROJE)}")


def main():
    rng = np.random.default_rng(42)
    bio = bioid_oku()
    if not bio:
        raise SystemExit("HATA: BioID bulunamadı. Önce python tools\\goz_verisi_indir.py çalıştır.")

    # BioID: 1521 görüntü; ilk %75 (0..1129) EĞİTİM (6 blok), arada 15 kare tampon, son %25 (1145..1520) KİLİTLİ TEST
    bio_egitim = bio[:1130]
    bio_test = bio[1145:]

    # MRL Eyes: 37 kişi (s0001..s0037); ilk 28 kişi EĞİTİM (kapalı gözler), son 9 kişi KİLİTLİ TEST
    mrl_kapali = {}
    for p in sorted((HAM / "mrl").rglob("*.png")):
        parca = p.stem.split("_")
        if len(parca) >= 7 and parca[4] == "0":  # 0 = kapalı göz
            mrl_kapali.setdefault(parca[0], []).append(p)
    mrl_kisiler = sorted(mrl_kapali.keys())
    mrl_egitim_kisiler = set(mrl_kisiler[:28])
    mrl_test_kisiler = set(mrl_kisiler[28:])

    print(f"BioID: {len(bio_egitim)} eğitim / {len(bio_test)} kilitli test yüzü")
    print(f"MRL Kapalı Göz: {len(mrl_egitim_kisiler)} eğitim / {len(mrl_test_kisiler)} kilitli test kişisi")

    eg_k, eg_e, eg_g = [], [], []
    te_k, te_e, te_g = [], [], []

    # 1) BioID Eğitim (her 2. yüzden sol veya sağ göz + her 6. yüzden saf kaş negatif)
    for idx, (pgm, lx, ly, rx, ry) in enumerate(bio_egitim):
        if idx % 2 != 0:
            continue
        g = cv2.imread(str(pgm), cv2.IMREAD_GRAYSCALE)
        if g is None:
            continue
        d_goz = float(np.hypot(lx - rx, ly - ry))
        if d_goz < 30.0:
            continue
        grup = f"bioid_eg_{idx // 190}"
        # Sol veya sağ göz
        ex, ey = (lx, ly) if (idx // 2) % 2 == 0 else (rx, ry)
        k, et = bioid_tek_goz_kirp(g, ex, ey, d_goz, rng, "acik")
        eg_k.append(k); eg_e.append(et); eg_g.append(grup)
        # Yatay aynalı diğer göz (ek çeşitlilik, aynı grup!)
        if idx % 4 == 0:
            ex2, ey2 = (rx, ry) if (idx // 2) % 2 == 0 else (lx, ly)
            k2, et2 = bioid_tek_goz_kirp(g, ex2, ey2, d_goz, rng, "acik")
            eg_k.append(k2); eg_e.append(et2); eg_g.append(grup)
        # Saf kaş/alın negatif örneği (göz yok -> kaşı seçmemeyi öğrensin)
        if idx % 6 == 0:
            kn, etn = bioid_tek_goz_kirp(g, ex, ey, d_goz, rng, "kas_negatif")
            eg_k.append(kn); eg_e.append(etn); eg_g.append(grup)
        # Göz-burun kökü gölgesi / göz pınarı negatif örneği (burun deliğine kaymayı engelle!)
        if idx % 8 == 0:
            ex_d = rx if (idx // 2) % 2 == 0 else lx
            kb, etb = bioid_tek_goz_kirp(g, ex, ey, d_goz, rng, "burun_negatif", diger_x=ex_d)
            eg_k.append(kb); eg_e.append(etb); eg_g.append(grup)

    # 2) MRL Kapalı Göz Eğitim (her kişiden en fazla 18 kapalı göz)
    for kisi in sorted(mrl_egitim_kisiler):
        grup = f"mrl_eg_{int(kisi[1:]) % 6}"
        for p in mrl_kapali[kisi][:18]:
            img = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
            if img is None:
                continue
            k, et = mrl_kapali_yerlestir(img, rng)
            eg_k.append(k); eg_e.append(et); eg_g.append(grup)

    # 3) BioID KİLİTLİ TEST (tamamen ayrı kişiler/oturumlar)
    for idx, (pgm, lx, ly, rx, ry) in enumerate(bio_test):
        if idx % 2 != 0:
            continue
        g = cv2.imread(str(pgm), cv2.IMREAD_GRAYSCALE)
        if g is None:
            continue
        d_goz = float(np.hypot(lx - rx, ly - ry))
        if d_goz < 30.0:
            continue
        ex, ey = (lx, ly) if (idx // 2) % 2 == 0 else (rx, ry)
        k, et = bioid_tek_goz_kirp(g, ex, ey, d_goz, rng, "acik")
        te_k.append(k); te_e.append(et); te_g.append("bioid_test")
        if idx % 6 == 0:
            kn, etn = bioid_tek_goz_kirp(g, ex, ey, d_goz, rng, "kas_negatif")
            te_k.append(kn); te_e.append(etn); te_g.append("bioid_test")
        if idx % 8 == 0:
            ex_d = rx if (idx // 2) % 2 == 0 else lx
            kb, etb = bioid_tek_goz_kirp(g, ex, ey, d_goz, rng, "burun_negatif", diger_x=ex_d)
            te_k.append(kb); te_e.append(etb); te_g.append("bioid_test")

    # 4) MRL Kapalı Göz KİLİTLİ TEST (son 9 kişi — eğitimde HİÇ yok)
    for kisi in sorted(mrl_test_kisiler):
        for p in mrl_kapali[kisi][:16]:
            img = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
            if img is None:
                continue
            k, et = mrl_kapali_yerlestir(img, rng)
            te_k.append(k); te_e.append(et); te_g.append(f"mrl_test_{kisi}")

    set_kaydet("egitim", eg_k, eg_e, eg_g)
    set_kaydet("kilitli_test", te_k, te_e, te_g)
    kontrol_paneli_yaz(te_k, te_e, PROJE / "analiz" / "dis_fotolar" / "fpga_ornek_kontrol.png")


if __name__ == "__main__":
    main()
