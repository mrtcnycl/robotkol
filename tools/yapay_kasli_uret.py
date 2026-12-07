# tools/yapay_kasli_uret.py
# Amaç: Yapay zekâyla üretilmiş 12 yakın çekim göz fotoğrafından, BİZİM KAMERAYA
# benzeyen ve KAŞIN da arama kutusuna girdiği test görüntüleri türetmek.
#
# Ne yapılır (her fotoğraf için):
#   1) Göz bebeği merkezi otomatik bulunur (yakın çekimde büyük koyu daire).
#      Kapalı göz fotoğraflarında göz bebeği "yok" kabul edilir.
#   2) Fotoğraf küçültülür (göz bizim kayıtlardaki boyuta iner) ve göz bebeği kutunun
#      alt-orta kısmına gelecek şekilde yerleştirilir; böylece kaş kutunun içine girer.
#   3) Bizim kameraya benzesin diye: hafif bulanıklık, gürültü ve fazla parlaklık eklenir.
#   Etiketler (göz bebeğinin yeri) aynı dönüşümle hesaplanır.
#
# Bunlar yeni insanlar DEĞİLDİR; aynı 12 yapay fotoğrafın farklı ölçek/konumdaki hâlleridir.
# SADECE test içindir, eğitime girmez (adı "yapay_" ile başlar).
#
# Kullanım (proje klasöründen):
#   py -3.9 tools\yapay_kasli_uret.py KLASOR    (KLASOR = fotoğrafların olduğu photos klasörü)

import csv
import sys
from pathlib import Path

import cv2
import numpy as np

PROJE = Path(__file__).resolve().parent.parent
AD = "yapay_ir_kasli_kamera" if "--kamera" in sys.argv else "yapay_ir_kasli"
KAPALI = ("closed",)                       # dosya adında geçerse göz kapalı kabul edilir
OLCEKLER = (0.45, 0.55, 0.65)
HEDEF = (160, 158)                         # göz bebeğinin yerleştirileceği nokta (kutu: 90-230 x 104-184)


def goz_bebegi_bul(g):
    """Yakın çekimde göz bebeği: görüntünün en koyu, yuvarlak bölgesi."""
    h, w = g.shape
    y0, y1, x0, x1 = int(h * 0.2), int(h * 0.85), int(w * 0.15), int(w * 0.85)
    alan = cv2.GaussianBlur(g[y0:y1, x0:x1], (5, 5), 0)
    esik = np.percentile(alan, 3)
    maske = (alan <= esik + 8).astype(np.uint8)
    maske = cv2.morphologyEx(maske, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    n, etiket, ist, merkez = cv2.connectedComponentsWithStats(maske)
    en_iyi, en_iyi_puan = None, 0
    for i in range(1, n):
        x, y, bw, bh, a = ist[i]
        if a < 30:
            continue
        yuvarlaklik = min(bw, bh) / max(bw, bh)
        puan = a * yuvarlaklik ** 2
        if puan > en_iyi_puan:
            en_iyi, en_iyi_puan = merkez[i], puan
    if en_iyi is None:
        return None
    return float(en_iyi[0] + x0), float(en_iyi[1] + y0)


KAMERA_MODU = "--kamera" in sys.argv   # daha güçlü bozma: gerçek kamera kayıtları gibi düşük çözünürlük


def kamera_gibi(kare, rng):
    if KAMERA_MODU:
        # Gerçek kamera kayıtları 160x120 olarak gelir ve 2 kat büyütülür; aynısını yap.
        k = cv2.GaussianBlur(kare, (0, 0), 1.0)
        k = cv2.resize(k, (160, 120), interpolation=cv2.INTER_AREA).astype(np.float64)
        k = (k - 128) * 0.75 + 128                           # kamera kontrastı daha düşük
        k = k * 1.2 + 30 + rng.normal(0, 8, k.shape)         # parlak ve gürültülü
        k = np.clip(k, 0, 255).astype(np.uint8)
        k = cv2.medianBlur(k, 3)                             # FPGA'daki medyan filtre gibi
        return np.repeat(np.repeat(k, 2, axis=0), 2, axis=1)
    k = cv2.GaussianBlur(kare, (0, 0), 0.8).astype(np.float64)
    k = k * 1.25 + 25 + rng.normal(0, 6, k.shape)          # bizim kayıtlar gibi parlak ve gürültülü
    return np.clip(k, 0, 255).astype(np.uint8)


def main():
    if len(sys.argv) < 2:
        print("Kullanım: py -3.9 tools\\yapay_kasli_uret.py PHOTOS_KLASORU")
        sys.exit(1)
    rng = np.random.default_rng(0)
    dosyalar = sorted(Path(sys.argv[1]).glob("*.jpg"))
    kareler = [np.full((240, 320), 190, np.uint8)]     # 0: boş kare
    etiketler = {0: (0, -1, -1)}
    kontrol = []
    for p in dosyalar:
        g = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_GRAYSCALE)
        kapali = any(k in p.stem for k in KAPALI)
        gb = None if kapali else goz_bebegi_bul(g)
        # kapalı gözde yerleştirme için görüntü merkezini kullan
        mx, my = gb if gb else (g.shape[1] / 2, g.shape[0] * 0.5)
        for s in OLCEKLER:
            M = np.float32([[s, 0, HEDEF[0] - s * mx], [0, s, HEDEF[1] - s * my]])
            # Küçültülen fotoğrafın dışında kalan yer, fotoğrafın ortalama tonuyla doldurulur
            # (yansıtma kullanılmaz; yoksa sahte ikinci gözler oluşur)
            k = cv2.warpAffine(g, M, (320, 240), flags=cv2.INTER_AREA,
                               borderMode=cv2.BORDER_CONSTANT, borderValue=int(np.median(g)))
            k = kamera_gibi(k, rng)
            no = len(kareler) + 2                          # 3 kopyanın sonuncusu etiketlenir
            for _ in range(3):
                kareler.append(k)
            if "half" in p.stem:
                pass                                       # yarı kapalı: göz bebeği belirsiz, puanlanmaz
            else:
                etiketler[no] = (0, -1, -1) if gb is None else (1, HEDEF[0], HEDEF[1])
            if s == OLCEKLER[1]:
                r = cv2.cvtColor(k, cv2.COLOR_GRAY2BGR)
                cv2.rectangle(r, (90, 104), (230, 184), (0, 220, 255), 1)
                if gb:
                    cv2.circle(r, HEDEF, 5, (0, 0, 255), 1)
                cv2.putText(r, p.stem[7:20], (4, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 0), 1)
                kontrol.append(r)
    k = np.stack(kareler)
    np.savez_compressed(str(PROJE / "analiz" / "kareler" / f"{AD}.npz"), kareler=k,
                        kaynak_kare_no=np.arange(len(k), dtype=np.int32),
                        video_adi=np.array("AI goz fotograflarindan turetilmis, kasli, kamera benzeri"))
    with open(PROJE / "analiz" / "etiketler" / f"{AD}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["kare_no", "durum", "x", "y", "nasil"])
        for n in sorted(etiketler):
            d, x, y = etiketler[n]
            w.writerow([n, d, x, y, "otomatik"])
    tablo = np.vstack([np.hstack(kontrol[i:i + 4]) for i in range(0, 12, 4)])
    cv2.imencode(".png", tablo)[1].tofile(str(PROJE / "analiz" / f"{AD}_kontrol.png"))
    var = sum(1 for v in etiketler.values() if v[0] == 1)
    print(f"{AD}: {len(k)} kare, {len(etiketler)} etiketli ({var} göz bebeği var, {len(etiketler) - var} yok)")
    print(f"Kontrol resmi: analiz\\{AD}_kontrol.png (kırmızı halka = otomatik bulunan göz bebeği yeri)")


if __name__ == "__main__":
    main()
