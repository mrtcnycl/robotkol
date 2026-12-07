# tools/yontem_sec.py
# Amaç: Kartta (top_v2) eski ve yeni yöntem arasında USB üzerinden geçiş yapmak.
# Monitördeki yeşil artı seçilen yöntemi gösterir; LED 5 yanıksa yeni yöntem seçilidir.
# (S2 düğmesi bazı kartlarda çalışmadığı için bu araç eklendi.)
#
# Kullanım (proje klasöründen):
#   py -3.9 tools\yontem_sec.py yeni
#   py -3.9 tools\yontem_sec.py eski
#   py -3.9 tools\yontem_sec.py          -> sadece şu an hangisinin seçili olduğunu söyler

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fpga_baglanti_testi import SeriPort, com_portlarini_listele  # noqa: E402


def main():
    istek = sys.argv[1].lower() if len(sys.argv) > 1 else ""
    if istek not in ("", "yeni", "eski"):
        print("Kullanım: py -3.9 tools\\yontem_sec.py yeni|eski")
        sys.exit(1)
    portlar = com_portlarini_listele()
    port = "COM4" if "COM4" in portlar else (portlar[0] if portlar else None)
    if port is None:
        print("HATA: COM portu yok, USB kablosunu kontrol et.")
        sys.exit(1)

    ser = SeriPort(port)
    try:
        ser.temizle()
        ser.yaz(b"\x00")
        time.sleep(0.05)
        if istek:
            ser.yaz(b"\x4E" if istek == "yeni" else b"\x45")
            time.sleep(0.05)
        ser.temizle()
        ser.yaz(b"\x54")
        p = ser.oku(8, sure_sn=1.0)
    finally:
        ser.kapat()

    if len(p) != 8 or p[0] != 0xAA:
        print("HATA: Karttan cevap gelmedi.")
        sys.exit(1)
    secili = "YENİ" if (p[2] >> 3) & 1 else "ESKİ"
    print(f"Şu an seçili yöntem: {secili}")
    if istek == "yeni" and secili != "YENİ":
        print("Yeni yöntem seçilemedi: kartta top_v2 yüklü değil (arkadaşın tasarımı çalışıyor).")


if __name__ == "__main__":
    main()
