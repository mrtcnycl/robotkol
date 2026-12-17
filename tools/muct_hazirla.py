"""
tools/muct_hazirla.py
MUCT yüz veri tabanından (StephenMilborrow/muct, 276 farklı gerçek kişi, 76 elle işaretli nokta)
Tang Nano 9K + OV7670 kamera (320x240, Y8) ölçeğinde YENİ eğitim ve kilitli test kareleri üretir.

Özellikler:
  - Kişi kimliğine (subject ID) göre KESİN ayrım: eğitim kişileri ile kilitli test kişileri %0 örtüşür.
  - Yakın çekim OV7670 göz ölçeği (iç köşe - dış köşe arası 55..95 px) + orta ölçek (38..55 px).
  - Gerçek göz karelerinin yanında MUCT'un gerçek dış göz köşesi / kaş / yanak negatif kırpmaları.
  - Fiziksel OV7670 bozulması: 160x120 alt-örnekleme, hafif bulanıklık, 3-px yatay medyan, sensör gürültüsü.
"""
import csv
from pathlib import Path
import cv2
import numpy as np

PROJE = Path(__file__).resolve().parent.parent
MUCT_DIR = PROJE / "analiz" / "dis_fotolar" / "ham" / "muct"
JPG_DIR = MUCT_DIR / "jpg"
CSV_YOL = MUCT_DIR / "muct-landmarks" / "muct76-opencv.csv"
CIKTI = PROJE / "analiz" / "dis_fotolar" / "fpga_hazir"
CIKTI.mkdir(parents=True, exist_ok=True)


def ov7670_benzet(kare_320: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """OV7670 8-bit Y + DVP 3-piksel yatay medyan + sensör gürültüsü benzetimi."""
    k160 = cv2.resize(kare_320, (160, 120), interpolation=cv2.INTER_AREA)
    k = cv2.resize(k160, (320, 240), interpolation=cv2.INTER_LINEAR)
    if rng.random() < 0.65:
        k = cv2.GaussianBlur(k, (3, 3), float(rng.uniform(0.4, 0.9)))
    # 3-piksel yatay medyan (dvp_capture.v ile aynı)
    sol = np.pad(k[:, :-1], ((0, 0), (1, 0)), mode="edge")
    sag = np.pad(k[:, 1:], ((0, 0), (0, 1)), mode="edge")
    k = np.median(np.stack([sol, k, sag], axis=0), axis=0).astype(np.uint8)
    # Hafif sensör gürültüsü
    noise = rng.normal(0.0, float(rng.uniform(1.0, 2.5)), k.shape)
    return np.clip(k.astype(np.float32) + noise, 0, 255).astype(np.uint8)


def goz_kirp(img: np.ndarray, px: float, py: float, goz_gen: float,
             hedef_gen: float, dx_ofset: float, dy_ofset: float,
             ayna: bool = False):
    """Belirli bir göz merkezini OV7670 320x240 kadrajına hedef göz genişliğinde kırpar."""
    H, W = img.shape[:2]
    olcek = hedef_gen / max(goz_gen, 8.0)
    # 320x240 pencereyi kaynak görüntüde (px, py) etrafına yerleştir
    # Hedef konum: (160 + dx_ofset, 138 + dy_ofset)
    tx, ty = 160.0 + dx_ofset, 138.0 + dy_ofset
    M = np.array([
        [olcek, 0.0, tx - px * olcek],
        [0.0, olcek, ty - py * olcek],
    ], dtype=np.float32)
    out = cv2.warpAffine(img, M, (320, 240), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    if ayna:
        out = out[:, ::-1].copy()
        tx = 319.0 - tx
    return out, float(tx), float(ty)


def main():
    rng = np.random.default_rng(2026061)
    rows = list(csv.DictReader(open(CSV_YOL, encoding="utf-8")))
    by_name = {r["name"]: r for r in rows}

    # Mevcut JPG'leri topla ve kişi ID'sine (i000..i624) göre grupla
    kisiler = {}
    for jpg in sorted(JPG_DIR.glob("*.jpg")):
        ad = jpg.stem
        if ad not in by_name:
            continue
        kisi_id = ad[:4]  # örn. 'i000'
        kisiler.setdefault(kisi_id, []).append((jpg, by_name[ad]))

    kisi_list = sorted(kisiler.keys())
    rng.shuffle(kisi_list)
    # %80 eğitim kişileri, %20 tamamen kilitli test kişileri
    bol = int(len(kisi_list) * 0.80)
    egitim_kisileri = set(kisi_list[:bol])
    test_kisileri = set(kisi_list[bol:])
    print(f"MUCT toplam kisi: {len(kisi_list)} -> egitim={len(egitim_kisileri)}, kilitli_test={len(test_kisileri)}")

    def paket_olustur(kisi_seti, maks_kisi_resim=3, yakin_oran=0.75):
        kareler, durum, gx, gy, gruplar = [], [], [], [], []
        for kid in sorted(kisi_seti):
            ornekler = kisiler[kid]
            rng.shuffle(ornekler)
            for jpg, r in ornekler[:maks_kisi_resim]:
                img = cv2.imread(str(jpg), cv2.IMREAD_GRAYSCALE)
                if img is None:
                    continue
                # İki gözü de işle: (27,29,31) ve (32,34,36)
                for dis_i, ic_i, beb_i in [(27, 29, 31), (32, 34, 36)]:
                    x_dis, y_dis = float(r[f"x{dis_i:02d}"]), float(r[f"y{dis_i:02d}"])
                    x_ic,  y_ic  = float(r[f"x{ic_i:02d}"]),  float(r[f"y{ic_i:02d}"])
                    x_beb, y_beb = float(r[f"x{beb_i:02d}"]), float(r[f"y{beb_i:02d}"])
                    # 0,0 işaretli görünmeyen noktaları atla
                    if min(x_dis, y_dis, x_ic, y_ic, x_beb, y_beb) <= 1.0:
                        continue
                    goz_gen = float(np.hypot(x_dis - x_ic, y_dis - y_ic))
                    if goz_gen < 14.0 or goz_gen > 90.0:
                        continue

                    # Yakın çekim OV7670 ölçeği (58..92 px) veya orta ölçek (40..58 px)
                    hedef_gen = float(rng.uniform(58.0, 92.0) if rng.random() < yakin_oran else rng.uniform(40.0, 58.0))
                    dx_of = float(rng.uniform(-24.0, 24.0))
                    dy_of = float(rng.uniform(-14.0, 14.0))
                    ayna = bool(rng.random() < 0.5)

                    k, tx, ty = goz_kirp(img, x_beb, y_beb, goz_gen, hedef_gen, dx_of, dy_of, ayna=ayna)
                    # Kontrast çeşitliliği (kameradaki koyu/parlak pozlama farkları)
                    k = ov7670_benzet(k, rng)
                    kareler.append(k)
                    durum.append(1)
                    gx.append(tx)
                    gy.append(ty)
                    gruplar.append(f"muct_{kid}")

                    # %25 ihtimalle KAŞ / YANAK / GÖZ-DIŞI negatif kırpma (göz bebeği ROI dışında!)
                    if rng.random() < 0.25:
                        # Yukarı (kaş/alın) veya aşağı (yanak/burun) kaydır -> ROI içinde göz bebeği yok!
                        kay_y = float(rng.choice([-1.0, 1.0]) * rng.uniform(1.6, 2.3) * goz_gen)
                        kay_x = float(rng.uniform(-0.8, 0.8) * goz_gen)
                        kn, _, _ = goz_kirp(img, x_beb + kay_x, y_beb + kay_y, goz_gen, hedef_gen, 0.0, 0.0, ayna=ayna)
                        kn = ov7670_benzet(kn, rng)
                        kareler.append(kn)
                        durum.append(0)
                        gx.append(0.0)
                        gy.append(0.0)
                        gruplar.append(f"muct_{kid}")

        return (
            np.array(kareler, dtype=np.uint8),
            np.array(durum, dtype=np.int32),
            np.array(gx, dtype=np.float32),
            np.array(gy, dtype=np.float32),
            np.array(gruplar),
        )

    ek, ed, ex, ey, eg = paket_olustur(egitim_kisileri, maks_kisi_resim=3)
    tk, td, tx, ty, tg = paket_olustur(test_kisileri, maks_kisi_resim=2)

    np.savez_compressed(CIKTI / "muct_egitim.npz", kareler=ek, durum=ed, x=ex, y=ey, grup=eg)
    np.savez_compressed(CIKTI / "muct_kilitli_test.npz", kareler=tk, durum=td, x=tx, y=ty, grup=tg)
    print(f"Kaydedildi: muct_egitim.npz ({len(ek)} kare, acik={(ed==1).sum()}, kapali={(ed==0).sum()})")
    print(f"Kaydedildi: muct_kilitli_test.npz ({len(tk)} kare, acik={(td==1).sum()}, kapali={(td==0).sum()})")


if __name__ == "__main__":
    main()
