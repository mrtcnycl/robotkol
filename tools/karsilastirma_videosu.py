# tools/karsilastirma_videosu.py
# Amaç: ESKİ ve YENİ yöntemi AYNI kayıtta, GERÇEK KART üzerinde karşılaştırıp
# yan yana bir video yapmak.
#
# Ön koşul: Kartta top_v2 yüklü (SRAM). Yöntem USB'den otomatik seçilir.
#
# Nasıl çalışır:
#   1) Kartta ESKİ yöntem seçilir; kaydın bütün kareleri sırayla HIL ile karta
#      gönderilir ve her karede kartın kararı okunur.
#   2) Kartta YENİ yöntem seçilir; aynı kareler tekrar gönderilir.
#   3) Video: solda eski yöntem (yeşil artı), sağda yeni yöntem (mor çarpı).
#      Etiketli karelerde göz bebeğinin gerçek yeri kırmızı halka ile gösterilir.
#   Her iki karar da kartın kendisinden gelir; bilgisayar sadece kareleri gönderir.
#
# Kullanım (proje klasöründen):
#   py -3.9 tools\karsilastirma_videosu.py ali_koyu_20261130_073109
#   py -3.9 tools\karsilastirma_videosu.py kisi2_acik_20261130_075655
#   py -3.9 tools\karsilastirma_videosu.py vid4 40      -> sadece ilk 40 kare (deneme)
#
# Süre: kare başına yaklaşık 1 saniye (iki yöntem için). 275 kare ~ 5 dakika.

import csv
import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import yeni_yontem as yeni                                         # noqa: E402
from fpga_baglanti_testi import SeriPort, com_portlarini_listele   # noqa: E402

PROJE = Path(__file__).resolve().parent.parent
CIKTI_KLASORU = PROJE / "analiz" / "karsilastirma"
ROI = (90, 104, 230, 184)   # FPGA arama kutusu (320x240)


def port_bul():
    portlar = com_portlarini_listele()
    if "COM4" in portlar:
        return "COM4"
    return portlar[0] if portlar else None


class Kart:
    def __init__(self):
        port = port_bul()
        if port is None:
            raise RuntimeError("COM portu yok, USB kablosunu kontrol et.")
        self.ser = SeriPort(port)

    def durum(self):
        self.ser.temizle()
        self.ser.yaz(b"\x54")
        p = self.ser.oku(8, sure_sn=1.0)
        if len(p) != 8 or p[0] != 0xAA or p[1] != 0x55:
            return None
        d = p[2]
        return {"bulundu": d & 1, "x": (((d >> 1) & 1) << 8) | p[3], "y": p[4], "yeni": (d >> 3) & 1}

    def yontem_sec(self, yeni_mi):
        self.ser.temizle()
        self.ser.yaz(b"\x00")
        time.sleep(0.05)
        self.ser.yaz(b"\x4E" if yeni_mi else b"\x45")
        time.sleep(0.05)
        d = self.durum()
        if d is None:
            raise RuntimeError("Karttan cevap gelmedi.")
        if d["yeni"] != int(yeni_mi):
            raise RuntimeError("Yöntem seçilemedi: kartta top_v2 yüklü değil. Yeni tasarımı tekrar yükle.")

    def kare_gonder(self, kare, yeni_mi):
        self.ser.temizle()
        self.ser.yaz(b"\x5A\xA5" + np.ascontiguousarray(kare[64:224, 32:288][:, ::-1]).tobytes())
        ilk = self.ser.oku(8, sure_sn=2.0)
        if len(ilk) != 8 or ilk[0] != 0xAA:
            raise RuntimeError("Kare cevabı gelmedi (USB kablosu koptu mu?).")
        time.sleep(0.005)
        d = self.durum()
        if d is None:
            raise RuntimeError("Durum cevabı gelmedi (USB kablosu koptu mu?).")
        if d["yeni"] != int(yeni_mi):
            raise RuntimeError("Kart seçili yöntemi kaybetti: kablo koptu ve kart yeniden açıldı. "
                               "Yeni tasarımı tekrar yükleyip yeniden dene.")
        return (d["bulundu"], d["x"], d["y"]) if d["bulundu"] else (0, -1, -1)

    def kapat(self):
        try:
            self.ser.yaz(b"\x00")
        except Exception:
            pass
        self.ser.kapat()


def ciz_panel(kare, karar, etiket, baslik, renk, carpi):
    r = cv2.resize(cv2.cvtColor(kare, cv2.COLOR_GRAY2BGR), (640, 480), interpolation=cv2.INTER_NEAREST)
    cv2.rectangle(r, (ROI[0] * 2, ROI[1] * 2), (ROI[2] * 2, ROI[3] * 2), (0, 220, 255), 1)
    if etiket is not None and etiket[0] == 1:
        cv2.circle(r, (etiket[1] * 2, etiket[2] * 2), 9, (0, 0, 255), 2)
    if karar[0]:
        x, y = karar[1] * 2, karar[2] * 2
        if carpi:
            cv2.line(r, (x - 12, y - 12), (x + 12, y + 12), renk, 3)
            cv2.line(r, (x - 12, y + 12), (x + 12, y - 12), renk, 3)
        else:
            cv2.line(r, (x - 16, y), (x + 16, y), renk, 3)
            cv2.line(r, (x, y - 16), (x, y + 16), renk, 3)
    else:
        cv2.putText(r, "YOK (bulunamadi)", (10, 465), cv2.FONT_HERSHEY_SIMPLEX, 0.7, renk, 2)
    cv2.rectangle(r, (0, 0), (640, 34), (0, 0, 0), -1)
    cv2.putText(r, baslik, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, renk, 2)
    return r


def sinif(karar, etiket):
    if etiket is None:
        return None
    durum, ex, ey = etiket
    if durum == 1:
        if not karar[0]:
            return "kacirma"
        h = np.hypot(karar[1] - ex, karar[2] - ey)
        return "isabet" if h <= 8 else ("yakin" if h <= 15 else "yanlis_yer")
    return "yanlis_alarm" if karar[0] else "dogru_red"


def main():
    if len(sys.argv) < 2:
        print("Kullanım: py -3.9 tools\\karsilastirma_videosu.py KAYIT_ADI [KARE_SAYISI]")
        sys.exit(1)
    kaynaklar = {**{p.stem: p for p in (PROJE / "analiz" / "kareler").glob("*.npz")},
                 **{p.stem: p for p in (PROJE / "analiz" / "kayitlar").glob("*.npz")}}
    eslesen = [ad for ad in kaynaklar if ad.startswith(sys.argv[1])]
    if len(eslesen) != 1:
        print("HATA: tam olarak bir kayıt eşleşmeli. Eşleşenler:", eslesen or "yok")
        sys.exit(1)
    ad = eslesen[0]
    kareler = yeni.kareleri_oku(ad)
    if len(sys.argv) > 2:
        kareler = kareler[:int(sys.argv[2])]
    try:
        etiketler = yeni.etiketleri_oku(ad)
    except FileNotFoundError:
        etiketler = {}
    n = len(kareler)
    print(f"{ad}: {n} kare, iki yöntem için kartta işlenecek (yaklaşık {n / 60:.0f} dakika).")
    print("Kabloya dokunma. Bu sırada monitörde gönderilen kareler görünür.\n")

    kart = Kart()
    kararlar = {}
    try:
        for yeni_mi, isim in ((False, "ESKİ"), (True, "YENİ")):
            kart.yontem_sec(yeni_mi)
            liste = []
            bas = time.perf_counter()
            for i, kare in enumerate(kareler):
                liste.append(kart.kare_gonder(kare, yeni_mi))
                if (i + 1) % 50 == 0 or i == n - 1:
                    print(f"   {isim} yöntem: {i + 1}/{n}  ({time.perf_counter() - bas:.0f} sn)")
            kararlar[isim] = liste
        kart.yontem_sec(True)       # bitince YENİ yöntemde bırak (LED 5 yanık)
    except RuntimeError as e:
        print("\nDURDURULDU: " + str(e))
        kart.kapat()
        sys.exit(1)
    kart.kapat()

    CIKTI_KLASORU.mkdir(parents=True, exist_ok=True)
    video_yolu = CIKTI_KLASORU / f"{ad}_eski_yeni.mp4"
    yazici = cv2.VideoWriter(str(video_yolu), cv2.VideoWriter_fourcc(*"mp4v"), 6, (1280, 480))
    sayac = {"ESKİ": {}, "YENİ": {}}
    with open(CIKTI_KLASORU / f"{ad}_eski_yeni.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["kare_no", "eski_bulundu", "eski_x", "eski_y", "yeni_bulundu", "yeni_x", "yeni_y",
                    "etiket_durum", "etiket_x", "etiket_y"])
        for i in range(n):
            e, y = kararlar["ESKİ"][i], kararlar["YENİ"][i]
            et = etiketler.get(i)
            for isim, k in (("ESKİ", e), ("YENİ", y)):
                s = sinif(k, et)
                if s:
                    sayac[isim][s] = sayac[isim].get(s, 0) + 1
            sol = ciz_panel(kareler[i], e, et, f"ESKI yontem (kart)   kare {i}", (0, 255, 0), carpi=False)
            sag = ciz_panel(kareler[i], y, et, "YENI yontem (kart)", (255, 0, 255), carpi=True)
            panel = np.hstack([sol, sag])
            cv2.line(panel, (640, 0), (640, 480), (255, 255, 255), 2)
            yazici.write(panel)
            w.writerow([i, *e, *y, *(et if et else ("", "", ""))])
    yazici.release()

    print(f"\nVideo: {video_yolu.relative_to(PROJE)}")
    if etiketler:
        print("\nEtiketli karelerde (kartın kendi kararları):")
        print(f"   {'':14s}{'ESKİ':>8s}{'YENİ':>8s}")
        for s, ad_s in (("isabet", "İsabet"), ("yakin", "Yakın"), ("yanlis_yer", "Yanlış yer"),
                        ("kacirma", "Kaçırma"), ("yanlis_alarm", "Yanlış alarm")):
            print(f"   {ad_s:14s}{sayac['ESKİ'].get(s, 0):8d}{sayac['YENİ'].get(s, 0):8d}")
        # Kayıt mı daha yeni, kartın modeli mi? Model eğitildikten sonra alınan/etiketlenen kayıt
        # o modelin eğitiminde OLAMAZ.
        etiket_yolu = PROJE / "analiz" / "etiketler" / f"{ad}.csv"
        model_yolu = PROJE / "analiz" / "model" / "model.npz"
        if ad.startswith("yapay_"):
            print("   (Not: yapay görüntüler; hiçbir modelin eğitimine girmez.)")
        elif etiket_yolu.exists() and model_yolu.exists() and etiket_yolu.stat().st_mtime > model_yolu.stat().st_mtime:
            print("   (Not: bu kayıt, son modelin eğitiminden SONRA etiketlendi; model bu kaydı görmedi.)")
        else:
            print("   (Not: bu kayıt son modelin eğitiminde olabilir; sonuçlar gerçekte olduğundan iyi görünebilir.)")
    try:
        os.startfile(str(video_yolu))
    except OSError:
        pass


if __name__ == "__main__":
    main()
