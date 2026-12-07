# tools/kareleri_hazirla.py
# Amaç: test_videos içindeki 4 videoyu, FPGA'nın gördüğü biçime (320x240, gri)
# çevirip analiz/kareler klasörüne kaydetmek. Eski yöntem (FPGA) ve yeni yöntem
# daha sonra BİREBİR AYNI kareleri okuyacak; böylece karşılaştırma adil olur.
#
# Kırpma ayarları, arkadaşının tools/sim_eye_tracker.py dosyasındakiyle aynıdır
# (tracked_outputs videoları bu ayarlarla üretilmiş).
# Videonun her 2. karesi alınır (~15 kare/sn), yine sim_eye_tracker.py gibi.
#
# Mevcut proje dosyalarının hiçbirini değiştirmez.
#
# Kullanım (proje klasöründen):
#   py -3.9 tools\kareleri_hazirla.py

import sys
from pathlib import Path

import cv2
import numpy as np

PROJE = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
VIDEO_KLASORU = PROJE / "test_videos"
CIKTI_KLASORU = PROJE / "analiz" / "kareler"

# (sıra, ad, kırpma genişliği, yüksekliği, sol x, üst y)  -> sonra 320x240'a küçültülür
AYARLAR = [
    (1, "vid1_right_eye", 440, 330, 0, 135),
    (2, "vid2_dual_eye", 520, 390, 245, 0),
    (3, "vid3_left_eye", 440, 330, 95, 225),
    (4, "vid4_closeup_eye", 680, 510, 180, 15),
]
KARE_ATLAMA = 2  # 30 kare/sn -> 15 kare/sn

# FPGA'daki sabit göz arama bölgesi (pupil_detector.v içindeki ROI)
ROI_X_MIN, ROI_X_MAX = 90, 230
ROI_Y_MIN, ROI_Y_MAX = 104, 184


def png_kaydet(yol, goruntu):
    basarili, veri = cv2.imencode(".png", goruntu)
    if not basarili:
        raise RuntimeError("PNG kodlanamadı: " + str(yol))
    veri.tofile(str(yol))


def videoyu_cevir(yol, w, h, x, y):
    cap = cv2.VideoCapture(str(yol))
    if not cap.isOpened():
        raise RuntimeError("Video açılamadı: " + str(yol))
    kareler = []
    kaynak_no = []
    i = 0
    while True:
        basarili, kare = cap.read()
        if not basarili:
            break
        if i % KARE_ATLAMA == 0:
            gri = cv2.cvtColor(kare, cv2.COLOR_BGR2GRAY)
            kesit = gri[y:y + h, x:x + w]
            if kesit.shape != (h, w):
                raise RuntimeError(f"Kırpma video sınırını aşıyor: {kesit.shape}")
            kucuk = cv2.resize(kesit, (320, 240), interpolation=cv2.INTER_AREA)
            kareler.append(kucuk)
            kaynak_no.append(i)
        i += 1
    cap.release()
    return np.stack(kareler).astype(np.uint8), np.array(kaynak_no, dtype=np.int32)


def kontrol_resmi(kareler, ad):
    # 12 kareyi eşit aralıklarla seçip sarı ROI çerçevesiyle 4x3 tablo yapar
    secilen = np.linspace(0, len(kareler) - 1, 12).astype(int)
    kutular = []
    for n in secilen:
        renkli = cv2.cvtColor(kareler[n], cv2.COLOR_GRAY2BGR)
        cv2.rectangle(renkli, (ROI_X_MIN, ROI_Y_MIN), (ROI_X_MAX, ROI_Y_MAX), (0, 220, 255), 1)
        cv2.putText(renkli, f"kare {n}", (4, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 255, 0), 1)
        kutular.append(renkli)
    satirlar = [np.hstack(kutular[r * 4:(r + 1) * 4]) for r in range(3)]
    tablo = np.vstack(satirlar)
    cv2.putText(tablo, ad, (4, tablo.shape[0] - 6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
    return tablo


def main():
    videolar = sorted(VIDEO_KLASORU.glob("*.mp4"))
    if len(videolar) != 4:
        print(f"HATA: test_videos içinde 4 video bekleniyordu, {len(videolar)} bulundu.")
        sys.exit(1)
    CIKTI_KLASORU.mkdir(parents=True, exist_ok=True)

    for sira, ad, w, h, x, y in AYARLAR:
        yol = videolar[sira - 1]
        print(f"{ad}: {yol.name} okunuyor...")
        kareler, kaynak_no = videoyu_cevir(yol, w, h, x, y)

        npz_yolu = CIKTI_KLASORU / f"{ad}.npz"
        np.savez_compressed(str(npz_yolu), kareler=kareler, kaynak_kare_no=kaynak_no,
                            video_adi=np.array(yol.name))
        png_yolu = CIKTI_KLASORU / f"{ad}_kontrol.png"
        png_kaydet(png_yolu, kontrol_resmi(kareler, ad))

        print(f"   kare sayısı  : {len(kareler)}  (boyut {kareler.shape[2]}x{kareler.shape[1]})")
        print(f"   ortalama ışık: {kareler.mean():.1f}  (0=siyah, 255=beyaz)")
        print(f"   kayıt        : {npz_yolu.relative_to(PROJE)}")
        print(f"   kontrol resmi: {png_yolu.relative_to(PROJE)}")
        print()

    print("Bitti.")


if __name__ == "__main__":
    main()