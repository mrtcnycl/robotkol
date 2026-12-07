# tools/video_bilgi.py
# Amaç: test_videos içindeki ham videoların OpenCV ile okunabildiğini
# doğrulamak, temel bilgilerini yazdırmak ve her videodan bir örnek kare kaydetmek.
# Mevcut proje dosyalarının hiçbirini değiştirmez.

import sys
from pathlib import Path

import cv2

PROJE = Path(__file__).resolve().parent.parent
VIDEO_KLASORU = PROJE / "test_videos"
CIKTI_KLASORU = PROJE / "analiz" / "video_bilgi"


def png_kaydet(yol, goruntu):
    # cv2.imwrite Windows'ta Türkçe karakterli yollarda sorun çıkarabilir;
    # bu yöntem her yolda çalışır.
    basarili, veri = cv2.imencode(".png", goruntu)
    if not basarili:
        raise RuntimeError("PNG kodlanamadı: " + str(yol))
    veri.tofile(str(yol))


def kare_say(yol):
    cap = cv2.VideoCapture(str(yol))
    sayac = 0
    while True:
        basarili, _ = cap.read()
        if not basarili:
            break
        sayac += 1
    cap.release()
    return sayac


def orta_kare_al(yol, kare_sayisi):
    cap = cv2.VideoCapture(str(yol))
    cap.set(cv2.CAP_PROP_POS_FRAMES, kare_sayisi // 2)
    basarili, kare = cap.read()
    cap.release()
    return kare if basarili else None


def main():
    videolar = sorted(VIDEO_KLASORU.glob("*.mp4"))  # tracked_outputs dahil değil
    if not videolar:
        print("HATA: test_videos klasöründe .mp4 bulunamadı:", VIDEO_KLASORU)
        sys.exit(1)

    CIKTI_KLASORU.mkdir(parents=True, exist_ok=True)
    print("OpenCV sürümü:", cv2.__version__)
    print()

    for sira, yol in enumerate(videolar, start=1):
        cap = cv2.VideoCapture(str(yol))
        if not cap.isOpened():
            print(f"vid{sira}: AÇILAMADI -> {yol.name}")
            continue
        genislik = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        yukseklik = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = cap.get(cv2.CAP_PROP_FPS)
        cap.release()

        kare_sayisi = kare_say(yol)
        sure = kare_sayisi / fps if fps > 0 else 0.0

        print(f"vid{sira}: {yol.name}")
        print(f"   çözünürlük : {genislik}x{yukseklik}")
        print(f"   fps        : {fps:.2f}")
        print(f"   kare sayısı: {kare_sayisi}")
        print(f"   süre       : {sure:.1f} sn")

        kare = orta_kare_al(yol, kare_sayisi)
        if kare is not None:
            png_yolu = CIKTI_KLASORU / f"vid{sira}_orta_kare.png"
            png_kaydet(png_yolu, kare)
            print(f"   örnek kare : {png_yolu.relative_to(PROJE)}")
        print()

    print("Bitti.")


if __name__ == "__main__":
    main()