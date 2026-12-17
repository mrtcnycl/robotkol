// =============================================================================
// Modül: sinir_agi_v2  (YENİ YÖNTEM - 2. parça, bağıl koyuluk / göz köşesi korumalı)
// Açıklama:
//   sinir_agi ile aynı 14->8->1 tamsayı ağını koşar, ek olarak karedeki 4 adayı
//   değerlendirdikten sonra şu donanım kuralını uygular (pos_gap = 8):
//     - z >= 0 olan adaylar arasındaki en koyu c_disc bulunur (min_pos_c).
//     - c_disc <= min_pos_c + 8 şartını sağlayanlar arasından en yüksek z seçilir.
//   Neden? Göz bebeği gerçekte çok koyudur (c ≈ 6), dış göz köşesi ise solunda
//   göz akı sağında parlak yanak olduğu için yüksek kontrast alsa da çok daha
//   açıktır (c ≈ 21). Bağıl koyuluk filtresi dış göz köşesini FPGA içinde eler,
//   kaçırma veya yanlış alarmı artırmadan yanlış-yer atlamalarını yarıya indirir.
//   Orijinal sinir_agi.v dosyasına dokunulmamıştır.
// =============================================================================
`default_nettype none

module sinir_agi_v2 #(
    parameter AGIRLIK_DOSYASI = ""
) (
    input  wire         clk,
    input  wire         rst_n,

    // aday_secici_v2 çıkışları
    input  wire         basla,
    input  wire [3:0]   aday_dolu,
    input  wire [47:0]  aday_puan,
    input  wire [47:0]  aday_bpuan,
    input  wire [35:0]  aday_x,
    input  wire [31:0]  aday_y,
    input  wire [351:0] aday_ham,

    // Ağırlık belleğine yazma (SD kart veya USB yükleyici)
    input  wire         agirlik_gecerli,
    input  wire         w_yaz,
    input  wire [7:0]   w_adres,
    input  wire [31:0]  w_veri,

    // Sonuç
    output reg          yeni_hazir,
    output reg          yeni_bulundu,
    output reg  [8:0]   yeni_x,
    output reg  [7:0]   yeni_y,
    output reg  [31:0]  yeni_z
);

    // -------------------------------------------------------------------------
    // Ağırlık belleği (1 okuma vuruşu gecikmeli, 1 BSRAM)
    // -------------------------------------------------------------------------
    reg  [31:0] agirlik [0:255];
    reg  [31:0] ram_cikis;
    reg  [7:0]  ram_adres;

    initial begin
        if (AGIRLIK_DOSYASI != "") $readmemh(AGIRLIK_DOSYASI, agirlik);
    end

    always @(posedge clk) begin
        if (w_yaz) agirlik[w_adres] <= w_veri;
        ram_cikis <= agirlik[ram_adres];
    end

    // -------------------------------------------------------------------------
    // Durumlar
    // -------------------------------------------------------------------------
    localparam [4:0] D_BOS    = 5'd0,
                     D_K_OKU  = 5'd1,  D_K_AL   = 5'd2,
                     D_ADAY   = 5'd3,
                     D_B1_OKU = 5'd4,  D_B1_AL  = 5'd5,
                     D_W1_OKU = 5'd6,  D_W1_CARP = 5'd7, D_W1_TOPLA = 5'd8,
                     D_H      = 5'd9,
                     D_B2_OKU = 5'd10, D_B2_AL  = 5'd11,
                     D_W2_OKU = 5'd12, D_W2_CARP = 5'd13, D_W2_TOPLA = 5'd14,
                     D_KARS   = 5'd15,
                     D_SEC    = 5'd16,
                     D_SON    = 5'd17;

    reg [4:0]  durum;
    reg [2:0]  aday;            // 0..4
    reg [3:0]  i;               // özellik 0..13
    reg [2:0]  j;               // gizli nöron 0..7
    reg [4:0]  kaydir;

    reg signed [11:0] f   [0:13];
    reg        [15:0] h   [0:7];
    reg signed [39:0] acc;
    reg signed [32:0] carpim;

    // 4 adayın skor kayıtları (aday_x/y/puan/ham zaten aday_secici_v2 çıkışında sabit tutulur -> 184 FF tasarrufu)
    reg [3:0]         s_pos;
    reg signed [31:0] s_z [0:3];
    reg [7:0]         min_pos_c;
    reg [2:0]         sec_idx;

    reg               en_iyi_var;
    reg signed [31:0] en_iyi_z;
    reg signed [11:0] en_iyi_puan;
    reg [8:0]         en_iyi_x;
    reg [7:0]         en_iyi_y;

    // Bellek adresi
    always @(*) begin
        case (durum)
            D_K_OKU:  ram_adres = 8'd129;
            D_B1_OKU: ram_adres = 8'd112 + {5'd0, j};
            D_W1_OKU: ram_adres = {1'b0, j, 4'b0000} - {4'd0, j, 1'b0} + {4'd0, i};
            D_B2_OKU: ram_adres = 8'd128;
            D_W2_OKU: ram_adres = 8'd120 + {5'd0, j};
            default:  ram_adres = 8'd0;
        endcase
    end

    // Seçili adayın ham değerleri ve puanları
    wire [1:0]  a2 = aday[1:0];
    wire [87:0] ham_s  = aday_ham[a2*88 +: 88];
    wire signed [11:0] puan_s  = aday_puan[a2*12 +: 12];
    wire signed [11:0] bpuan_s = aday_bpuan[a2*12 +: 12];
    wire signed [10:0] c_s     = {3'b000, ham_s[7:0]};
    wire signed [10:0] max2_s  = {3'b000, ham_s[15:8]};
    wire signed [10:0] p0_s    = {3'b000, ham_s[23:16]};
    wire signed [10:0] ymin_s  = {3'b000, ham_s[31:24]};
    wire signed [10:0] ymax_s  = {3'b000, ham_s[39:32]};
    wire signed [10:0] alt_s   = {3'b000, ham_s[47:40]};
    wire signed [10:0] kas_s   = {3'b000, ham_s[55:48]};
    wire signed [10:0] kc_s    = {3'b000, ham_s[63:56]};
    wire signed [10:0] kmax2_s = {3'b000, ham_s[71:64]};
    wire signed [10:0] kmin_s  = {3'b000, ham_s[79:72]};
    wire signed [10:0] kmax_s  = {3'b000, ham_s[87:80]};
    wire signed [10:0] kasfark_ham = c_s + 11'sd16 - kas_s;
    wire signed [10:0] kasfark_s   = (kasfark_ham > 0) ? kasfark_ham : 11'sd0;

    // Çarpıcı girişleri
    wire signed [15:0] w16 = ram_cikis[15:0];
    wire signed [16:0] carp_a = (durum == D_W2_CARP) ? $signed({1'b0, h[j]}) : $signed({{5{f[i][11]}}, f[i]});

    // ReLU + kaydırma + doyurma
    wire signed [39:0] relu      = (acc > 0) ? acc : 40'sd0;
    wire        [39:0] kaydirili = relu >>> kaydir;
    wire        [15:0] h_yeni    = (kaydirili > 40'd32767) ? 16'd32767 : kaydirili[15:0];

    // Bağıl koyuluk eşiği: min_pos_c + 8 (9-bit taşmasız)
    wire [1:0]  si2        = sec_idx[1:0];
    wire [7:0]  sec_c      = aday_ham[si2*88 +: 8];
    wire signed [11:0] sec_puan = aday_puan[si2*12 +: 12];
    wire [8:0]  c_esik     = {1'b0, min_pos_c} + 9'd8;
    wire        sec_uygun  = s_pos[si2] && ({1'b0, sec_c} <= c_esik);

    integer k;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            durum <= D_BOS;
            aday <= 3'd0; i <= 4'd0; j <= 3'd0; kaydir <= 5'd0;
            acc <= 40'sd0; carpim <= 33'sd0;
            s_pos <= 4'd0; min_pos_c <= 8'd255; sec_idx <= 3'd0;
            en_iyi_var <= 1'b0; en_iyi_z <= 32'sd0; en_iyi_puan <= 12'sd0;
            en_iyi_x <= 9'd0; en_iyi_y <= 8'd0;
            yeni_hazir <= 1'b0; yeni_bulundu <= 1'b0;
            yeni_x <= 9'd0; yeni_y <= 8'd0; yeni_z <= 32'd0;
            for (k = 0; k < 14; k = k + 1) f[k] <= 12'sd0;
            for (k = 0; k < 8; k = k + 1)  h[k] <= 16'd0;
            for (k = 0; k < 4; k = k + 1)  s_z[k] <= 32'sd0;
        end else begin
            yeni_hazir <= 1'b0;
            case (durum)
                D_BOS: begin
                    if (basla) begin
                        aday       <= 3'd0;
                        s_pos      <= 4'd0;
                        min_pos_c  <= 8'd255;
                        en_iyi_var <= 1'b0;
                        durum      <= D_K_OKU;
                    end
                end

                D_K_OKU: durum <= D_K_AL;
                D_K_AL: begin
                    kaydir <= ram_cikis[4:0];
                    durum  <= D_ADAY;
                end

                D_ADAY: begin
                    if (aday == 3'd4) begin
                        sec_idx <= 3'd0;
                        durum   <= D_SEC;
                    end else if (!aday_dolu[a2]) begin
                        aday <= aday + 3'd1;
                    end else begin
                        f[0] <= c_s;            f[1] <= max2_s;          f[2] <= p0_s;
                        f[3] <= max2_s - p0_s;  f[4] <= ymin_s - c_s;    f[5] <= ymax_s - c_s;
                        f[6] <= alt_s - c_s;    f[7] <= kas_s - c_s;     f[8] <= kasfark_s;
                        f[9] <= bpuan_s;
                        f[10] <= kc_s;          f[11] <= kmax2_s - p0_s;
                        f[12] <= kmin_s - kc_s; f[13] <= kmax_s - kc_s;
                        j <= 3'd0;
                        durum <= D_B1_OKU;
                    end
                end

                // --- 1. katman: acc = B1[j] + sum f[i]*W1[j][i] ---
                D_B1_OKU: durum <= D_B1_AL;
                D_B1_AL: begin
                    acc <= {{8{ram_cikis[31]}}, ram_cikis};
                    i <= 4'd0;
                    durum <= D_W1_OKU;
                end
                D_W1_OKU:  durum <= D_W1_CARP;
                D_W1_CARP: begin
                    carpim <= carp_a * w16;
                    durum  <= D_W1_TOPLA;
                end
                D_W1_TOPLA: begin
                    acc <= acc + {{7{carpim[32]}}, carpim};
                    if (i == 4'd13) begin
                        durum <= D_H;
                    end else begin
                        i <= i + 4'd1;
                        durum <= D_W1_OKU;
                    end
                end
                D_H: begin
                    h[j] <= h_yeni;
                    if (j == 3'd7) begin
                        durum <= D_B2_OKU;
                    end else begin
                        j <= j + 3'd1;
                        durum <= D_B1_OKU;
                    end
                end

                // --- 2. katman: z = B2 + sum h[j]*W2[j] ---
                D_B2_OKU: durum <= D_B2_AL;
                D_B2_AL: begin
                    acc <= {{8{ram_cikis[31]}}, ram_cikis};
                    j <= 3'd0;
                    durum <= D_W2_OKU;
                end
                D_W2_OKU:  durum <= D_W2_CARP;
                D_W2_CARP: begin
                    carpim <= carp_a * w16;
                    durum  <= D_W2_TOPLA;
                end
                D_W2_TOPLA: begin
                    acc <= acc + {{7{carpim[32]}}, carpim};
                    if (j == 3'd7) begin
                        durum <= D_KARS;
                    end else begin
                        j <= j + 3'd1;
                        durum <= D_W2_OKU;
                    end
                end

                // --- Adayın skorunu sakla, z >= 0 olanlar arasında min_pos_c'yi takip et ---
                D_KARS: begin
                    s_z[a2] <= acc[31:0];
                    if (acc >= 40'sd0) begin
                        s_pos[a2] <= 1'b1;
                        if (f[0][7:0] < min_pos_c) begin
                            min_pos_c <= f[0][7:0];
                        end
                    end
                    aday  <= aday + 3'd1;
                    durum <= D_ADAY;
                end

                // --- 4 vuruşluk son seçim: yalnız c_disc <= min_pos_c + 8 olan z>=0 adaylar yarışır ---
                D_SEC: begin
                    if (sec_idx == 3'd4) begin
                        durum <= D_SON;
                    end else begin
                        if (sec_uygun) begin
                            if (!en_iyi_var || (s_z[si2] > en_iyi_z) ||
                                ((s_z[si2] == en_iyi_z) && (sec_puan > en_iyi_puan))) begin
                                en_iyi_var  <= 1'b1;
                                en_iyi_z    <= s_z[si2];
                                en_iyi_puan <= sec_puan;
                                en_iyi_x    <= aday_x[si2*9 +: 9];
                                en_iyi_y    <= aday_y[si2*8 +: 8];
                            end
                        end
                        sec_idx <= sec_idx + 3'd1;
                    end
                end

                D_SON: begin
                    yeni_bulundu <= agirlik_gecerli && en_iyi_var && (en_iyi_z >= 32'sd0);
                    yeni_x       <= en_iyi_x;
                    yeni_y       <= en_iyi_y;
                    yeni_z       <= en_iyi_z;
                    yeni_hazir   <= 1'b1;
                    durum        <= D_BOS;
                end

                default: durum <= D_BOS;
            endcase
        end
    end

endmodule

`default_nettype wire
