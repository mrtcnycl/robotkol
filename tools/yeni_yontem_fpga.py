# tools/yeni_yontem_fpga.py
# Amaç: YENİ yöntemi GERÇEK FPGA üzerinde ölçmek ve bilgisayardaki Python modeliyle
# karşılaştırmak.
#
# Ön koşul: Kartta top_v2 tasarımı çalışıyor (SRAM'e yüklenmiş) ve S2 ile YENİ yöntem
# seçilmiş (LED 5 YANIK).
#
# Her etiketli kare için:
#   1) Kare USB (HIL) ile karta gönderilir (0x5A 0xA5 + 40960 bayt).
#   2) Kartın sinir ağı kararını bitirmesi için 'T' (0x54) ile durum ayrıca sorulur.
#      (Kartın kare sonunda kendiliğinden yolladığı cevap, sinir ağı bitmeden gelir.)
#   3) Kartın kararı (bulundu, x, y), Python'daki tamsayı modelin kararıyla karşılaştırılır.
# Sonuçlar analiz\yeni_yontem\<kayıt>_yeni_fpga.csv dosyasına yazılır;
#   py -3.9 tools\olc.py --yeni-fpga
# ile etiketlere göre puanlanır.
#
# Not: Kartta FİNAL model (bütün kişilerle eğitilmiş, analiz\model) gömülüdür. Bu test
# öncelikle "kart = Python" olduğunu doğrular. Kişiye göre ayrılmış başarı oranları
# yeni_yontem.py'dedir; kart Python ile aynıysa o oranlar kart için de geçerlidir.
#
# Kullanım (proje klasöründen):
#   py -3.9 tools\yeni_yontem_fpga.py              -> etiketli bütün kayıtlar (~5 dakika)
#   py -3.9 tools\yeni_yontem_fpga.py vid4         -> sadece adı vid4 ile başlayanlar

import csv
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eski_yontem_sim as sim                                      # noqa: E402
import model_hazirla as model                                      # noqa: E402
import yeni_yontem as yeni                                         # noqa: E402
from fpga_baglanti_testi import SeriPort, com_portlarini_listele   # noqa: E402

PROJE = Path(__file__).resolve().parent.parent
CIKTI_KLASORU = PROJE / "analiz" / "yeni_yontem"


def port_bul():
    portlar = com_portlarini_listele()
    if "COM4" in portlar:
        return "COM4"
    return portlar[0] if portlar else None


def telemetri(p):
    durum = p[2]
    return int(durum & 1), (((durum >> 1) & 1) << 8) | p[3], p[4]


def yontem_biti(p):
    """top_v2'de telemetri durum baytının 3. biti = seçili yöntem (1 = yeni).
    Arkadaşın tasarımında bu bit hep 0'dır."""
    return (p[2] >> 3) & 1


class TasarimHatasi(Exception):
    pass


class Baglanti:
    """Kopmalarda portu yeniden açan küçük sarmalayıcı."""

    def __init__(self):
        self.ser = None
        self.ac()

    def ac(self):
        if self.ser is not None:
            self.ser.kapat()
            self.ser = None
        for _ in range(10):
            port = port_bul()
            if port:
                try:
                    self.ser = SeriPort(port)
                    self.ser.temizle()
                    return
                except RuntimeError:
                    pass
            time.sleep(0.5)
        raise RuntimeError("FPGA'ya bağlanılamadı (USB kablosunu kontrol et).")

    def yeni_yontemi_sec(self):
        """USB'den 'N' komutuyla yeni yöntemi seçer ve gerçekten seçildiğini kontrol eder."""
        self.ser.temizle()
        self.ser.yaz(b"\x00")      # HIL modundan çık
        time.sleep(0.05)
        self.ser.yaz(b"\x4E")      # 'N' = yeni yöntem
        time.sleep(0.05)
        self.ser.temizle()
        self.ser.yaz(b"\x54")
        p = self.ser.oku(8, sure_sn=1.0)
        if len(p) != 8 or p[0] != 0xAA:
            raise TasarimHatasi("Karttan cevap gelmedi (USB kablosunu kontrol et).")
        if not yontem_biti(p):
            raise TasarimHatasi("Kart yeni yöntemi seçemedi: kartta top_v2 YOK (arkadaşın tasarımı çalışıyor).\n"
                                "  Yeni tasarımı tekrar yükle (programmer_cli ... --run 2) ve yeniden dene.")

    def kare_karari(self, kare):
        """Kareyi gönderir, sinir ağının kararını 'T' ile okur. Hata olursa None."""
        for deneme in range(3):
            try:
                self.ser.temizle()
                self.ser.yaz(b"\x5A\xA5" + np.ascontiguousarray(kare[64:224, 32:288][:, ::-1]).tobytes())
                ilk = self.ser.oku(8, sure_sn=2.0)
                if len(ilk) != 8 or ilk[0] != 0xAA:
                    raise IOError("kare cevabı yok")
                time.sleep(0.005)                     # sinir ağı ~0,05 ms'de biter
                self.ser.yaz(b"\x54")
                cevap = self.ser.oku(8, sure_sn=1.0)
                if len(cevap) == 8 and cevap[0] == 0xAA and cevap[1] == 0x55:
                    if not yontem_biti(cevap):
                        raise TasarimHatasi("Ölçüm sırasında kart ESKİ yönteme döndü. Büyük ihtimalle USB kablosu "
                                            "bir an koptu ve kart arkadaşın tasarımıyla yeniden açıldı.\n"
                                            "  Kabloyu sabitle, yeni tasarımı tekrar yükle ve yeniden dene.")
                    return telemetri(cevap)
                raise IOError("T cevabı yok")
            except (IOError, OSError):
                if deneme < 2:
                    print("   (bağlantı sorunu, yeniden deneniyor...)")
                    self.ac()
        return None

    def kapat(self):
        if self.ser is not None:
            try:
                self.ser.yaz(b"\x00")   # canlı kameraya dön (seçili yöntem YENİ kalır)
            except Exception:
                pass
            self.ser.kapat()


def python_karari(q, kare):
    d = sim.yeni_durum()
    sim.kare_isle(kare, d)
    b, x, y, _ = model.karar_tamsayi_z(q, yeni.adaylari_sec(d["S"]))
    return (b, x, y) if b else (0, -1, -1)


def main():
    filtre = sys.argv[1] if len(sys.argv) > 1 else ""
    adlar = [ad for kay in yeni.KISILER.values() for ad in kay if ad.startswith(filtre)]
    if not adlar:
        print("HATA: etiketli kayıt bulunamadı.")
        sys.exit(1)
    q = model.modeli_yukle()
    toplam_kare = sum(len(yeni.etiketleri_oku(ad)) for ad in adlar)
    print(f"{len(adlar)} kayıt, {toplam_kare} etiketli kare (yaklaşık {toplam_kare * 0.5 / 60:.0f} dakika).")
    print("Yeni yöntem USB üzerinden otomatik seçilecek (LED 5'e bakmaya gerek yok).\n")

    CIKTI_KLASORU.mkdir(parents=True, exist_ok=True)
    b = Baglanti()
    genel_ayni = genel_toplam = 0
    try:
        b.yeni_yontemi_sec()
        print("Kartta yeni tasarım var, yeni yöntem seçildi.\n")
        for ad in adlar:
            kareler = yeni.kareleri_oku(ad)
            numaralar = sorted(yeni.etiketleri_oku(ad))
            satirlar = []
            ayni = 0
            for sira, n in enumerate(numaralar):
                kare = kareler[n]
                fpga = b.kare_karari(kare)
                py = python_karari(q, kare)
                if fpga is None:
                    satirlar.append([n, 0, -1, -1, py[0], py[1], py[2], 0])
                    continue
                fpga = fpga if fpga[0] else (0, -1, -1)
                esit = int(fpga == py)
                ayni += esit
                satirlar.append([n, fpga[0], fpga[1], fpga[2], py[0], py[1], py[2], esit])
                # Erken kontrol: ilk 6 karenin çoğu tutmuyorsa büyük ihtimalle yanlış mod/tasarım
                if genel_toplam == 0 and sira == 5 and ayni < 3:
                    print("\nDURDURULDU: İlk 6 karenin sadece", ayni, "tanesi Python ile aynı.")
                    print("Kartta yeni tasarım var ama kararlar Python'dan farklı. Bu bir hata olabilir;")
                    print("çıktıyı ve analiz\\yeni_yontem\\*_yeni_fpga.csv dosyalarını incelemek gerekiyor.")
                    raise KeyboardInterrupt
                if (sira + 1) % 25 == 0:
                    print(f"   {ad}: {sira + 1}/{len(numaralar)}  kart = Python: {ayni}/{sira + 1}")
            with open(CIKTI_KLASORU / f"{ad}_yeni_fpga.csv", "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["kare_no", "bulundu", "x", "y", "py_bulundu", "py_x", "py_y", "ayni"])
                w.writerows(satirlar)
            print(f"{ad}: {len(numaralar)} karenin {ayni} tanesinde kart = Python "
                  f"(%{100 * ayni / max(len(numaralar), 1):.1f})")
            genel_ayni += ayni
            genel_toplam += len(numaralar)
    except TasarimHatasi as e:
        print("\nDURDURULDU: " + str(e))
    except KeyboardInterrupt:
        print("\nDurduruldu.")
    finally:
        b.kapat()

    print()
    print(f"SONUÇ: {genel_toplam} karenin {genel_ayni} tanesinde kartın kararı Python ile aynı "
          f"(%{100 * genel_ayni / max(genel_toplam, 1):.1f}).")
    print("Etiketlere göre puanlamak için:  py -3.9 tools\\olc.py --yeni-fpga")


if __name__ == "__main__":
    main()
