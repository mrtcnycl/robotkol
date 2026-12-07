# tools/paylasim_videosu.py
# Amaç: karsilastirma_videosu.py'nin ürettiği videoyu, telefonda/WhatsApp'ta açılabilecek
# bir biçime (H.264 MP4) çevirmek. Her karşılaştırma karesi 2 saniye gösterilir ve
# üstüne kısa bir açıklama yazılır.
#
# Kullanım (proje klasöründen):
#   py -3.9 tools\paylasim_videosu.py yapay_ir_kasli "Yapay (AI) goz goruntuleri"
# Çıktı: paylasim\<ad>_karsilastirma.mp4

import csv
import sys
from pathlib import Path

import cv2
import numpy as np

PROJE = Path(__file__).resolve().parent.parent


def yazici_ac(yol, fps, boyut):
    for kod in ("avc1", "H264", "X264", "mp4v"):
        y = cv2.VideoWriter(str(yol), cv2.VideoWriter_fourcc(*kod), fps, boyut)
        if y.isOpened():
            return y, kod
    raise RuntimeError("Video yazıcısı açılamadı")


def main():
    ad = sys.argv[1]
    aciklama = sys.argv[2] if len(sys.argv) > 2 else ad
    kaynak = PROJE / "analiz" / "karsilastirma" / f"{ad}_eski_yeni.mp4"
    etiket_yolu = PROJE / "analiz" / "etiketler" / f"{ad}.csv"
    if etiket_yolu.exists():
        with open(etiket_yolu, encoding="utf-8") as f:
            secilen = sorted(int(r["kare_no"]) for r in csv.DictReader(f) if int(r["kare_no"]) > 0)
    else:
        n = int(cv2.VideoCapture(str(kaynak)).get(cv2.CAP_PROP_FRAME_COUNT))
        secilen = list(range(0, n, 3))

    PROJE.joinpath("paylasim").mkdir(exist_ok=True)
    cikti = PROJE / "paylasim" / f"{ad}_karsilastirma.mp4"
    fps, sure_sn = 10, 2
    yazici, kod = yazici_ac(cikti, fps, (1280, 560))
    c = cv2.VideoCapture(str(kaynak))
    for n in secilen:
        c.set(cv2.CAP_PROP_POS_FRAMES, n)
        ok, f = c.read()
        if not ok:
            continue
        ust = np.zeros((80, 1280, 3), np.uint8)
        cv2.putText(ust, aciklama, (12, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
        cv2.putText(ust, "Tang Nano 9K uzerinde: SOL = eski yontem (yesil +), SAG = yeni yontem (mor x), "
                         "kirmizi halka = gercek goz bebegi", (12, 62), cv2.FONT_HERSHEY_SIMPLEX, 0.5,
                    (200, 200, 200), 1)
        kare = np.vstack([ust, f])
        for _ in range(fps * sure_sn):
            yazici.write(kare)
    yazici.release()
    boyut = cikti.stat().st_size / 1e6
    print(f"Yazıldı: paylasim\\{cikti.name}  ({len(secilen)} sahne, {len(secilen) * sure_sn} sn, {boyut:.1f} MB, kodek {kod})")


if __name__ == "__main__":
    main()
