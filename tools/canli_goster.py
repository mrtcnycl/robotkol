# tools/canli_goster.py
# Amaç: CANLI GÖSTERİM. Kameranın görüntüsünü ve kartın (FPGA'nın) o anki kararını
# bilgisayar ekranında gösterir. Kararı FPGA verir; bilgisayar sadece gösterir.
#   - Mor çarpı  : YENİ yöntemin bulduğu göz bebeği
#   - Yeşil artı : ESKİ yöntemin bulduğu göz bebeği
#   - "YOK"      : göz bebeği bulunamadı (ör. göz kapalı)
# Tuşlar (pencere seçiliyken):  N = yeni yöntem,  E = eski yöntem,  Q veya ESC = çık
#
# Kartta v5_sd_kart yüklü olmalı. HDMI monitör takılıysa oradaki görüntü kısa anlarda
# takılabilir (USB görüntü okurken); bu normaldir.
#
# Kullanım (proje klasöründen):
#   py -3.9 tools\canli_goster.py              -> canlı pencere
#   py -3.9 tools\canli_goster.py --test 60    -> pencere açmadan 60 kare alır, özet yazar

import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fpga_baglanti_testi import SeriPort, com_portlarini_listele   # noqa: E402

SD_YAZI = {0: "SD okunuyor", 1: "agirliklar: SD KART", 2: "SD kart yok -> gomulu agirliklar",
           3: "SD baslatilamadi -> gomulu", 4: "FAT32 yok -> gomulu", 5: "AGIRLIK.BIN yok -> gomulu",
           6: "AGIRLIK.BIN bozuk -> gomulu", 7: "SD okuma hatasi -> gomulu"}


class KabloKoptu(Exception):
    pass


def port_bul():
    portlar = com_portlarini_listele()
    if "COM4" in portlar:
        return "COM4"
    return portlar[0] if portlar else None


def paket(ser, komut, n, sure=1.0):
    ser.temizle()
    ser.yaz(komut)
    p = ser.oku(n, sure_sn=sure)
    if len(p) != n or p[0] != 0xAA or p[1] != 0x55:
        return None
    return p


def coz(p):
    d = p[2]
    return {"bulundu": d & 1, "x": (((d >> 1) & 1) << 8) | p[3], "y": p[4], "yeni": (d >> 3) & 1}


def baglan():
    port = port_bul()
    if port is None:
        raise KabloKoptu("COM portu yok: USB kablosu takılı mı?")
    ser = SeriPort(port)
    ser.yaz(b"\x00")                      # HIL modundaysa canlı kameraya dön
    time.sleep(0.05)
    s = paket(ser, b"\x53", 8)
    if s is None or (s[7] >> 4) != 0xA:
        ser.kapat()
        raise KabloKoptu("Kartta v5_sd_kart yüklü değil (kablo çıkıp kart sıfırlanmış olabilir).\n"
                         "Yükle:  py -3.9 tools\\yeni_tasarimi_yukle.py --surum v5_sd_kart")
    return ser, s[7] & 0x0F


def yontem_sec(ser, yeni):
    ser.yaz(b"\x4E" if yeni else b"\x45")
    time.sleep(0.03)


def ciz(img80, k, sd_kod, fps):
    g = cv2.resize(img80, (320, 240), interpolation=cv2.INTER_LINEAR)
    r = cv2.resize(cv2.cvtColor(g, cv2.COLOR_GRAY2BGR), (640, 480), interpolation=cv2.INTER_NEAREST)
    renk = (255, 0, 255) if k["yeni"] else (0, 255, 0)
    if k["bulundu"]:
        x, y = k["x"] * 2, k["y"] * 2
        if k["yeni"]:
            cv2.line(r, (x - 14, y - 14), (x + 14, y + 14), renk, 3)
            cv2.line(r, (x - 14, y + 14), (x + 14, y - 14), renk, 3)
        else:
            cv2.line(r, (x - 18, y), (x + 18, y), renk, 3)
            cv2.line(r, (x, y - 18), (x, y + 18), renk, 3)
        durum = f"BULUNDU  x={k['x']} y={k['y']}"
    else:
        durum = "YOK (goz bebegi bulunamadi)"
    cv2.rectangle(r, (0, 0), (640, 58), (0, 0, 0), -1)
    cv2.putText(r, ("YENI yontem (sinir agi)" if k["yeni"] else "ESKI yontem") + f"   {fps:4.1f} kare/sn",
                (10, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.65, renk, 2)
    cv2.putText(r, durum, (10, 48), cv2.FONT_HERSHEY_SIMPLEX, 0.65, renk, 2)
    cv2.rectangle(r, (0, 452), (640, 480), (0, 0, 0), -1)
    cv2.putText(r, SD_YAZI.get(sd_kod, "?") + "    N=yeni  E=eski  Q=cik", (10, 472),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
    return r


def main():
    test = None
    if "--test" in sys.argv:
        i = sys.argv.index("--test")
        test = int(sys.argv[i + 1]) if i + 1 < len(sys.argv) else 60
    try:
        ser, sd_kod = baglan()
    except KabloKoptu as e:
        print(e)
        sys.exit(1)
    yontem_sec(ser, True)
    print(f"Bağlandı. {SD_YAZI.get(sd_kod)}. Yöntem: YENİ.")
    if test is None:
        print("Pencere seçiliyken: N = yeni, E = eski, Q = çık")

    fps, t0, sayac, bulunan, hata = 0.0, time.perf_counter(), 0, 0, 0
    bas = time.perf_counter()
    try:
        while True:
            p = paket(ser, b"\xC6", 4808, sure=0.5)
            if p is None:
                hata += 1
                if hata >= 20:
                    raise KabloKoptu("Karttan görüntü gelmiyor: USB kablosu çıktı mı?")
                continue
            hata = 0
            k = coz(p)
            img = np.frombuffer(bytes(p[8:]), np.uint8).reshape(60, 80)
            t = time.perf_counter()
            fps = 0.8 * fps + 0.2 / max(t - t0, 1e-3)
            t0 = t
            sayac += 1
            bulunan += k["bulundu"]
            if test is not None:
                if sayac >= test:
                    break
                continue
            cv2.imshow("Goz bebegi takibi (karar FPGA'da)", ciz(img, k, sd_kod, fps))
            tus = cv2.waitKey(1) & 0xFF
            if tus in (ord("q"), ord("Q"), 27):
                break
            if tus in (ord("n"), ord("N")):
                yontem_sec(ser, True)
            if tus in (ord("e"), ord("E")):
                yontem_sec(ser, False)
            if cv2.getWindowProperty("Goz bebegi takibi (karar FPGA'da)", cv2.WND_PROP_VISIBLE) < 1:
                break
    except KabloKoptu as e:
        print("\nDURDU: " + str(e))
        print("Kabloyu tak, sonra:  py -3.9 tools\\yeni_tasarimi_yukle.py --surum v5_sd_kart")
    finally:
        try:
            yontem_sec(ser, True)
        except Exception:
            pass
        ser.kapat()
        cv2.destroyAllWindows()
    if test is not None and sayac:
        sure = time.perf_counter() - bas
        print(f"TEST: {sayac} kare alındı, {sayac / sure:.1f} kare/sn, "
              f"göz bebeği bulunan kare: {bulunan} (%{100 * bulunan / sayac:.0f})")


if __name__ == "__main__":
    main()
