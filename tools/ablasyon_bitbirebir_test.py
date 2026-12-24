"""
tools/ablasyon_bitbirebir_test.py
Fiziksel Tang Nano 9K FPGA'da USB agirlik yuklemesinin (0x57 0xA7 + 520 bayt,
129. kelime KAYDIR1 dahil!) %100 BIT-BIREBIR dogru yazildigini ve
16-bit, 12-bit, 8-bit donanim kararlarinin Python tamsayi modeliyle
%100 (20/20) birebir uyustugunu dogrular.
"""
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ablasyon_hil_dogrula as hd  # noqa: E402
import ablasyon_test as at         # noqa: E402
import egit_v6_1 as ev             # noqa: E402
import eski_yontem_sim as sim      # noqa: E402
import model_hazirla as mh         # noqa: E402
import sd_model_yukle as sdm       # noqa: E402

PROJE = Path(__file__).resolve().parent.parent
BS_DIR = PROJE / "fpga" / "v2_usb" / "ablasyon" / "bitstreams"
ARSIV = PROJE / "analiz" / "model" / "arsiv"


def tamsayi_z_wbit(q: dict, fv: np.ndarray, w_bit: int) -> int:
    """sinir_agi_abl.v'nin W_BIT=16/12/8 icin birebir tamsayi karsiligi."""
    h_max = (1 << (w_bit - 1)) - 1
    k1 = int(q["KAYDIR1"])
    x = np.asarray(fv, dtype=np.int64)
    a1 = q["W1"].astype(np.int64) @ x + q["B1"].astype(np.int64)
    h = np.clip(np.maximum(a1, 0) >> k1, 0, h_max)
    z = int(q["W2"].astype(np.int64) @ h + int(q["B2"]))
    return z


def karar_py_wbit(kare320: np.ndarray, q: dict, w_bit: int, durum: dict):
    """pupil_detector_v2 + aday_secici_v2 + sinir_agi_abl(W_BIT) birebir Python."""
    sim.kare_isle(kare320, durum)
    slots = ev.aday_secici_v2_py(durum["S"])
    if not slots:
        return 0, 0, 0
    ort = ev.kafes_bayraklari(slots)
    kafes_var = any(ort)
    adaylar = []
    for sira, (p_v, x_v, y_v, f_v) in enumerate(slots):
        ham = mh.ham_oz(f_v)
        fv = mh.ozellikler_ham(ham, int(f_v[9]))
        z = tamsayi_z_wbit(q, fv, w_bit)
        adaylar.append((z, p_v, -sira, x_v, y_v, int(f_v[0]), ort[sira]))
    if kafes_var:
        havuz = [a for a in adaylar if a[0] >= 0 and a[6]]
    else:
        havuz = [a for a in adaylar if a[0] >= 0]
    if not havuz:
        return 0, 0, 0
    min_c = min(a[5] for a in havuz)
    havuz = [a for a in havuz if a[5] <= min_c + 8]
    en_iyi = max(havuz, key=lambda a: (a[0], a[1], a[2]))
    return 1, int(en_iyi[3]), int(en_iyi[4])


def main():
    kareler = hd.test_karelerini_yukle()
    hedefler = [
        ("tam_sistem", "v6_1_kose",     16),
        ("b12_bit",    "v6_1_kose_b12", 12),
        ("b8_bit",     "v6_1_kose_b8",   8),
    ]
    tum_ok = True
    for fs_kod, model_ad, w_bit in hedefler:
        fs_yol = BS_DIR / f"{fs_kod}.fs"
        bin_yol = ARSIV / f"{model_ad}.bin"
        q = sdm.bin_to_dict(bin_yol)
        q_bozuk = dict(q, KAYDIR1=0)

        print(f"\n=== BIT-BIREBIR TEST: {fs_kod} ({w_bit}-bit, {model_ad}.bin, KAYDIR1={q['KAYDIR1']}) ===")
        at.fpga_yukle(fs_yol)
        ser, port = hd.port_ac()
        try:
            ser.yaz(b"\x00")
            time.sleep(0.05)
            ser.temizle()
            ham = bin_yol.read_bytes()
            ser.yaz(b"\x57\xA7" + ham[8:8 + 520])
            ack = ser.oku(8, sure_sn=1.5)
            if len(ack) != 8 or ack[0] != 0xAA or ack[1] != 0x55:
                raise RuntimeError(f"Agirlik ACK hatasi: {ack!r}")
            ser.yaz(b"\x4E")
            time.sleep(0.05)

            eslesme = 0
            eslesme_bozuk = 0
            durum_ok = sim.yeni_durum()
            durum_bz = sim.yeni_durum()
            for idx, (ad_k, im320) in enumerate(kareler, 1):
                fb, fx, fy = hd.hil_kare_sor(ser, im320)
                pb, px, py = karar_py_wbit(im320, q, w_bit, durum_ok)
                bb, bx, by = karar_py_wbit(im320, q_bozuk, w_bit, durum_bz)
                ayni = (fb == pb) and (fb == 0 or (fx == px and fy == py))
                ayni_b = (fb == bb) and (fb == 0 or (fx == bx and fy == by))
                if ayni:
                    eslesme += 1
                else:
                    print(f"  FARK #{idx:02d} ({ad_k}): FPGA=({fb},{fx},{fy}) vs PY=({pb},{px},{py})")
                if ayni_b:
                    eslesme_bozuk += 1
            ser.yaz(b"\x00")
        finally:
            ser.kapat()

        print(
            f"  SONUC ({fs_kod}): FPGA == Python(KAYDIR1={q['KAYDIR1']}): {eslesme}/{len(kareler)} "
            f"| (eski bozuk KAYDIR1=0 ile uyum: {eslesme_bozuk}/{len(kareler)})"
        )
        if eslesme != len(kareler):
            tum_ok = False

    if tum_ok:
        print("\n>>> 100% BIT-BIREBIR DOGRULANDI (16-bit, 12-bit, 8-bit) — SIFIR HATA! <<<")
    else:
        print("\n>>> HATA: BIT-BIREBIR UYUSMAZLIK VAR! <<<")
        sys.exit(1)


if __name__ == "__main__":
    main()
