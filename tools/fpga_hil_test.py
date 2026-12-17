# tools/fpga_hil_test.py
# Amaç: v5_1_eski, v5_2_gelismis ve v6_yeni modellerini SIRAYLA FİZİKSEL TANG NANO 9K
#       FPGA'sına USB'den (0x57 0xA7) yükleyip, KİLİTLİ görünmemiş-kişiler fotoğraflarını
#       HIL (0x5A 0xA5) ile GERÇEK FPGA DONANIMINA göndererek:
#         1) Fiziksel FPGA kararları = Python tamsayı modeli %100 bit-birebir mi doğrular,
#         2) 3 modelin GERÇEK FPGA DONANIMI üzerindeki dürüst puan tablosunu çıkarır,
#         3) Zorlu karelerde 3 modelin gerçek FPGA kararlarını yan yana görsel tablo yapar
#            (analiz\rontgen\fpga_3model_kiyas.png).

import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eski_yontem_sim as sim      # noqa: E402
import model_hazirla as mh         # noqa: E402
import olc                         # noqa: E402
import sd_model_yukle as sdm       # noqa: E402
import yeni_yontem as yeni         # noqa: E402
from fpga_baglanti_testi import SeriPort, com_portlarini_listele  # noqa: E402

PROJE = Path(__file__).resolve().parent.parent
HAZIR = PROJE / "analiz" / "dis_fotolar" / "fpga_hazir"
ARSIV = PROJE / "analiz" / "model" / "arsiv"
ROI = (90, 104, 230, 184)


def _carp_karart(k, kat):
    return np.clip(k.astype(np.float32) * kat, 0, 255).astype(np.uint8)


def _yan_carp(k, yon, karanlik_uc=0.20, parlak_uc=1.00):
    t = np.linspace(0.0, 1.0, k.shape[1], dtype=np.float32)[None, :]
    if yon < 0:
        t = 1.0 - t
    egim = karanlik_uc + (parlak_uc - karanlik_uc) * (t ** 2.0)
    return np.clip(k.astype(np.float32) * egim, 0, 255).astype(np.uint8)


def test_paketi_hazirla():
    """Kilitli görünmemiş kişilerden 48 çeşitli zorlu kare seçer (normal, çarpımsal karanlık Y~28, yan ışık, kapalı/kaş/burun)."""
    te = np.load(str(HAZIR / "kilitli_test.npz"))
    kareler, durumlar, xs, ys = te["kareler"], te["durum"], te["x"], te["y"]
    acik_idx = [i for i in range(len(kareler)) if durumlar[i] == 1]
    yok_idx = [i for i in range(len(kareler)) if durumlar[i] == 0]

    sec_a = [acik_idx[i] for i in np.linspace(0, len(acik_idx) - 1, 32).astype(int)]
    sec_y = [yok_idx[i] for i in np.linspace(0, len(yok_idx) - 1, 16).astype(int)]

    paket = []  # (etiket_ad, kare_320, (durum, ex, ey))
    for k, i in enumerate(sec_a):
        et = (1, int(xs[i]), int(ys[i]))
        if k < 8:
            paket.append(("normal", kareler[i], et))
        elif k < 16:
            paket.append(("los_x050", _carp_karart(kareler[i], 0.50), et))
        elif k < 22:
            paket.append(("kar_x025", _carp_karart(kareler[i], 0.25), et))
        elif k < 27:
            paket.append(("sag_yan", _yan_carp(kareler[i], +1), et))
        else:
            paket.append(("sol_yan", _yan_carp(kareler[i], -1), et))
    for k, i in enumerate(sec_y):
        et = (0, -1, -1)
        if k < 8:
            paket.append(("yok_normal", kareler[i], et))
        else:
            paket.append(("yok_kar_x035", _carp_karart(kareler[i], 0.35), et))
    return paket


def fpga_model_yukle(ser, bin_yolu: Path):
    ok, msj, bilgi = sdm.agirlik_dogrula(bin_yolu)
    assert ok, f"Geçersiz model: {msj}"
    payload = bin_yolu.read_bytes()[8:-4]
    ser.temizle()
    ser.yaz(b"\x00")
    time.sleep(0.03)
    ser.temizle()
    ser.yaz(b"\x57\xA7" + payload)
    onay = ser.oku(8, sure_sn=1.0)
    assert len(onay) == 8 and onay[0] == 0xAA and onay[1] == 0x55, f"USB yükleme onayı yok: {bin_yolu.name}"
    ser.yaz(b"\x4E")  # YENİ yöntem
    time.sleep(0.03)
    return bilgi


def fpga_hil_calistir(ser, paket, q):
    """Tüm kareleri GERÇEK FİZİKSEL FPGA'ya gönderir, donanım kararını ve Python birebirliğini ölçer."""
    fpga_karar = {}
    py_eslesme = 0
    for idx, (_, kare, _) in enumerate(paket):
        # HIL: 256x160 (X: 287->32 ters, Y: 64..223)
        hil_k = kare[64:224, 32:288][:, ::-1]
        ser.temizle()
        ser.yaz(b"\x5A\xA5" + hil_k.tobytes())
        _ack = ser.oku(8, sure_sn=1.5)
        # sinir_agi ~65 us sürer; kare sonu paketi ondan önce çıkar -> 'T' (0x54) ile gerçek kararı al!
        time.sleep(0.003)
        ser.temizle()
        ser.yaz(b"\x54")
        p = ser.oku(8, sure_sn=0.8)
        if len(p) != 8 or p[0] != 0xAA or p[1] != 0x55:
            fpga_karar[idx] = (0, -1, -1)
            continue
        db = p[2]
        b = db & 1
        x = (((db >> 1) & 1) << 8) | p[3]
        y = p[4]
        res = (1, x, y) if b else (0, -1, -1)
        fpga_karar[idx] = res

        # Bit-birebir Python doğrulaması
        d = sim.yeni_durum()
        sim.kare_isle(kare, d)
        py_res = mh.karar_tamsayi(q, yeni.adaylari_sec(d["S"]))
        if res == py_res:
            py_eslesme += 1
    return fpga_karar, py_eslesme


def gorsel_kiyas_kaydet(paket, sonuclar, yol: Path):
    """8 temsili zorlu karede (normal, karanlık, yan ışık, kapalı/kaş/burun) 3 modelin
    GERÇEK FPGA kararlarını yan yana çizer."""
    sec = [1, 4, 10, 18, 24, 29, 34, 42]
    satirlar = []
    model_adlar = list(sonuclar.keys())
    for idx in sec:
        tur, kare, (durum, ex, ey) = paket[idx]
        sutunlar = []
        for m_ad in model_adlar:
            b, fx, fy = sonuclar[m_ad][idx]
            r = cv2.cvtColor(kare, cv2.COLOR_GRAY2BGR)
            cv2.rectangle(r, (ROI[0], ROI[1]), (ROI[2], ROI[3]), (0, 200, 255), 1)
            if durum == 1:
                cv2.circle(r, (ex, ey), 5, (0, 255, 0), 1)  # yeşil = gerçek etiket
            if b:
                # Doğruysa camgöbeği, yanlış yerse/yanlış alarmsa kırmızı!
                dogru = (durum == 1 and np.hypot(fx - ex, fy - ey) <= 15)
                renk = (255, 255, 0) if dogru else (0, 0, 255)
                cv2.circle(r, (fx, fy), 6, renk, 2)
                cv2.drawMarker(r, (fx, fy), renk, cv2.MARKER_CROSS, 10, 1)
                durum_y = f"({fx},{fy})"
            else:
                renk = (0, 255, 160) if durum == 0 else (0, 140, 255)
                durum_y = "YOK"
            cv2.rectangle(r, (0, 0), (320, 20), (15, 15, 15), -1)
            cv2.putText(r, f"{m_ad} | {tur} -> {durum_y}", (4, 14),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.38, renk, 1, cv2.LINE_AA)
            sutunlar.append(r)
        satirlar.append(np.hstack(sutunlar))
    tablo = np.vstack(satirlar)
    yol.parent.mkdir(parents=True, exist_ok=True)
    cv2.imencode(".png", tablo)[1].tofile(str(yol))
    print(f"Görsel gerçek-FPGA kıyas tablosu: {yol.relative_to(PROJE)}", flush=True)


def main():
    portlar = com_portlarini_listele()
    if not portlar:
        raise SystemExit("HATA: COM portu yok, Tang Nano 9K bağlı değil.")
    port = portlar[0]
    paket = test_paketi_hazirla()
    etiketler = {i: et for i, (_, _, et) in enumerate(paket)}
    modeller = [
        ("v5.1", ARSIV / "v5_1_eski.bin"),
        ("v5.2", ARSIV / "v5_2_gelismis.bin"),
        ("v6",   ARSIV / "v6_yeni.bin"),
    ]

    print(f"=== FİZİKSEL TANG NANO 9K FPGA HIL TESTİ ({port}, {len(paket)} kilitli zorlu kare) ===", flush=True)
    ser = SeriPort(port)
    tum_sonuc = {}
    try:
        for ad, yol in modeller:
            bilgi = fpga_model_yukle(ser, yol)
            q = sdm.bin_to_dict(yol)
            t0 = time.perf_counter()
            karar, eslesme = fpga_hil_calistir(ser, paket, q)
            sn = time.perf_counter() - t0
            tum_sonuc[ad] = karar
            say, hat, _ = olc.puanla(etiketler, karar)
            var = say["isabet"] + say["yakin"] + say["yanlis_yer"] + say["kacirma"]
            yok = say["yanlis_alarm"] + say["dogru_red"]
            p = lambda n, t: f"%{100 * n / t:5.1f}" if t else "   -  "
            med = f"{np.median(hat):4.1f}px" if hat else "  -   "
            print(f"  {ad:5s} (SHA={bilgi['sha256'][:8]}) | FPGA=Py: {eslesme}/{len(paket)} | "
                  f"isabet {p(say['isabet'], var)} | yakin {p(say['yakin'], var)} | "
                  f"yanlis {p(say['yanlis_yer'], var)} | kacir {p(say['kacirma'], var)} | "
                  f"y.alrm {p(say['yanlis_alarm'], yok)} | med {med}  ({sn:.1f}s)", flush=True)
        # Test bitince canlı kameraya dön
        ser.yaz(b"\x00")
    finally:
        ser.kapat()

    gorsel_kiyas_kaydet(paket, tum_sonuc, PROJE / "analiz" / "rontgen" / "fpga_3model_kiyas.png")


if __name__ == "__main__":
    main()
