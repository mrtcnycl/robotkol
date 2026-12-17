# tools/sd_durum.py
# Amaç: Karta "ağırlıkları SD karttan okuyabildin mi?" diye sormak.
# Kartta v5_sd_kart (veya sonrası) yüklü olmalı. USB'den 'S' komutu gönderilir;
# kart telemetri paketinin son baytında SD durumunu döndürür (0xA0 | kod).
#
# Kullanım (proje klasöründen):  py -3.9 tools\sd_durum.py

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fpga_baglanti_testi import SeriPort, com_portlarini_listele   # noqa: E402

DURUMLAR = {
    0: ("SD kart hâlâ okunuyor", "Birkaç saniye bekleyip tekrar dene."),
    1: ("AĞIRLIKLAR SD KARTTAN YÜKLENDİ", "Yeni yöntem SD karttaki AGIRLIK.BIN ile çalışıyor."),
    2: ("SD kart cevap vermiyor", "Kart takılı mı? USB'yi çıkar, kartı tam yerine it (klik), USB'yi tak, tasarımı yükle."),
    3: ("SD kart başlatılamadı", "Kartı çıkarıp tekrar tak; olmazsa başka bir kart dene."),
    4: ("FAT32 bulunamadı", "Kart FAT32 biçimli olmalı."),
    5: ("AGIRLIK.BIN bulunamadı", "Dosya kartın en üst klasöründe ve tam bu adla olmalı."),
    6: ("AGIRLIK.BIN bozuk", "Dosyayı analiz\\model klasöründen karta yeniden kopyala."),
    7: ("SD kart okuma hatası", "Kartı çıkarıp tekrar tak ve S1'e bas."),
}


def main():
    portlar = com_portlarini_listele()
    port = "COM4" if "COM4" in portlar else (portlar[0] if portlar else None)
    if port is None:
        print("COM portu yok: USB kablosu takılı mı?")
        sys.exit(1)
    ser = SeriPort(port)
    try:
        ser.temizle()
        ser.yaz(b"\x00")
        time.sleep(0.05)
        if "--yenile" in sys.argv:
            print("SD kart yeniden okunuyor ('R' komutu)...")
            ser.yaz(b"\x52")
            time.sleep(0.35)
        ser.temizle()
        ser.yaz(b"\x53")
        p = ser.oku(8, sure_sn=1.0)
    finally:
        ser.kapat()
    if len(p) != 8 or p[0] != 0xAA or p[1] != 0x55 or (p[7] >> 4) != 0xA:
        print("Kart 'S' komutuna cevap vermedi: kartta SD destekli tasarım (v5_sd_kart) yüklü değil.")
        print("Yüklemek için:  py -3.9 tools\\yeni_tasarimi_yukle.py --surum v5_sd_kart")
        sys.exit(1)
    kod = p[7] & 0x0F
    baslik, aciklama = DURUMLAR.get(kod, (f"bilinmeyen kod {kod}", ""))
    yontem = "YENİ" if (p[2] >> 3) & 1 else "ESKİ"
    print(f"SD durumu: {baslik}  (kod {kod})")
    print(f"   {aciklama}")
    if kod != 1:
        print("   Bu durumda yeni yöntem tasarıma gömülü ağırlıklarla çalışmaya devam eder.")
    print(f"Seçili yöntem: {yontem}")
    if kod != 1:
        # Teşhis bilgisi (bana yapıştırman için)
        ptip, spk, bit, son = p[3], p[4], p[5], p[6]
        adlar = ["imza55", "imzaAA", "bps_ok", "fat16_0", "spk_ok", "fat_adet_ok", "kume_ok", "ptip_fat32"]
        bitler = " ".join(f"{a}={(bit >> (7 - i)) & 1}" for i, a in enumerate(adlar))
        print(f"\nTeşhis: bölüm_tipi=0x{ptip:02X} küme_sektör={spk} aşama={son >> 5} "
              f"v2={(son >> 4) & 1} ccs={(son >> 3) & 1} ilk_bayt_üst3=0b{son & 7:03b}")
        print(f"        {bitler}")


if __name__ == "__main__":
    main()
