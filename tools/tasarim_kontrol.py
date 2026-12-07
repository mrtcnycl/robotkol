# tools/tasarim_kontrol.py
# Amaç: Kartta hangi tasarımın çalıştığını LED'e bakmadan anlamak.
# 20 saniye boyunca kartın durumunu sık sık sorar. Bu sırada S2'ye birkaç kez basılır.
#
#   - Arkadaşın tasarımı (top): S2 kamerayı yeniden başlatır -> "kamera ayarlandı" bir an HAYIR olur.
#   - Yeni tasarım (top_v2): S2 kamerayı ETKİLEMEZ; sadece yöntemi değiştirir.
#     Yeni yöntem seçiliyken göz bebeği koordinatları HER ZAMAN ÇİFT sayıdır.
#
# FPGA'ya program YÜKLEMEZ.
# Kullanım:  py -3.9 tools\tasarim_kontrol.py

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fpga_baglanti_testi import SeriPort, com_portlarini_listele  # noqa: E402


def main():
    portlar = com_portlarini_listele()
    port = "COM4" if "COM4" in portlar else (portlar[0] if portlar else None)
    if port is None:
        print("HATA: COM portu yok, USB kablosunu kontrol et.")
        sys.exit(1)
    ser = SeriPort(port)
    ser.temizle()
    ser.yaz(b"\x00")
    time.sleep(0.1)

    print("20 saniye boyunca kamera GÖZÜNE dönük olsun ve S2'ye 3-4 kez bas (aralarda 3 saniye bekle).\n")
    kamera_dustu = 0
    son_kamera = None
    pencere = []          # son 1 saniyedeki bulunan koordinatlar
    satir_zamani = time.perf_counter()
    baslangic = time.perf_counter()
    cift_pencere = 0
    tek_pencere = 0
    while time.perf_counter() - baslangic < 20:
        ser.temizle()
        ser.yaz(b"\x54")
        p = ser.oku(8, sure_sn=0.3)
        if len(p) == 8 and p[0] == 0xAA and p[1] == 0x55:
            durum = p[2]
            kamera = bool((durum >> 6) & 1)
            if son_kamera is True and not kamera:
                kamera_dustu += 1
                print(f"   {time.perf_counter() - baslangic:5.1f} sn: KAMERA YENİDEN BAŞLADI (S2 -> arkadaşın tasarımı)")
            son_kamera = kamera
            if durum & 1:
                x = (((durum >> 1) & 1) << 8) | p[3]
                pencere.append((x, p[4]))
        time.sleep(0.05)
        if time.perf_counter() - satir_zamani >= 1.0:
            if pencere:
                hepsi_cift = all(x % 2 == 0 and y % 2 == 0 for x, y in pencere)
                tur = "YENİ yöntem (hep çift)" if hepsi_cift else "eski yöntem"
                cift_pencere += hepsi_cift
                tek_pencere += (not hepsi_cift)
                print(f"   {time.perf_counter() - baslangic:5.1f} sn: {len(pencere):2d} ölçüm, son ({pencere[-1][0]},{pencere[-1][1]})  -> {tur}")
            else:
                print(f"   {time.perf_counter() - baslangic:5.1f} sn: göz bebeği bulunamadı")
            pencere = []
            satir_zamani = time.perf_counter()
    ser.kapat()

    print()
    if kamera_dustu:
        print(f"SONUÇ: Kartta ARKADAŞIN TASARIMI var (S2 kamerayı {kamera_dustu} kez yeniden başlattı).")
    elif cift_pencere and tek_pencere:
        print("SONUÇ: Kartta YENİ TASARIM var; S2 eski ve yeni yöntem arasında geçiş yapıyor.")
    elif cift_pencere:
        print("SONUÇ: Kartta YENİ TASARIM var ve sürekli YENİ yöntem seçili.")
    else:
        print("SONUÇ: Hep eski yöntem görüldü ve kamera hiç yeniden başlamadı.")
        print("       S2'ye basıldıysa: yeni tasarım var ama S2 çalışmıyor olabilir. Basılmadıysa tekrar dene.")


if __name__ == "__main__":
    main()
