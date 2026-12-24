"""
tools/ablasyon_sentezle.py
Tum 17 benzersiz ablasyon FPGA surumunu Gowin (gw_sh.exe) ile gercek Verilog'dan
sentezler, .fs bitstream'lerini fpga/v2_usb/ablasyon/bitstreams/ altina kaydeder ve
gercek LUT / ALU / FF / CLS / BSRAM / DSP / Fmax / Setup / Hold tablosunu
analiz/ablasyon/fpga_kaynaklar.csv dosyasina yazar.
"""
import csv
import os
import re
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

PROJE = Path(__file__).resolve().parent.parent
ABL = PROJE / "fpga" / "v2_usb" / "ablasyon"
BS_DIR = ABL / "bitstreams"
BS_DIR.mkdir(parents=True, exist_ok=True)
CIKTI = PROJE / "analiz" / "ablasyon"
CIKTI.mkdir(parents=True, exist_ok=True)
GW_SH = r"C:\Gowin\Gowin_V1.9.11.03_Education_x64\IDE\bin\gw_sh.exe"

# (kod, aciklama, SEKIL, SIMETRI, KOYULUK, KAFES, C_GAP, KAFES_W, W_BIT)
SURUMLER = [
    ("tam_sistem", "Tam Sistem (M3 / 16b / Dikdortgen / X=8 / W=44)", 0, 1, 1, 1,  8, 44, 16),
    # Deney 1: Modul ablasyonu
    ("m0_temel",   "M0: Temel Ag (ek filtresiz)",                    0, 0, 0, 0,  8, 44, 16),
    ("m1_simetri", "M1: + Simetri Korumasi",                         0, 1, 0, 0,  8, 44, 16),
    ("m2_koyuluk", "M2: + Bagil Koyuluk (X=8)",                      0, 1, 1, 0,  8, 44, 16),
    # Deney 2: Bit genisligi ablasyonu
    ("b12_bit",    "B12: 12-bit Agirlik & Gizli Katman",             0, 1, 1, 1,  8, 44, 12),
    ("b8_bit",     "B8: 8-bit Agirlik & Gizli Katman",               0, 1, 1, 1,  8, 44,  8),
    # Deney 3: Arama bolgesi (ROI) sekli ablasyonu
    ("s_kare",     "ROI Sekil: Kare (100x100)",                      1, 1, 1, 1,  8, 44, 16),
    ("s_baklava",  "ROI Sekil: Baklava (140x80)",                    2, 1, 1, 1,  8, 44, 16),
    ("s_yuvarlak", "ROI Sekil: Daire (Cap 104)",                     3, 1, 1, 1,  8, 44, 16),
    # Deney 4: Parametre optimizasyonu (C_GAP)
    ("x4",         "Parametre: Bagil Koyuluk X=4",                   0, 1, 1, 1,  4, 44, 16),
    ("x6",         "Parametre: Bagil Koyuluk X=6",                   0, 1, 1, 1,  6, 44, 16),
    ("x12",        "Parametre: Bagil Koyuluk X=12",                  0, 1, 1, 1, 12, 44, 16),
    ("x16",        "Parametre: Bagil Koyuluk X=16",                  0, 1, 1, 1, 16, 44, 16),
    # Deney 4: Parametre optimizasyonu (KAFES_W)
    ("w32",        "Parametre: Kose Kafesi W=32 px",                 0, 1, 1, 1,  8, 32, 16),
    ("w40",        "Parametre: Kose Kafesi W=40 px",                 0, 1, 1, 1,  8, 40, 16),
    ("w52",        "Parametre: Kose Kafesi W=52 px",                 0, 1, 1, 1,  8, 52, 16),
    ("w60",        "Parametre: Kose Kafesi W=60 px",                 0, 1, 1, 1,  8, 60, 16),
]


def rapor_oku():
    rpt = (ABL / "impl" / "pnr" / "eye_tracker_abl.rpt.txt").read_text(encoding="utf-8", errors="ignore")
    tr = (ABL / "impl" / "pnr" / "eye_tracker_abl_tr_content.html").read_text(encoding="utf-8", errors="ignore")

    def bul(pat, s, grp=1, default="0"):
        m = re.search(pat, s, re.S)
        return m.group(grp) if m else default

    logic = bul(r"Logic\s*\|\s*(\d+)/8640", rpt)
    lut = bul(r"\((\d+)\s*LUT,\s*(\d+)\s*ALU", rpt, 1)
    alu = bul(r"\((\d+)\s*LUT,\s*(\d+)\s*ALU", rpt, 2)
    reg = bul(r"Register\s*\|\s*(\d+)/6693", rpt)
    cls = bul(r"CLS\s*\|\s*(\d+)/4320", rpt)
    bsram = bul(r"BSRAM\s*\|\s*(\d+)/26", rpt)
    dsp = bul(r"DSP\s*\|\s*(\d+)/10", rpt)

    fmax = bul(r"clk_pix</td>\s*<td>25\.200\(MHz\)</td>\s*<td[^>]*>([\d.]+)\(MHz\)", tr)
    viols = re.findall(r"Violated Endpoints</td>\s*<td[^>]*>(\d+)</td>", tr)
    setup_v = viols[0] if len(viols) > 0 else "?"
    hold_v = viols[1] if len(viols) > 1 else "?"
    return dict(logic=logic, lut=lut, alu=alu, reg=reg, cls=cls, bsram=bsram, dsp=dsp,
                fmax=fmax, setup_viol=setup_v, hold_viol=hold_v)


def main():
    filtre = set(sys.argv[1:]) if len(sys.argv) > 1 else None
    csv_yol = CIKTI / "fpga_kaynaklar.csv"
    mevcut = {}
    if csv_yol.exists():
        with open(csv_yol, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                mevcut[row["kod"]] = row

    t_top = time.perf_counter()
    for idx, (kod, acik, sek, sim_v, koy, kaf, cg, kw, wb) in enumerate(SURUMLER, 1):
        if filtre and kod not in filtre:
            continue
        fs_hedef = BS_DIR / f"{kod}.fs"
        if fs_hedef.exists() and kod in mevcut and not filtre:
            print(f"[{idx:2d}/17] ATLANDI (zaten var): {kod}", flush=True)
            continue

        # abl_param.vh dosyasini yaz
        (ABL / "abl_param.vh").write_text(
            f"`define ABL_SEKIL   {sek}\n"
            f"`define ABL_SIMETRI {sim_v}\n"
            f"`define ABL_KOYULUK {koy}\n"
            f"`define ABL_KAFES   {kaf}\n"
            f"`define ABL_C_GAP   {cg}\n"
            f"`define ABL_KAFES_W {kw}\n"
            f"`define ABL_W_BIT   {wb}\n",
            encoding="utf-8"
        )
        t0 = time.perf_counter()
        print(f"[{idx:2d}/17] Sentezleniyor: {kod:12s} ({acik}) ...", flush=True)
        stratejiler = [
            ("", ""),
            ("set_option -place_option 1\n", "place_opt=1"),
            ("set_option -route_option 1\n", "route_opt=1"),
            ("set_option -place_option 2\n", "place_opt=2"),
            ("set_option -place_option 1\nset_option -route_option 1\n", "place1+route1"),
        ]
        en_iyi = None
        for ek_tcl, s_ad in stratejiler:
            tcl_yol = ABL / "build_abl.tcl"
            tcl_yol.write_text(
                "open_project fpga/v2_usb/ablasyon/eye_tracker_abl.gprj\n"
                "set_option -top_module top_ablasyon\n"
                "set_option -verilog_std sysv2017\n"
                "set_option -include_path {fpga/v2_usb/ablasyon}\n"
                f"{ek_tcl}"
                "run all\n",
                encoding="utf-8"
            )
            try:
                res = subprocess.run([GW_SH, "fpga/v2_usb/ablasyon/build_abl.tcl"],
                                     cwd=str(PROJE), capture_output=True, text=True, timeout=180)
            except subprocess.TimeoutExpired:
                print(f"  [ZAMAN ASIMI 180s {s_ad or 'varsayilan'}] sonraki strateji deneniyor...", flush=True)
                subprocess.run(["taskkill", "/F", "/IM", "gw_pnr.exe"], capture_output=True)
                subprocess.run(["taskkill", "/F", "/IM", "gw_syn.exe"], capture_output=True)
                subprocess.run(["taskkill", "/F", "/IM", "gw_sh.exe"], capture_output=True)
                continue
            if res.returncode != 0:
                print(f"  HATA ({kod} {s_ad}):\n{res.stdout[-500:]}\n{res.stderr[-300:]}", flush=True)
                continue
            r_den = rapor_oku()
            sv = int(r_den["setup_viol"]) if str(r_den["setup_viol"]).isdigit() else 999
            hv = int(r_den["hold_viol"]) if str(r_den["hold_viol"]).isdigit() else 999
            if en_iyi is None or (sv, hv) < (en_iyi[0], en_iyi[1]):
                src_fs = ABL / "impl" / "pnr" / "eye_tracker_abl.fs"
                if fs_hedef.exists():
                    os.chmod(fs_hedef, stat.S_IWRITE)
                    fs_hedef.unlink()
                shutil.copyfile(src_fs, fs_hedef)
                en_iyi = (sv, hv, r_den, s_ad)
            if sv == 0 and hv == 0:
                break
            print(f"  [Tekrar {s_ad or 'varsayilan'}: Fmax={r_den['fmax']} SetupViol={sv}] temiz zamanlama araniyor...", flush=True)

        dt = time.perf_counter() - t0
        if en_iyi is None:
            print(f"  BASARISIZ ({kod}, {dt:.1f}s)", flush=True)
            sys.exit(1)
        r = en_iyi[2]
        r.update(kod=kod, aciklama=acik, sekil=sek, simetri=sim_v, koyuluk=koy,
                 kafes=kaf, c_gap=cg, kafes_w=kw, w_bit=wb, sure_sn=f"{dt:.1f}")
        mevcut[kod] = r
        print(
            f"  OK ({dt:.1f}s): Logic={r['logic']}/8640 (LUT={r['lut']}, ALU={r['alu']}), "
            f"FF={r['reg']}, CLS={r['cls']}/4320, BSRAM={r['bsram']}/26, DSP={r['dsp']}/10, "
            f"Fmax={r['fmax']} MHz, SetupViol={r['setup_viol']}, HoldViol={r['hold_viol']}",
            flush=True
        )

        # Her surumden sonra CSV'yi guvenle kaydet
        alanlar = ["kod", "aciklama", "w_bit", "sekil", "simetri", "koyuluk", "kafes", "c_gap", "kafes_w",
                   "logic", "lut", "alu", "reg", "cls", "bsram", "dsp", "fmax", "setup_viol", "hold_viol", "sure_sn"]
        with open(csv_yol, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=alanlar)
            w.writeheader()
            for s in SURUMLER:
                if s[0] in mevcut:
                    w.writerow({k: mevcut[s[0]].get(k, "") for k in alanlar})

    print(f"\nTAMAM! Toplam sure: {time.perf_counter() - t_top:.1f}s | Tablo: {csv_yol}", flush=True)


if __name__ == "__main__":
    main()
