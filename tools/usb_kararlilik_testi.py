# tools/usb_kararlilik_testi.py
# Amaç: USB kablosunun / bağlantının sağlam olup olmadığını ölçmek.
# 60 saniye boyunca her yarım saniyede FPGA'ya "durumunu söyle" (T) diye sorar.
# FPGA'ya program YÜKLEMEZ, hiçbir ayarı değiştirmez.
#
# Kullanım (proje klasöründen):
#   py -3.9 tools\usb_kararlilik_testi.py          -> 60 saniye
#   py -3.9 tools\usb_kararlilik_testi.py 120      -> 120 saniye
#
# Test sırasında kabloyu ve kartı hafifçe oynatarak hangi durumda koptuğunu bulabilirsin.

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fpga_baglanti_testi import SeriPort, com_portlarini_listele  # noqa: E402


def port_bul():
    portlar = com_portlarini_listele()
    if "COM4" in portlar:
        return "COM4"
    return portlar[0] if portlar else None


def main():
    sure = float(sys.argv[1]) if len(sys.argv) > 1 else 60.0
    print(f"USB kararlılık testi: {sure:.0f} saniye. Kabloyu ve kartı hafifçe oynatabilirsin.")
    print("Her satır 5 saniyeyi özetler.   . = cevap geldi   x = cevap yok   K = bağlantı koptu\n")

    basarili = cevapsiz = kopma = 0
    ser = None
    satir = ""
    baslangic = time.perf_counter()
    son_ozet = baslangic
    while time.perf_counter() - baslangic < sure:
        if ser is None:
            port = port_bul()
            if port is None:
                kopma += 1
                satir += "K"
                time.sleep(0.5)
            else:
                try:
                    ser = SeriPort(port)
                except RuntimeError:
                    kopma += 1
                    satir += "K"
                    time.sleep(0.5)
        if ser is not None:
            try:
                ser.temizle()
                ser.yaz(b"\x54")
                cevap = ser.oku(8, sure_sn=0.5)
            except Exception:
                cevap = b""
            if len(cevap) == 8 and cevap[0] == 0xAA and cevap[1] == 0x55:
                basarili += 1
                satir += "."
            else:
                cevapsiz += 1
                satir += "x"
                # Port koptuysa yeniden açmayı dene
                ser.kapat()
                ser = None
            time.sleep(0.5)

        if time.perf_counter() - son_ozet >= 5:
            gecen = time.perf_counter() - baslangic
            print(f"   {gecen:5.0f} sn  {satir}")
            satir = ""
            son_ozet = time.perf_counter()

    if ser is not None:
        ser.kapat()
    toplam = basarili + cevapsiz + kopma
    print()
    print(f"SONUÇ: {toplam} denemenin {basarili} tanesi başarılı (%{100 * basarili / max(toplam, 1):.1f}),"
          f" {cevapsiz} cevapsız, {kopma} kez port hiç yoktu (kablo kopuk).")
    if basarili == toplam and toplam > 0:
        print("BAĞLANTI SAĞLAM.")
    else:
        print("BAĞLANTI SORUNLU: kabloyu veya USB girişini değiştir.")


if __name__ == "__main__":
    main()
