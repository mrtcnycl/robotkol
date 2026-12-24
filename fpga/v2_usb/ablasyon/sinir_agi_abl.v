// =============================================================================
// Modül: sinir_agi_v3  (v6.1 - SOL/SAĞ GÖZ KÖŞESİ KAFESİ + BAĞIL KOYULUK)
// Açıklama:
//   sinir_agi_v2 ile aynı 14->8->1 tamsayı ağını koşar (532 bayt GBNN v2 tam uyumlu),
//   ek olarak karedeki 4 aday arasında DONANIMDA göz köşesi kafesi kurar:
//     1) Aynı yatay göz bandında (|dy| <= 24 px) bir adayın hem SOLUNDA (12..96 px)
//        hem SAĞINDA (12..96 px) koyu aday varsa ve bu sol-sağ açıklığı gerçek bir
//        göz genişliğindeyse (x_sag - x_sol >= 44 px), o aday "ortada" (kafes içi) sayılır.
//     2) Kafes oluştuysa (kafes_var = |ortada): en soldaki (iç köşe) ve en sağdaki
//        (dış köşe) adaylar KESİNLİKLE elenir; sadece kafes içi (ortada) ve z >= 0
//        adaylar yarışır. Hiçbiri z >= 0 değilse dış köşeye atlamak yerine YOK döner.
//     3) Kafes oluşmadıysa (uzak yüz / 1-2 aday): tüm z >= 0 adaylar yarışır.
//     4) Her iki durumda da seçilen havuzda bağıl koyuluk şartı (c <= min_c + 8) uygulanır.
//   %100 FPGA Verilog donanımıdır (0 ek BSRAM, 0 ek DSP); Raspberry Pi'de tek başına çalışır.
// =============================================================================
`default_nettype none

module sinir_agi_abl #(
    parameter AGIRLIK_DOSYASI = "",
    parameter integer W_BIT   = 16,   // 16, 12 veya 8 bit agirlik & gizli katman
    parameter integer KOYULUK = 1,    // 1 = bagil koyuluk acik, 0 = kapali
    parameter integer KAFES   = 1,    // 1 = goz kosesi kafesi acik, 0 = kapali
    parameter integer C_GAP   = 8,    // bagil koyuluk araligi (min_c + C_GAP)
    parameter integer KAFES_W = 44    // kafes min genisligi (piksel)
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
                     D_KOSE   = 5'd16,
                     D_MIN    = 5'd17,
                     D_SEC    = 5'd18,
                     D_SON    = 5'd19;

    reg [4:0]  durum;
    reg [2:0]  aday;
    reg [3:0]  i;
    reg [2:0]  j;
    reg [4:0]  kaydir;

    reg signed [11:0] f   [0:13];
    localparam integer H_MAX_V = (1 << (W_BIT - 1)) - 1;
    localparam integer A_BIT   = (W_BIT > 12) ? (W_BIT + 1) : 13;
    localparam integer P_BIT   = A_BIT + W_BIT;

    reg        [W_BIT-1:0] h   [0:7];
    reg signed [39:0] acc;
    reg signed [P_BIT-1:0] carpim;

    // 4 adayın skor, kafes ve koyuluk kayıtları (seri 20-vuruşluk D_KOSE -> ~40 LUT, 0 zamanlama yükü)
    reg [3:0]         s_pos;
    reg signed [31:0] s_z [0:3];
    reg [3:0]         ortada;
    reg [7:0]         min_havuz_c;
    reg [2:0]         sec_idx;
    reg [2:0]         m_idx;
    reg               sol_var, sag_var;
    reg [8:0]         sol_min_x, sag_max_x;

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

    // Seçili adayın ham değerleri
    wire [1:0]  a2 = aday[1:0];
    wire [87:0] ham_s  = aday_ham[a2*88 +: 88];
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

    // Çarpıcı girişleri (gerçek W_BIT genişlikli çarpıcı -> 8/12/16-bit donanım ablasyonu!)
    wire signed [W_BIT-1:0] w_q = ram_cikis[W_BIT-1:0];
    wire signed [A_BIT-1:0] h_ext = $signed({{(A_BIT-W_BIT){1'b0}}, h[j]});
    wire signed [A_BIT-1:0] f_ext = $signed({{(A_BIT-12){f[i][11]}}, f[i]});
    wire signed [A_BIT-1:0] carp_a = (durum == D_W2_CARP) ? h_ext : f_ext;

    // ReLU + kaydırma + doyurma (H_MAX_V = 2^(W_BIT-1)-1)
    wire signed [39:0] relu      = (acc > 0) ? acc : 40'sd0;
    wire        [39:0] kaydirili = relu >>> kaydir;
    wire [W_BIT-1:0]   h_yeni    = (kaydirili > H_MAX_V) ? H_MAX_V[W_BIT-1:0] : kaydirili[W_BIT-1:0];

    // -------------------------------------------------------------------------
    // Sol-sağ göz köşesi kafesi hesabı (tek karşılaştırıcı, seri 20 vuruş -> çok düşük LUT)
    // -------------------------------------------------------------------------
    wire [1:0]  si2    = sec_idx[1:0];
    wire [1:0]  mi2    = m_idx[1:0];
    wire [8:0]  cur_x  = aday_x[si2*9 +: 9];
    wire [7:0]  cur_y  = aday_y[si2*8 +: 8];
    wire [8:0]  nb_x   = aday_x[mi2*9 +: 9];
    wire [7:0]  nb_y   = aday_y[mi2*8 +: 8];
    wire [7:0]  sec_c  = aday_ham[si2*88 +: 8];
    wire signed [11:0] sec_puan = aday_puan[si2*12 +: 12];

    wire [7:0]  dy_km    = (cur_y >= nb_y) ? (cur_y - nb_y) : (nb_y - cur_y);
    wire        y_yak_km = aday_dolu[mi2] && (dy_km <= 8'd24);
    wire        sol_km   = y_yak_km && (cur_x >= nb_x + 9'd12) && (cur_x <= nb_x + 9'd96);
    wire        sag_km   = y_yak_km && (nb_x >= cur_x + 9'd12) && (nb_x <= cur_x + 9'd96);

    // Havuz ve bağıl koyuluk eşiği (KAFES / KOYULUK / C_GAP parametreli)
    wire        kafes_var = (KAFES != 0) && (|ortada);
    wire        havuz_cur = kafes_var ? (s_pos[si2] && ortada[si2]) : s_pos[si2];
    wire [8:0]  c_esik    = {1'b0, min_havuz_c} + C_GAP[8:0];
    wire        sec_uygun = (KOYULUK != 0) ? (havuz_cur && ({1'b0, sec_c} <= c_esik)) : havuz_cur;

    integer k;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            durum <= D_BOS;
            aday <= 3'd0; i <= 4'd0; j <= 3'd0; kaydir <= 5'd0;
            acc <= 40'sd0; carpim <= {P_BIT{1'b0}};
            s_pos <= 4'd0; ortada <= 4'd0; min_havuz_c <= 8'd255; sec_idx <= 3'd0;
            m_idx <= 3'd0; sol_var <= 1'b0; sag_var <= 1'b0;
            sol_min_x <= 9'd511; sag_max_x <= 9'd0;
            en_iyi_var <= 1'b0; en_iyi_z <= 32'sd0; en_iyi_puan <= 12'sd0;
            en_iyi_x <= 9'd0; en_iyi_y <= 8'd0;
            yeni_hazir <= 1'b0; yeni_bulundu <= 1'b0;
            yeni_x <= 9'd0; yeni_y <= 8'd0; yeni_z <= 32'd0;
            for (k = 0; k < 14; k = k + 1) f[k] <= 12'sd0;
            for (k = 0; k < 8; k = k + 1)  h[k] <= {W_BIT{1'b0}};
            for (k = 0; k < 4; k = k + 1)  s_z[k] <= 32'sd0;
        end else begin
            yeni_hazir <= 1'b0;
            case (durum)
                D_BOS: begin
                    if (basla) begin
                        aday        <= 3'd0;
                        s_pos       <= 4'd0;
                        ortada      <= 4'd0;
                        min_havuz_c <= 8'd255;
                        en_iyi_var  <= 1'b0;
                        durum       <= D_K_OKU;
                    end
                end

                D_K_OKU: durum <= D_K_AL;
                D_K_AL: begin
                    kaydir <= ram_cikis[4:0];
                    durum  <= D_ADAY;
                end

                D_ADAY: begin
                    if (aday == 3'd4) begin
                        sec_idx   <= 3'd0;
                        m_idx     <= 3'd0;
                        sol_var   <= 1'b0;
                        sag_var   <= 1'b0;
                        sol_min_x <= 9'd511;
                        sag_max_x <= 9'd0;
                        durum     <= D_KOSE;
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

                // --- 1. katman ---
                D_B1_OKU: durum <= D_B1_AL;
                D_B1_AL: begin
                    acc <= {{8{ram_cikis[31]}}, ram_cikis};
                    i <= 4'd0;
                    durum <= D_W1_OKU;
                end
                D_W1_OKU:  durum <= D_W1_CARP;
                D_W1_CARP: begin
                    carpim <= carp_a * w_q;
                    durum  <= D_W1_TOPLA;
                end
                D_W1_TOPLA: begin
                    acc <= acc + {{(40-P_BIT){carpim[P_BIT-1]}}, carpim};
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

                // --- 2. katman ---
                D_B2_OKU: durum <= D_B2_AL;
                D_B2_AL: begin
                    acc <= {{8{ram_cikis[31]}}, ram_cikis};
                    j <= 3'd0;
                    durum <= D_W2_OKU;
                end
                D_W2_OKU:  durum <= D_W2_CARP;
                D_W2_CARP: begin
                    carpim <= carp_a * w_q;
                    durum  <= D_W2_TOPLA;
                end
                D_W2_TOPLA: begin
                    acc <= acc + {{(40-P_BIT){carpim[P_BIT-1]}}, carpim};
                    if (j == 3'd7) begin
                        durum <= D_KARS;
                    end else begin
                        j <= j + 3'd1;
                        durum <= D_W2_OKU;
                    end
                end

                // --- Aday skorunu kaydet ---
                D_KARS: begin
                    s_z[a2] <= acc[31:0];
                    if (acc >= 40'sd0) s_pos[a2] <= 1'b1;
                    aday  <= aday + 3'd1;
                    durum <= D_ADAY;
                end

                // --- 20 vuruş: tek karşılaştırıcılı sol-sağ göz köşesi kafesi ---
                D_KOSE: begin
                    if (sec_idx == 3'd4) begin
                        sec_idx     <= 3'd0;
                        min_havuz_c <= 8'd255;
                        durum       <= D_MIN;
                    end else if (m_idx == 3'd4) begin
                        ortada[si2] <= aday_dolu[si2] && sol_var && sag_var &&
                                       ({1'b0, sag_max_x} >= {1'b0, sol_min_x} + KAFES_W[9:0]);
                        sec_idx     <= sec_idx + 3'd1;
                        m_idx       <= 3'd0;
                        sol_var     <= 1'b0;
                        sag_var     <= 1'b0;
                        sol_min_x   <= 9'd511;
                        sag_max_x   <= 9'd0;
                    end else begin
                        if (sol_km) begin
                            sol_var <= 1'b1;
                            if (nb_x < sol_min_x) sol_min_x <= nb_x;
                        end
                        if (sag_km) begin
                            sag_var <= 1'b1;
                            if (nb_x > sag_max_x) sag_max_x <= nb_x;
                        end
                        m_idx <= m_idx + 3'd1;
                    end
                end

                // --- 4 vuruş: aktif havuzdaki en koyu adayı (min_havuz_c) bul ---
                D_MIN: begin
                    if (sec_idx == 3'd4) begin
                        sec_idx <= 3'd0;
                        durum   <= D_SEC;
                    end else begin
                        if (havuz_cur && (sec_c < min_havuz_c)) begin
                            min_havuz_c <= sec_c;
                        end
                        sec_idx <= sec_idx + 3'd1;
                    end
                end

                // --- 4 vuruş: havuz + bağıl koyuluk içinden en iyi z kazansın ---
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
