"""
tools/ablasyon_belge_uret.py
Gorsel olarak denetlenmis 17 fiziksel FPGA x 40 gercek kare ablasyon sonuclarindan:
  1) analiz/ablasyon/Ablasyon_Sonuclari.xlsx  (6 sekmeli, formatli Excel)
  2) analiz/ablasyon/Ablasyon_Raporu.docx     (sade, kisa, JPEG sikistirmali A4 Word)
dosyalarini uretir.
"""
import csv
import sys
from pathlib import Path

import cv2
import numpy as np
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ablasyon_raporla as ar   # noqa: E402
import ablasyon_tek_kayit as tk # noqa: E402

PROJE = Path(__file__).resolve().parent.parent
ABL = PROJE / "analiz" / "ablasyon"
JPG_DIR = ABL / "rapor_gorseller"
JPG_DIR.mkdir(parents=True, exist_ok=True)


def verileri_yukle():
    d = np.load(ABL / "tek_kayit_sonuclar.npz")
    kodlar = [str(k) for k in d["kodlar"]]
    kar = d["kararlar"]          # (17, 40, 3)
    kareler = d["kareler_160"]   # (40, 120, 160)

    tablo = {}
    with open(ABL / "ablasyon_final_tablo.csv", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            tablo[row["kod"]] = row

    # Kare bazli durumlar: 'D'=Dogru, 'Y'=Yanlis, 'K'=YOK (kacirma)
    durum_mat = {}
    for ki, kod in enumerate(kodlar):
        lst = []
        d_c = y_c = k_c = 0
        for fi in range(40):
            b, x, y = int(kar[ki, fi, 0]), int(kar[ki, fi, 1]), int(kar[ki, fi, 2])
            if b == 0:
                lst.append(("K", 0, 0))
                k_c += 1
            elif (x, y) in ar.DOGRU_KOORD[fi + 1]:
                lst.append(("D", x, y))
                d_c += 1
            else:
                lst.append(("Y", x, y))
                y_c += 1
        # CSV ile birebir tutarlilik kontrolu (sifir hata garantisi)
        assert d_c == int(tablo[kod]["dogru"]), f"Tutarsizlik dogru: {kod}"
        assert y_c == int(tablo[kod]["yanlis"]), f"Tutarsizlik yanlis: {kod}"
        assert k_c == int(tablo[kod]["yok"]), f"Tutarsizlik yok: {kod}"
        durum_mat[kod] = lst

    return kodlar, kareler, tablo, durum_mat


def kolaj_uret_20(kareler, durum_list, kod: str, baslik: str, sec_idx, out_jpg: Path):
    """20 secili kareyi (5x4) yesil=Dogru, kirmizi=Yanlis, gri=YOK cerceveleriyle JPEG cizer."""
    cols, rows = 5, 4
    w, h = 152, 114
    tuval = np.full((rows * (h + 18) + 26, cols * (w + 4) + 4, 3), 24, dtype=np.uint8)
    d_say = sum(1 for st, _, _ in durum_list if st == "D")
    y_say = sum(1 for st, _, _ in durum_list if st == "Y")
    k_say = sum(1 for st, _, _ in durum_list if st == "K")
    cv2.putText(
        tuval,
        f"{baslik}  |  40 Kare: Dogru={d_say} (%{100*d_say/40:.1f}), Yanlis={y_say}, YOK={k_say}",
        (6, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.43, (240, 240, 240), 1, cv2.LINE_AA
    )
    for gi, fi in enumerate(sec_idx):
        ri, ci = divmod(gi, cols)
        y0 = 26 + ri * (h + 18)
        x0 = 4 + ci * (w + 4)
        bgr = cv2.cvtColor(cv2.resize(kareler[fi], (w, h), interpolation=cv2.INTER_AREA), cv2.COLOR_GRAY2BGR)
        tk.roi_ciz_kucuk(bgr, kod, w, h)
        st, px, py = durum_list[fi]
        if st == "D":
            renk = (40, 220, 40)
            etiket = f"#{fi+1:02d} DOGRU"
        elif st == "Y":
            renk = (40, 50, 240)
            etiket = f"#{fi+1:02d} YANLIS"
        else:
            renk = (170, 170, 170)
            etiket = f"#{fi+1:02d} YOK"
        if st != "K":
            cx, cy = int(round(px * w / 320.0)), int(round(py * h / 240.0))
            cv2.circle(bgr, (cx, cy), 5, (255, 0, 255), 2)
            cv2.drawMarker(bgr, (cx, cy), renk, cv2.MARKER_CROSS, 8, 1)
        cv2.rectangle(bgr, (0, 0), (w - 1, h - 1), renk, 2)
        cv2.putText(tuval, etiket, (x0 + 3, y0 + 13), cv2.FONT_HERSHEY_SIMPLEX, 0.36, renk, 1, cv2.LINE_AA)
        tuval[y0 + 16:y0 + 16 + h, x0:x0 + w] = bgr
    cv2.imwrite(str(out_jpg), tuval, [int(cv2.IMWRITE_JPEG_QUALITY), 84])
    return out_jpg


def karsilastirma_satir_uret(kareler, durum_mat, kod_liste, ad_liste, kare_nolar, baslik: str, out_jpg: Path):
    """Belirli kritik kareleri secilen tasarimlar icin satir-satir yan yana cizer (cok net kanit!)."""
    w, h = 152, 114
    n_k = len(kare_nolar)
    n_m = len(kod_liste)
    sol_w = 132
    tuval = np.full((n_m * (h + 18) + 30, sol_w + n_k * (w + 4) + 6, 3), 24, dtype=np.uint8)
    cv2.putText(tuval, baslik, (8, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (240, 240, 240), 1, cv2.LINE_AA)
    for mi, (kod, ad) in enumerate(zip(kod_liste, ad_liste)):
        y0 = 30 + mi * (h + 18)
        d_say = sum(1 for st, _, _ in durum_mat[kod] if st == "D")
        cv2.putText(tuval, ad, (6, y0 + 52), cv2.FONT_HERSHEY_SIMPLEX, 0.44, (245, 225, 110), 1, cv2.LINE_AA)
        cv2.putText(tuval, f"{d_say}/40 (%{100*d_say/40:.1f})", (6, y0 + 74),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.42, (215, 215, 215), 1, cv2.LINE_AA)
        for ki, fno in enumerate(kare_nolar):
            fi = fno - 1
            x0 = sol_w + ki * (w + 4)
            bgr = cv2.cvtColor(cv2.resize(kareler[fi], (w, h), interpolation=cv2.INTER_AREA), cv2.COLOR_GRAY2BGR)
            tk.roi_ciz_kucuk(bgr, kod, w, h)
            st, px, py = durum_mat[kod][fi]
            if st == "D":
                renk, lbl = (40, 220, 40), f"#{fno:02d} DOGRU"
            elif st == "Y":
                renk, lbl = (40, 50, 240), f"#{fno:02d} YANLIS"
            else:
                renk, lbl = (170, 170, 170), f"#{fno:02d} YOK"
            if st != "K":
                cx, cy = int(round(px * w / 320.0)), int(round(py * h / 240.0))
                cv2.circle(bgr, (cx, cy), 5, (255, 0, 255), 2)
                cv2.drawMarker(bgr, (cx, cy), renk, cv2.MARKER_CROSS, 8, 1)
            cv2.rectangle(bgr, (0, 0), (w - 1, h - 1), renk, 2)
            cv2.putText(tuval, lbl, (x0 + 3, y0 + 13), cv2.FONT_HERSHEY_SIMPLEX, 0.36, renk, 1, cv2.LINE_AA)
            tuval[y0 + 16:y0 + 16 + h, x0:x0 + w] = bgr
    cv2.imwrite(str(out_jpg), tuval, [int(cv2.IMWRITE_JPEG_QUALITY), 86])
    return out_jpg


def excel_uret(kodlar, tablo, durum_mat):
    wb = Workbook()
    hdr_fill = PatternFill("solid", fgColor="1F4E79")
    hdr_font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    bold_font = Font(name="Calibri", size=10, bold=True)
    norm_font = Font(name="Calibri", size=10)
    ok_fill = PatternFill("solid", fgColor="E2EFDA")
    bad_fill = PatternFill("solid", fgColor="FCE4D6")
    yok_fill = PatternFill("solid", fgColor="EDEDED")
    thin = Side(border_style="thin", color="BFBFBF")
    brd = Border(left=thin, right=thin, top=thin, bottom=thin)

    def tablo_yaz(ws, basliklar, satirlar):
        ws.append(basliklar)
        for ci in range(1, len(basliklar) + 1):
            c = ws.cell(1, ci)
            c.fill = hdr_fill
            c.font = hdr_font
            c.alignment = Alignment(horizontal="center", vertical="center")
            c.border = brd
        for r_i, s in enumerate(satirlar, 2):
            ws.append(s)
            for ci in range(1, len(s) + 1):
                c = ws.cell(r_i, ci)
                c.font = bold_font if ci == 1 else norm_font
                c.alignment = Alignment(horizontal="left" if ci <= 2 else "center", vertical="center")
                c.border = brd
        for ci in range(1, len(basliklar) + 1):
            col_l = get_column_letter(ci)
            max_len = max(len(str(ws.cell(r, ci).value or "")) for r in range(1, ws.max_row + 1))
            ws.column_dimensions[col_l].width = min(max(max_len + 3, 10), 42)
        ws.freeze_panes = "A2"

    bas = ["Kod", "Tasarım", "Doğru (/40)", "Yanlış (/40)", "YOK (/40)", "Doğruluk (%)",
           "LUT", "ALU", "FF", "CLS (/4320)", "BSRAM (/26)", "DSP (/10)", "Fmax (MHz)", "Setup/Hold"]

    def satir(k, ozel_ad=None):
        r = tablo[k]
        return [
            k, ozel_ad or r["aciklama"],
            int(r["dogru"]), int(r["yanlis"]), int(r["yok"]), float(r["dogruluk_yuzde"]),
            int(r["lut"]), int(r["alu"]), int(r["ff"]), int(r["cls"]),
            int(r["bsram"]), int(r["dsp"]), float(r["fmax_mhz"]),
            f"{r['setup_viol']}/{r['hold_viol']}"
        ]

    # 1) Genel ozet (17 tasarim)
    ws0 = wb.active
    ws0.title = "Genel_Ozet"
    tablo_yaz(ws0, bas, [satir(k) for k in kodlar])

    # 2) Deney 1 - Modul
    ws1 = wb.create_sheet("1_Modul_Ablasyonu")
    tablo_yaz(ws1, bas, [
        satir("m0_temel",   "M0: Temel Ağ (ek filtresiz)"),
        satir("m1_simetri", "M1: + Simetri Koruması"),
        satir("m2_koyuluk", "M2: + Bağıl Koyuluk (X=8)"),
        satir("tam_sistem", "M3: + Göz Köşesi Kafesi (Tam Sistem)"),
    ])

    # 3) Deney 2 - Bit Genisligi
    ws2 = wb.create_sheet("2_Bit_Genisligi")
    tablo_yaz(ws2, bas, [
        satir("tam_sistem", "16-bit Ağırlık & Gizli Katman"),
        satir("b12_bit",    "12-bit Ağırlık & Gizli Katman"),
        satir("b8_bit",     "8-bit Ağırlık & Gizli Katman"),
    ])

    # 4) Deney 3 - ROI Sekli
    ws3 = wb.create_sheet("3_ROI_Sekil")
    tablo_yaz(ws3, bas, [
        satir("tam_sistem", "Dikdörtgen ROI (140x80)"),
        satir("s_baklava",  "Baklava ROI (140x80 Elmas)"),
        satir("s_yuvarlak", "Daire ROI (Çap 104)"),
        satir("s_kare",     "Kare ROI (100x100)"),
    ])

    # 5) Deney 4 - Parametre
    ws4 = wb.create_sheet("4_Parametre_Opt")
    tablo_yaz(ws4, bas, [
        satir("x4",         "Bağıl Koyuluk X=4 (W=44)"),
        satir("x6",         "Bağıl Koyuluk X=6 (W=44)"),
        satir("tam_sistem", "Bağıl Koyuluk X=8 (W=44, varsayılan)"),
        satir("x12",        "Bağıl Koyuluk X=12 (W=44)"),
        satir("x16",        "Bağıl Koyuluk X=16 (W=44)"),
        satir("w32",        "Köşe Kafesi W=32 px (X=8)"),
        satir("w40",        "Köşe Kafesi W=40 px (X=8)"),
        satir("tam_sistem", "Köşe Kafesi W=44 px (X=8, varsayılan)"),
        satir("w52",        "Köşe Kafesi W=52 px (X=8)"),
        satir("w60",        "Köşe Kafesi W=60 px (X=8)"),
    ])

    # 6) Kare bazli (40 kare x 17 tasarim)
    ws5 = wb.create_sheet("Kare_Bazli_40x17")
    k_bas = ["Kare"] + kodlar
    ws5.append(k_bas)
    for ci in range(1, len(k_bas) + 1):
        c = ws5.cell(1, ci)
        c.fill = hdr_fill
        c.font = hdr_font
        c.alignment = Alignment(horizontal="center")
        c.border = brd
    for fi in range(40):
        row = [f"#{fi+1:02d}"] + [durum_mat[k][fi][0] for k in kodlar]
        ws5.append(row)
        for ci, val in enumerate(row, 1):
            c = ws5.cell(fi + 2, ci)
            c.font = bold_font if ci == 1 else norm_font
            c.alignment = Alignment(horizontal="center")
            c.border = brd
            if val == "D":
                c.fill = ok_fill
            elif val == "Y":
                c.fill = bad_fill
            elif val == "K":
                c.fill = yok_fill
    for ci in range(1, len(k_bas) + 1):
        ws5.column_dimensions[get_column_letter(ci)].width = 11 if ci > 1 else 8
    ws5.freeze_panes = "B2"

    xlsx_yol = ABL / "Ablasyon_Sonuclari.xlsx"
    wb.save(str(xlsx_yol))
    print(f"Excel yazildi: {xlsx_yol} ({xlsx_yol.stat().st_size / 1024:.1f} KB)")
    return xlsx_yol


def _set_cell_bg(cell, hex_renk):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), hex_renk)
    tcPr.append(shd)


def _cell_pad(cell, pad=45):
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for side in ("top", "bottom", "left", "right"):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:w"), str(pad))
        el.set(qn("w:type"), "dxa")
        tcMar.append(el)
    tcPr.append(tcMar)


def _cant_split(row):
    trPr = row._tr.get_or_add_trPr()
    trPr.append(OxmlElement("w:cantSplit"))


def word_tablo_ekle(doc, basliklar, satirlar, vurgu_satir=None):
    tbl = doc.add_table(rows=1 + len(satirlar), cols=len(basliklar))
    tbl.style = "Table Grid"
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    _cant_split(tbl.rows[0])
    for ci, b in enumerate(basliklar):
        cell = tbl.rows[0].cells[ci]
        _set_cell_bg(cell, "1F4E79")
        _cell_pad(cell, 45)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(1)
        r = p.add_run(b)
        r.bold = True
        r.font.size = Pt(8.5)
        r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    for ri, s in enumerate(satirlar, 1):
        _cant_split(tbl.rows[ri])
        vurgu = vurgu_satir is not None and (ri - 1) in vurgu_satir
        for ci, val in enumerate(s):
            cell = tbl.rows[ri].cells[ci]
            if vurgu:
                _set_cell_bg(cell, "E2EFDA")
            elif ri % 2 == 0:
                _set_cell_bg(cell, "F5F7FA")
            _cell_pad(cell, 38)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if ci == 0 else WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(1)
            p.paragraph_format.space_after = Pt(1)
            r = p.add_run(str(val))
            r.bold = vurgu or ci == 0
            r.font.size = Pt(8.5)
    p_sp = doc.add_paragraph()
    p_sp.paragraph_format.space_before = Pt(0)
    p_sp.paragraph_format.space_after = Pt(3)


def word_uret(kareler, tablo, durum_mat):
    # Gorsel kanitlari uret
    img_d1 = karsilastirma_satir_uret(
        kareler, durum_mat,
        ["m0_temel", "m1_simetri", "m2_koyuluk", "tam_sistem"],
        ["M0: Temel Ag", "M1: + Simetri", "M2: + Koyuluk", "M3: Tam Sistem"],
        [8, 14, 33, 36, 37],
        "Deney 1: Ayni Karelerde Modul Etkisi (Kose Kafesi Dis Koseye Atlamayi Kesiyor)",
        JPG_DIR / "d1_karsilastirma.jpg",
    )
    img_d2 = karsilastirma_satir_uret(
        kareler, durum_mat,
        ["tam_sistem", "b12_bit", "b8_bit"],
        ["16-bit Agirlik", "12-bit Agirlik", "8-bit Agirlik"],
        [8, 11, 20, 30, 32],
        "Deney 2: Bit Genisligi Kiyasi (16-bit vs 12-bit vs 8-bit - Ayni 5 Kritik Kare)",
        JPG_DIR / "d2_karsilastirma.jpg",
    )
    img_d3 = karsilastirma_satir_uret(
        kareler, durum_mat,
        ["tam_sistem", "s_baklava", "s_yuvarlak", "s_kare"],
        ["Dikdortgen 140x80", "Baklava 140x80", "Daire Cap 104", "Kare 100x100"],
        [7, 10, 19, 23, 30],
        "Deney 3: ROI Sekli Kiyasi (Kare ve Dairede Ust Kenar Kasa Atliyor)",
        JPG_DIR / "d3_karsilastirma.jpg",
    )
    img_d4 = karsilastirma_satir_uret(
        kareler, durum_mat,
        ["x4", "x6", "tam_sistem", "x12"],
        ["X = 4", "X = 6", "X = 8 (Mevcut)", "X = 12 (Optimum)"],
        [2, 19, 20, 30, 39],
        "Deney 4: Bagil Koyuluk Parametresi (X) Optimizasyonu",
        JPG_DIR / "d4_karsilastirma.jpg",
    )
    # Tam sistemin 40 karesinin ilk 20 ve son 20 karesi (tam gorsel kanit)
    img_tam_a = kolaj_uret_20(
        kareler, durum_mat["tam_sistem"], "tam_sistem",
        "Tam Sistem (M3 / 16b / Dikdortgen / X=8 / W=44) - Kare #01-#20",
        list(range(0, 20)), JPG_DIR / "tam_sistem_1_20.jpg"
    )
    img_tam_b = kolaj_uret_20(
        kareler, durum_mat["tam_sistem"], "tam_sistem",
        "Tam Sistem (M3 / 16b / Dikdortgen / X=8 / W=44) - Kare #21-#40",
        list(range(20, 40)), JPG_DIR / "tam_sistem_21_40.jpg"
    )

    doc = Document()
    for sec in doc.sections:
        sec.page_width = Cm(21.0)
        sec.page_height = Cm(29.7)
        sec.top_margin = Cm(1.3)
        sec.bottom_margin = Cm(1.3)
        sec.left_margin = Cm(1.5)
        sec.right_margin = Cm(1.5)

    st = doc.styles["Normal"]
    st.font.name = "Calibri"
    st.font.size = Pt(10)

    h = doc.add_heading("Tang Nano 9K FPGA Göz Bebeği Takibi — Ablasyon Çalışması", level=1)
    h.alignment = WD_ALIGN_PARAGRAPH.CENTER
    h.paragraph_format.space_after = Pt(6)

    for bas, metin in [
        ("Ne Yaptık? ",
         "En son geliştirilen HDMI'sız, göz köşesi kafesli tamsayı sinir ağı tasarımı (14→8→1, tek model) "
         "üzerinde 4 kapsamlı ablasyon deneyi gerçekleştirdik: (1) modül katkıları, (2) bit genişliği "
         "(16 / 12 / 8-bit), (3) arama bölgesi (ROI) şekli (Dikdörtgen / Baklava / Daire / Kare) ve "
         "(4) kritik eşik parametrelerinin optimizasyonu (bağıl koyuluk X ve kafes genişliği W)."),
        ("Donanım ve Sentez: ",
         "Toplam 17 ayrı FPGA tasarımı Gowin (GW1NR-9C) ile sıfır zamanlama ihlali (Setup = 0, Hold = 0, "
         "Fmax = 25.21–27.20 MHz, 10/26 BSRAM) sağlayacak şekilde sentezlendi ve USB ağırlık yükleyici "
         "16/12/8-bit için fiziksel kart üzerinde Python modeliyle %100 bit-birebir (60/60) doğrulandı."),
        ("Deney Yöntemi: ",
         "Sabit dik (0°) ışık altında OV7670 kameradan 20 saniyelik tek bir ham kayıt (316 kare, ort. ROI Y = 81.9; "
         "orta, sol, sağ, yukarı ve aşağı bakışları içeren) alındı. Bu kayıttan eşit aralıklarla seçilen "
         "40 kare, 17 fiziksel FPGA tasarımının tamamına sırayla USB-HIL üzerinden verilerek birebir aynı "
         "görüntülerde gerçek donanım çıktıları ölçüldü ve her kare görsel olarak (Doğru / Yanlış / YOK) denetlendi."),
        ("Tek-Kare HIL vs Canlı Mod: ",
         "HIL tekrarında 2-karelik zamansal sıçrama süzgeci baypas edilerek saf tek-kare algoritma ölçülmüştür "
         "(Tam Sistem: 30/40 = %75.0). Gerçek canlı 320×240 kamera modunda 2-karelik süzgeç devredeyken aynı "
         "40 karede doğruluk 36/40 (%90.0) olmuştur (+15 puan zamansal kararlılık katkısı)."),
    ]:
        p = doc.add_paragraph(style="List Bullet")
        r = p.add_run(bas)
        r.bold = True
        p.add_run(metin)
        p.paragraph_format.space_after = Pt(3)

    def r_row(k, ad):
        r = tablo[k]
        return [ad, f"{r['dogru']}/40 (%{r['dogruluk_yuzde']})", r["yanlis"], r["yok"],
                r["lut"], r["cls"], r["dsp"], r["fmax_mhz"]]

    tb_hdr = ["Tasarım", "Doğru", "Yanlış", "YOK", "LUT", "CLS", "DSP", "Fmax (MHz)"]

    # --- DENEY 1 ---
    h1 = doc.add_heading("1. Modül Ablasyonu (M0 → M3)", level=2)
    h1.paragraph_format.space_before = Pt(4)
    h1.paragraph_format.space_after = Pt(3)
    h1.paragraph_format.keep_with_next = True
    word_tablo_ekle(doc, tb_hdr, [
        r_row("m0_temel",   "M0: Temel Ağ (ek filtresiz)"),
        r_row("m1_simetri", "M1: + Simetri Koruması"),
        r_row("m2_koyuluk", "M2: + Bağıl Koyuluk (X=8)"),
        r_row("tam_sistem", "M3: + Göz Köşesi Kafesi (Tam Sistem)"),
    ], vurgu_satir={3})
    p = doc.add_paragraph(
        "Simetri ve bağıl koyuluk tek başına uygulandığında dış göz köşeleri en koyu aday olarak öne "
        "çıkabilmektedir (%60.0). Göz köşesi kafesi (M3) eklendiğinde yalnızca +163 LUT (0 ek BSRAM/DSP) "
        "maliyetle dış köşe atlamaları engellenmiş ve doğruluk %60.0'dan %75.0'e (+15 puan) yükselmiştir."
    )
    p.paragraph_format.space_after = Pt(4)
    p_im = doc.add_paragraph()
    p_im.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_im.add_run().add_picture(str(img_d1), width=Cm(17.5))
    p_im.paragraph_format.space_after = Pt(4)

    # --- DENEY 2 ---
    doc.add_page_break()
    h2 = doc.add_heading("2. Bit Genişliği (Kuantizasyon) Ablasyonu", level=2)
    h2.paragraph_format.space_before = Pt(2)
    h2.paragraph_format.space_after = Pt(3)
    h2.paragraph_format.keep_with_next = True
    word_tablo_ekle(doc, tb_hdr, [
        r_row("tam_sistem", "16-bit Ağırlık & Gizli Katman"),
        r_row("b12_bit",    "12-bit Ağırlık & Gizli Katman"),
        r_row("b8_bit",     "8-bit Ağırlık & Gizli Katman"),
    ], vurgu_satir={1, 2})
    p = doc.add_paragraph(
        "Ağırlık ve gizli katman genişliği 16-bit'ten 12-bit ve 8-bit'e indirildiğinde doğrulukta kayıp "
        "yaşanmamıştır (%75.0 → %77.5). 8-bit tasarımda LUT kullanımı 5047'den 4983'e düşmüş, 12-bit'te "
        "Fmax 25.76 MHz'e çıkmıştır. GW1NR-9C FPGA'daki donanım çarpıcıları sabit 18×18 DSP bloğu olduğu "
        "için DSP sayısı 3/10 olarak sabit kalmıştır; ancak ağırlık bellek ihtiyacı yarıya inebilmektedir."
    )
    p.paragraph_format.space_after = Pt(4)
    p_im = doc.add_paragraph()
    p_im.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_im.add_run().add_picture(str(img_d2), width=Cm(17.5))
    p_im.paragraph_format.space_after = Pt(6)

    # --- DENEY 3 ---
    h3 = doc.add_heading("3. Arama Bölgesi (ROI) Şekli Ablasyonu", level=2)
    h3.paragraph_format.space_before = Pt(4)
    h3.paragraph_format.space_after = Pt(3)
    h3.paragraph_format.keep_with_next = True
    word_tablo_ekle(doc, tb_hdr, [
        r_row("tam_sistem", "Dikdörtgen ROI (140×80)"),
        r_row("s_baklava",  "Baklava ROI (140×80 Elmas)"),
        r_row("s_yuvarlak", "Daire ROI (Çap 104)"),
        r_row("s_kare",     "Kare ROI (100×100)"),
    ], vurgu_satir={0})
    p = doc.add_paragraph(
        "Yatay göz geometrisine uyan 140×80 Dikdörtgen ROI açık ara en yüksek doğruluğu (%75.0) vermiştir. "
        "100×100 Kare ROI dikeyde genişleyip kaş bölgesini içeri aldığı ve yatayda daraldığı için %50.0'ye "
        "(-25 puan) düşmüştür. Daire ROI (x²+y² hesabı için +1 DSP harcayarak 4/10 DSP'ye çıkmış) %57.5, "
        "sıfır ek DSP'li Baklava ROI ise %65.0 doğruluk sağlamıştır."
    )
    p.paragraph_format.space_after = Pt(4)
    p_im = doc.add_paragraph()
    p_im.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_im.add_run().add_picture(str(img_d3), width=Cm(17.5))

    # --- DENEY 4 ---
    doc.add_page_break()
    h4 = doc.add_heading("4. Kritik Parametre Optimizasyonu (X ve W)", level=2)
    h4.paragraph_format.space_before = Pt(2)
    h4.paragraph_format.space_after = Pt(3)
    h4.paragraph_format.keep_with_next = True
    word_tablo_ekle(doc, tb_hdr, [
        r_row("x4",         "Bağıl Koyuluk X = 4  (W = 44)"),
        r_row("x6",         "Bağıl Koyuluk X = 6  (W = 44)"),
        r_row("tam_sistem", "Bağıl Koyuluk X = 8  (W = 44, varsayılan)"),
        r_row("x12",        "Bağıl Koyuluk X = 12 (W = 44)"),
        r_row("x16",        "Bağıl Koyuluk X = 16 (W = 44)"),
        r_row("w32",        "Köşe Kafesi W = 32 px (X = 8)"),
        r_row("w40",        "Köşe Kafesi W = 40 px (X = 8)"),
        r_row("w52",        "Köşe Kafesi W = 52 px (X = 8)"),
        r_row("w60",        "Köşe Kafesi W = 60 px (X = 8)"),
    ], vurgu_satir={3, 4})
    p = doc.add_paragraph(
        "Bağıl koyuluk aralığı X çok daraltıldığında (X=4) doğruluk %72.5'e gerilemekte, X=12–16 aralığında "
        "%77.5 ile tepe değerine ulaşmaktadır (aşırı geniş X loş ortamda sahte gölge riski taşıdığından "
        "X=12 en dengeli optimumdur). Köşe kafesi minimum genişliği W ise 32–60 piksel aralığında sabit %75.0 "
        "platosu vererek kamera mesafesi değişimlerine karşı yüksek kararlılık göstermiştir."
    )
    p.paragraph_format.space_after = Pt(4)
    p_im = doc.add_paragraph()
    p_im.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_im.add_run().add_picture(str(img_d4), width=Cm(17.5))

    # --- EK: TAM SISTEM 40 KARE GORSEL KANIT ---
    doc.add_page_break()
    h5 = doc.add_heading("Ek: Tam Sistem (Referans) — 40 Karelik Görsel Denetim Kanıtı", level=2)
    h5.paragraph_format.space_before = Pt(2)
    h5.paragraph_format.space_after = Pt(3)
    p = doc.add_paragraph("Yeşil çerçeve: Doğru (30/40) | Kırmızı çerçeve: Yanlış yer (9/40) | Gri çerçeve: YOK (1/40).")
    p.paragraph_format.space_after = Pt(4)
    for im_yol in (img_tam_a, img_tam_b):
        p_im = doc.add_paragraph()
        p_im.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p_im.add_run().add_picture(str(im_yol), width=Cm(17.5))
        p_im.paragraph_format.space_after = Pt(4)

    docx_yol = ABL / "Ablasyon_Raporu.docx"
    doc.save(str(docx_yol))
    print(f"Word yazildi : {docx_yol} ({docx_yol.stat().st_size / (1024*1024):.2f} MB)")
    return docx_yol


def main():
    kodlar, kareler, tablo, durum_mat = verileri_yukle()
    excel_uret(kodlar, tablo, durum_mat)
    word_uret(kareler, tablo, durum_mat)


if __name__ == "__main__":
    main()
