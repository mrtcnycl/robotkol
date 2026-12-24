"""
tools/ablasyon_hazirla.py
1) Orijinal v1/v2/v2_usb dosyalarina HIC DOKUNMADAN fpga/v2_usb/ablasyon/ altina
   parametreli ablasyon Verilog modullerini olusturur.
2) v6_1_kose.bin modelinden 16-bit, 12-bit ve 8-bit nicemlenmis agirlik dosyalarini
   analiz/model/arsiv/ altina uretir (CRC32 dogrulamali 532-bayt GBNN v2).
"""
import shutil
import struct
import sys
import zlib
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import model_hazirla as mh
import sd_model_yukle as sdm

PROJE = Path(__file__).resolve().parent.parent
SRC = PROJE / "fpga" / "src"
ABL = PROJE / "fpga" / "v2_usb" / "ablasyon"
ABL.mkdir(parents=True, exist_ok=True)
ARSIV = PROJE / "analiz" / "model" / "arsiv"


def uret_pupil_detector_abl():
    metin = (SRC / "vision" / "pupil_detector_v2.v").read_text(encoding="utf-8")
    eski_hdr = "module pupil_detector_v2 #(\n"
    yeni_hdr = "module pupil_detector_abl #(\n    parameter integer SEKIL = 0,\n"
    assert eski_hdr in metin, "pupil_detector_v2 basligi bulunamadi!"
    metin = metin.replace(eski_hdr, yeni_hdr, 1)

    # Gercek FPGA ROI arama bolgesi sekli (merkez = (160, 144)):
    #   SEKIL=0: Dikdortgen 140x80  (px in [98,222),  py in [114,176))
    #   SEKIL=1: Kare       100x100 (px in [118,202), py in [104,186))
    #   SEKIL=2: Baklava    140x80  (4*|dx| + 7*|dy| <= 240, 4 koseyi tiraslar)
    #   SEKIL=3: Daire      cap 104 (dx^2 + dy^2 <= 1936, r_ic = 44 px)
    eski_roi = """            pipe2_valid <= pipe1b_valid &&
                           (pipe1b_px >= ROI_X_MIN + 9'd8) && (pipe1b_px < ROI_X_MAX - 9'd8) &&
                           (pipe1b_py >= ROI_Y_MIN + 8'd10) && (pipe1b_py < ROI_Y_MAX - 8'd8);"""
    yeni_roi_wires = """    // ROI sekil maskesi (SEKIL: 0=Dikdortgen, 1=Kare, 2=Baklava, 3=Daire)
    wire [8:0] roi_adx = (pipe1b_px >= 9'd160) ? (pipe1b_px - 9'd160) : (9'd160 - pipe1b_px);
    wire [7:0] roi_ady = (pipe1b_py >= 8'd144) ? (pipe1b_py - 8'd144) : (8'd144 - pipe1b_py);
    wire       roi_dikd = (pipe1b_px >= ROI_X_MIN + 9'd8) && (pipe1b_px < ROI_X_MAX - 9'd8) &&
                          (pipe1b_py >= ROI_Y_MIN + 8'd10) && (pipe1b_py < ROI_Y_MAX - 8'd8);
    wire       roi_kare = (pipe1b_px >= 9'd118) && (pipe1b_px < 9'd202) &&
                          (pipe1b_py >= 8'd104) && (pipe1b_py < 8'd186);
    wire [10:0] bak_l1  = ({2'b00, roi_adx} << 2) + ({3'b000, roi_ady} << 3) - {3'b000, roi_ady};
    wire       roi_bak  = (roi_adx <= 9'd62) && (roi_ady <= 8'd34) && (bak_l1 <= 11'd240);
    wire [6:0] cdx      = roi_adx[6:0];
    wire [6:0] cdy      = roi_ady[6:0];
    wire [14:0] daire_r2 = (cdx * cdx) + (cdy * cdy);
    wire       roi_daire = (roi_adx <= 9'd44) && (roi_ady <= 8'd44) && (daire_r2 <= 15'd1936);
    wire       roi_sekil_ok = (SEKIL == 1) ? roi_kare  :
                              (SEKIL == 2) ? roi_bak   :
                              (SEKIL == 3) ? roi_daire : roi_dikd;
"""
    yeni_roi_assign = """            pipe2_valid <= pipe1b_valid && roi_sekil_ok;"""
    assert eski_roi in metin, "pupil_detector_v2 pipe2_valid ROI bloku bulunamadi!"
    anchor = "    always @(posedge clk or negedge rst_n) begin\n        if (!rst_n) begin\n            pipe2_valid"
    assert anchor in metin, "pupil_detector_v2 pipe2 always anchor bulunamadi!"
    metin = metin.replace(anchor, yeni_roi_wires + "\n" + anchor, 1)
    metin = metin.replace(eski_roi, yeni_roi_assign, 1)
    (ABL / "pupil_detector_abl.v").write_text(metin, encoding="utf-8")


def uret_aday_secici_abl():
    metin = (SRC / "vision" / "aday_secici_v2.v").read_text(encoding="utf-8")
    metin = metin.replace(
        "module aday_secici_v2 (",
        "module aday_secici_abl #(\n    parameter integer SIMETRI = 1\n) ("
    )
    eski = """    wire b_sim = (a1_dmin  >= 10'sd0) && ($signed({{2{a1_dmax[9]}},  a1_dmax})  <= b_sim_ust);
    wire k_sim = (a1_kdmin >= 10'sd0) && ($signed({{2{a1_kdmax[9]}}, a1_kdmax}) <= k_sim_ust);"""
    yeni = """    wire b_sim = (SIMETRI == 0) ? 1'b1 : ((a1_dmin  >= 10'sd0) && ($signed({{2{a1_dmax[9]}},  a1_dmax})  <= b_sim_ust));
    wire k_sim = (SIMETRI == 0) ? 1'b1 : ((a1_kdmin >= 10'sd0) && ($signed({{2{a1_kdmax[9]}}, a1_kdmax}) <= k_sim_ust));"""
    assert eski in metin, "aday_secici_v2 b_sim bloku bulunamadi!"
    metin = metin.replace(eski, yeni, 1)
    (ABL / "aday_secici_abl.v").write_text(metin, encoding="utf-8")


def uret_sinir_agi_abl():
    metin = (SRC / "vision" / "sinir_agi_v3.v").read_text(encoding="utf-8")
    metin = metin.replace(
        'module sinir_agi_v3 #(\n    parameter AGIRLIK_DOSYASI = ""\n) (',
        '''module sinir_agi_abl #(
    parameter AGIRLIK_DOSYASI = "",
    parameter integer W_BIT   = 16,   // 16, 12 veya 8 bit agirlik & gizli katman
    parameter integer KOYULUK = 1,    // 1 = bagil koyuluk acik, 0 = kapali
    parameter integer KAFES   = 1,    // 1 = goz kosesi kafesi acik, 0 = kapali
    parameter integer C_GAP   = 8,    // bagil koyuluk araligi (min_c + C_GAP)
    parameter integer KAFES_W = 44    // kafes min genisligi (piksel)
) ('''
    )
    # 1) H_MAX ve gizli katman h[0:7] + carpici bit genisligi gercekten W_BIT'e indirilir!
    metin = metin.replace(
        "    reg        [15:0] h   [0:7];\n    reg signed [39:0] acc;\n    reg signed [32:0] carpim;",
        """    localparam integer H_MAX_V = (1 << (W_BIT - 1)) - 1;
    localparam integer A_BIT   = (W_BIT > 12) ? (W_BIT + 1) : 13;
    localparam integer P_BIT   = A_BIT + W_BIT;

    reg        [W_BIT-1:0] h   [0:7];
    reg signed [39:0] acc;
    reg signed [P_BIT-1:0] carpim;"""
    )
    eski_carp = """    // Çarpıcı girişleri
    wire signed [15:0] w16 = ram_cikis[15:0];
    wire signed [16:0] carp_a = (durum == D_W2_CARP) ? $signed({1'b0, h[j]}) : $signed({{5{f[i][11]}}, f[i]});

    // ReLU + kaydırma + doyurma
    wire signed [39:0] relu      = (acc > 0) ? acc : 40'sd0;
    wire        [39:0] kaydirili = relu >>> kaydir;
    wire        [15:0] h_yeni    = (kaydirili > 40'd32767) ? 16'd32767 : kaydirili[15:0];"""
    yeni_carp = """    // Çarpıcı girişleri (gerçek W_BIT genişlikli çarpıcı -> 8/12/16-bit donanım ablasyonu!)
    wire signed [W_BIT-1:0] w_q = ram_cikis[W_BIT-1:0];
    wire signed [A_BIT-1:0] h_ext = $signed({{(A_BIT-W_BIT){1'b0}}, h[j]});
    wire signed [A_BIT-1:0] f_ext = $signed({{(A_BIT-12){f[i][11]}}, f[i]});
    wire signed [A_BIT-1:0] carp_a = (durum == D_W2_CARP) ? h_ext : f_ext;

    // ReLU + kaydırma + doyurma (H_MAX_V = 2^(W_BIT-1)-1)
    wire signed [39:0] relu      = (acc > 0) ? acc : 40'sd0;
    wire        [39:0] kaydirili = relu >>> kaydir;
    wire [W_BIT-1:0]   h_yeni    = (kaydirili > H_MAX_V) ? H_MAX_V[W_BIT-1:0] : kaydirili[W_BIT-1:0];"""
    assert eski_carp in metin, "sinir_agi_v3 carpici bloku bulunamadi!"
    metin = metin.replace(eski_carp, yeni_carp, 1)

    # carpim reset ve acc toplama bit genisligini P_BIT'e uyarla
    metin = metin.replace("acc <= 40'sd0; carpim <= 33'sd0;", "acc <= 40'sd0; carpim <= {P_BIT{1'b0}};")
    metin = metin.replace("for (k = 0; k < 8; k = k + 1)  h[k] <= 16'd0;", "for (k = 0; k < 8; k = k + 1)  h[k] <= {W_BIT{1'b0}};")
    metin = metin.replace("carpim <= carp_a * w16;", "carpim <= carp_a * w_q;")
    metin = metin.replace(
        "acc <= acc + {{7{carpim[32]}}, carpim};",
        "acc <= acc + {{(40-P_BIT){carpim[P_BIT-1]}}, carpim};"
    )

    # KAFES, KOYULUK, C_GAP ve KAFES_W parametrelerini bagla
    eski_hav = """    // Havuz ve bağıl koyuluk eşiği (min_havuz_c + 8)
    wire        kafes_var = |ortada;
    wire        havuz_cur = kafes_var ? (s_pos[si2] && ortada[si2]) : s_pos[si2];
    wire [8:0]  c_esik    = {1'b0, min_havuz_c} + 9'd8;
    wire        sec_uygun = havuz_cur && ({1'b0, sec_c} <= c_esik);"""
    yeni_hav = """    // Havuz ve bağıl koyuluk eşiği (KAFES / KOYULUK / C_GAP parametreli)
    wire        kafes_var = (KAFES != 0) && (|ortada);
    wire        havuz_cur = kafes_var ? (s_pos[si2] && ortada[si2]) : s_pos[si2];
    wire [8:0]  c_esik    = {1'b0, min_havuz_c} + C_GAP[8:0];
    wire        sec_uygun = (KOYULUK != 0) ? (havuz_cur && ({1'b0, sec_c} <= c_esik)) : havuz_cur;"""
    assert eski_hav in metin, "sinir_agi_v3 havuz bloku bulunamadi!"
    metin = metin.replace(eski_hav, yeni_hav, 1)

    eski_w = "({1'b0, sag_max_x} >= {1'b0, sol_min_x} + 10'd44);"
    yeni_w = "({1'b0, sag_max_x} >= {1'b0, sol_min_x} + KAFES_W[9:0]);"
    assert eski_w in metin, "sinir_agi_v3 KAFES_W bloku bulunamadi!"
    metin = metin.replace(eski_w, yeni_w, 1)

    (ABL / "sinir_agi_abl.v").write_text(metin, encoding="utf-8")


def uret_top_ablasyon():
    metin = (SRC / "top_usb_v2.v").read_text(encoding="utf-8")
    metin = metin.replace(
        "module top_usb_v2 (",
        """`include "abl_param.vh"

module top_ablasyon ("""
    )
    metin = metin.replace(
        "pupil_detector_v2 u_pupil_detector (",
        "pupil_detector_abl #(.SEKIL(`ABL_SEKIL)) u_pupil_detector ("
    )
    metin = metin.replace(
        "aday_secici_v2 u_aday_secici (",
        "aday_secici_abl #(.SIMETRI(`ABL_SIMETRI)) u_aday_secici ("
    )
    metin = metin.replace(
        'sinir_agi_v3 #(.AGIRLIK_DOSYASI("agirlik.hex")) u_sinir_agi (',
        '''sinir_agi_abl #(
        .AGIRLIK_DOSYASI("agirlik.hex"),
        .W_BIT(`ABL_W_BIT),
        .KOYULUK(`ABL_KOYULUK),
        .KAFES(`ABL_KAFES),
        .C_GAP(`ABL_C_GAP),
        .KAFES_W(`ABL_KAFES_W)
    ) u_sinir_agi ('''
    )
    (ABL / "top_ablasyon.v").write_text(metin, encoding="utf-8")


def nicemle_bit(q_orig: dict, w_bit: int) -> dict:
    """16-bit v6_1_kose tamsayi modelini kayipsiz olcekleyerek 12-bit veya 8-bit'e indirir."""
    if w_bit == 16:
        return q_orig
    w_max = (1 << (w_bit - 1)) - 1
    W1 = q_orig["W1"].astype(np.float64)
    B1 = q_orig["B1"].astype(np.float64)
    W2 = q_orig["W2"].astype(np.float64)
    B2 = float(q_orig["B2"])
    k1 = int(q_orig["KAYDIR1"])

    # W1 -> [-w_max, w_max]
    s1 = 0
    while np.abs(np.round(W1 / (2 ** s1))).max() > w_max:
        s1 += 1
    W1q = np.clip(np.round(W1 / (2 ** s1)), -w_max, w_max).astype(np.int64)
    B1q = np.round(B1 / (2 ** s1)).astype(np.int64)

    # Gizli katman h_j de 2^(16-w_bit) kuculmeli ki [0, w_max] icinde doymasın
    ek_kaydir = 16 - w_bit
    k1_yeni = max(0, k1 - s1 + ek_kaydir)
    h_olcek_shift = k1_yeni - (k1 - s1)  # h_q ≈ h / 2^(h_olcek_shift)

    # W2 -> [-w_max, w_max]
    s2 = 0
    while np.abs(np.round(W2 / (2 ** s2))).max() > w_max:
        s2 += 1
    W2q = np.clip(np.round(W2 / (2 ** s2)), -w_max, w_max).astype(np.int64)
    B2q = int(round(B2 / (2 ** (s2 + h_olcek_shift))))
    return {"W1": W1q, "B1": B1q, "W2": W2q, "B2": B2q, "KAYDIR1": k1_yeni}


def bin_yaz(q: dict, yol: Path):
    k = mh.kelimeler(q)
    govde = struct.pack("<4sHH", b"GBNN", 2, len(k)) + struct.pack(f"<{len(k)}i", *k)
    veri = govde + struct.pack("<I", zlib.crc32(govde) & 0xFFFFFFFF)
    yol.write_bytes(veri)
    ok, msj, bilgi = sdm.agirlik_dogrula(yol)
    assert ok, f"Bozuk {yol}: {msj}"
    return bilgi


def main():
    uret_pupil_detector_abl()
    uret_aday_secici_abl()
    uret_sinir_agi_abl()
    uret_top_ablasyon()
    shutil.copy2(SRC / "vision" / "agirlik.hex", ABL / "agirlik.hex")
    print("Parametreli Verilog modulleri olusturuldu: fpga/v2_usb/ablasyon/")

    q16 = sdm.bin_to_dict(ARSIV / "v6_1_kose.bin")
    for wb in (12, 8):
        qw = nicemle_bit(q16, wb)
        hedef = ARSIV / f"v6_1_kose_b{wb}.bin"
        bilgi = bin_yaz(qw, hedef)
        print(
            f"Agirlik uretildi: {hedef.name} | max|W1|={np.abs(qw['W1']).max()}, "
            f"max|W2|={np.abs(qw['W2']).max()}, KAYDIR1={qw['KAYDIR1']} | SHA={bilgi['sha256'][:10]}"
        )


if __name__ == "__main__":
    main()
