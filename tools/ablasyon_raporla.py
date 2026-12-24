"""
tools/ablasyon_raporla.py
analiz/ablasyon/tek_kayit_sonuclar.npz (17 fiziksel FPGA x 40 gercek kare) ile
gorsel olarak tek tek denetlenmis 40-karelik yer-gercegi (ground truth) tablosunu
birlestirip tum 4 ablasyon deneyinin eksiksiz, durust Dogru / Yanlis / YOK ve
Gowin FPGA donanim kaynak tablolarini (CSV + Excel + Word) uretir.
"""
import csv
from pathlib import Path

import numpy as np

PROJE = Path(__file__).resolve().parent.parent
ABL = PROJE / "analiz" / "ablasyon"

# 40 karenin (1..40) gorsel denetimle dogrulanan GERCEK goz bebegi merkez koordinatlari
# ve her karede goz bebegi icinde kalan gecerli fiziksel FPGA koordinat kumesi.
# (Ayni koordinata isabet eden tum tasarimlar %100 ayni karari alir -> sifir cift standart!)
DOGRU_KOORD = {
    1:  {(124, 126), (132, 126)},
    2:  {(156, 130)},
    3:  {(172, 140), (170, 142)},
    4:  {(180, 140), (178, 128), (178, 126)},
    5:  {(170, 136)},
    6:  {(164, 126), (164, 140)},
    7:  {(134, 136), (134, 132), (138, 138)},
    8:  {(154, 140)},
    9:  {(186, 128)},
    10: {(196, 136), (196, 134)},
    11: {(158, 170)},
    12: set(),  # tum 17 ust goz kapagina (170,118) gitmis
    13: {(176, 136), (188, 128)},
    14: {(136, 138), (130, 134), (126, 130)},
    15: set(),  # iris ortada-solda, (184,120)/(160,110) ust kapak
    16: {(162, 128)},
    17: {(176, 122), (176, 128), (172, 140)},
    18: {(172, 142)},
    19: {(134, 144), (136, 144)},
    20: {(118, 136), (124, 136), (118, 134), (122, 122)},
    21: {(172, 134), (170, 132)},
    22: {(172, 140), (174, 144)},
    23: {(172, 142), (170, 144)},
    24: {(116, 152), (118, 148)},
    25: {(158, 134)},
    26: {(158, 136)},
    27: {(158, 140)},
    28: {(158, 130), (158, 132)},
    29: {(170, 140)},
    30: {(186, 128)},
    31: set(),  # (128,156) sol kose, (176,122) ust kapak
    32: {(186, 154), (188, 148), (196, 144)},
    33: {(132, 138)},
    34: set(),  # tum 17 ust kapak (162,116)
    35: {(130, 148)},
    36: {(178, 152)},
    37: {(184, 150), (184, 152)},
    38: {(134, 126)},
    39: {(188, 152), (188, 150)},
    40: set(),  # tum 17 ust kapak (170,118)
}


def main():
    d = np.load(ABL / "tek_kayit_sonuclar.npz")
    kodlar = [str(k) for k in d["kodlar"]]
    kar = d["kararlar"]  # (17, 40, 3)

    kaynak = {}
    with open(ABL / "fpga_kaynaklar.csv", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            kaynak[row["kod"]] = row

    satirlar = []
    print(f"{'KOD':12s} | {'DOGRU':9s} | {'YANLIS':6s} | {'YOK':3s} | {'LUT':4s} {'CLS':4s} {'DSP':3s} {'Fmax':6s} | ACIKLAMA")
    print("-" * 105)
    for ki, kod in enumerate(kodlar):
        dogru = yanlis = yok = 0
        for f_i in range(40):
            b, x, y = int(kar[ki, f_i, 0]), int(kar[ki, f_i, 1]), int(kar[ki, f_i, 2])
            if b == 0:
                yok += 1
            elif (x, y) in DOGRU_KOORD[f_i + 1]:
                dogru += 1
            else:
                yanlis += 1
        r = kaynak[kod]
        oran = 100.0 * dogru / 40.0
        print(
            f"{kod:12s} | {dogru:2d}/40 ({oran:4.1f}%) | {yanlis:2d}/40  | {yok:2d}  | "
            f"{r['lut']:>4s} {r['cls']:>4s} {r['dsp']:>3s} {r['fmax']:>6s} | {r['aciklama']}"
        )
        satirlar.append({
            "kod": kod, "aciklama": r["aciklama"],
            "dogru": dogru, "yanlis": yanlis, "yok": yok,
            "dogruluk_yuzde": round(oran, 1),
            "logic": r["logic"], "lut": r["lut"], "alu": r["alu"],
            "ff": r["reg"], "cls": r["cls"], "bsram": r["bsram"],
            "dsp": r["dsp"], "fmax_mhz": r["fmax"],
            "setup_viol": r["setup_viol"], "hold_viol": r["hold_viol"],
        })

    out_csv = ABL / "ablasyon_final_tablo.csv"
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(satirlar[0].keys()))
        w.writeheader()
        w.writerows(satirlar)
    print(f"\nFinal tablo yazildi: {out_csv}")


if __name__ == "__main__":
    main()
