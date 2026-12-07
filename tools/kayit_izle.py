# tools/kayit_izle.py
# Amaç: kamera_kayit.py ile alınmış bir kaydı, eski yöntemin yeşil artısı çizili
# bir video olarak kaydetmek ve açmak. Kayıtları sonradan gözle kontrol etmek için.
#
# Kullanım (proje klasöründen):
#   py -3.9 tools\kayit_izle.py                 -> en son alınan kayıt
#   py -3.9 tools\kayit_izle.py DOSYA.npz       -> belirli bir kayıt

import os
import sys
from pathlib import Path

import cv2
import numpy as np

PROJE = Path(__file__).resolve().parent.parent
KAYIT_KLASORU = PROJE / "analiz" / "kayitlar"
ROI = (45, 52, 115, 92)  # 160x120 ölçeğinde FPGA arama kutusu


def main():
    if len(sys.argv) > 1:
        npz_yolu = Path(sys.argv[1]).resolve()
    else:
        kayitlar = sorted(KAYIT_KLASORU.glob("*.npz"), key=lambda p: p.stat().st_mtime)
        if not kayitlar:
            print("HATA: analiz\\kayitlar içinde kayıt yok.")
            sys.exit(1)
        npz_yolu = kayitlar[-1]

    veri = np.load(str(npz_yolu))
    kareler = veri["kareler"]
    eski = veri["eski_yontem"]
    zaman = veri["zaman_sn"]
    fps = len(kareler) / max(float(zaman[-1]), 1e-3)

    video_yolu = npz_yolu.with_name(npz_yolu.stem + "_izle.mp4")
    yazici = cv2.VideoWriter(str(video_yolu), cv2.VideoWriter_fourcc(*"mp4v"), fps, (640, 480))
    for i, kare in enumerate(kareler):
        r = cv2.resize(cv2.cvtColor(kare, cv2.COLOR_GRAY2BGR), (640, 480), interpolation=cv2.INTER_NEAREST)
        x0, y0, x1, y1 = [v * 4 for v in ROI]
        cv2.rectangle(r, (x0, y0), (x1, y1), (0, 220, 255), 1)
        bulundu, x, y = eski[i, 0], eski[i, 1], eski[i, 2]
        if bulundu:
            x, y = x * 2, y * 2  # 320x240 -> 640x480
            cv2.line(r, (x - 14, y), (x + 14, y), (0, 255, 0), 2)
            cv2.line(r, (x, y - 14), (x, y + 14), (0, 255, 0), 2)
        else:
            cv2.putText(r, "ARANIYOR", (8, 470), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 200, 255), 2)
        cv2.putText(r, f"kare {i}  {zaman[i]:5.1f} sn", (8, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
        yazici.write(r)
    yazici.release()

    print(f"Kayıt  : {npz_yolu.name}")
    print(f"Kare   : {len(kareler)}   eski yöntem buldu: {int(eski[:, 0].sum())}")
    print(f"Video  : {video_yolu.relative_to(PROJE)}")
    os.startfile(str(video_yolu))  # videoyu Windows'un video oynatıcısında açar


if __name__ == "__main__":
    main()
