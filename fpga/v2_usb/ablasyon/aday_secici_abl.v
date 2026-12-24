// =============================================================================
// Modül: aday_secici_v2  (YENİ YÖNTEM - 1. parça, uçurum/köşe simetri korumalı)
// Açıklama:
//   aday_secici ile aynı, ek olarak göz köşesi / şakak uçurumu atlamalarını
//   engellemek için iki taraflı çevre simetri şartı ekler:
//     b_sim: dmin >= 0 ve dmax <= 4*dmin + 28
//     k_sim: kdmin >= 0 ve kdmax <= 4*kdmin + 28
//   (Tek tarafı çok parlak yanak, diğer tarafı karanlık göz çukuru olan kenarlar elenir.)
//
//   İki disk (1 alt-hücre = 2 piksel):
//     BÜYÜK disk (16x12 px, eski yöntemle aynı) - koyu gözde irisi yakalar
//     KÜÇÜK disk (~8 px)                        - açık renk gözde göz bebeğini yakalar
//
//   Aday şartı = büyük disk şartı VEYA küçük disk şartı:
//     büyük: c < 104, max2 < 124, max2-p0 <= 48, yan_max-c >= 8
//     küçük: kc < 104, kmax2 < 124, kmax2-p0 <= 48, kmax-kc >= 12, alt3-kc >= 0
//   Puan (her disk için aynı biçim, d = disk ortalaması, m2 = diskteki 2. en parlak):
//     4*(128-d) + 2*(128-m2) + 2*kırp(çevre_min-d,0,32) + kırp(çevre_max-d,0,48)
//     + kırp(alt-d,0,36) - 4*max(d+16-kas_alti,0) - 3*max(118-y,0)
//   Sıralama puanı = şartı sağlayan diskin puanı (ikisi de sağlıyorsa büyüğü).
//   Sinir ağının özelliği olarak ayrıca BÜYÜK disk puanı da saklanır.
//
//   4 yuvalı liste (akış sırasında):
//     - Yuvalardan birine 12 pikselden yakınsa (x ve y ayrı ayrı): sıralama puanı daha
//       yüksekse o yuvayı değiştirir, değilse atılır. (ilk eşleşen yuva)
//     - Değilse ve boş yuva varsa ilk boş yuvaya yazılır.
//     - Değilse en düşük puanlı yuvadan (eşitlikte ilk) daha iyiyse onun yerine yazılır.
//   Kare sonunda (frame_done) 4 yuva çıkışa kopyalanır ve cikis_hazir 1 vuruş olur.
//
//   Zamanlama: iki aday arasında en az 7 saat vuruşu vardır; bir aday 3 vuruşta işlenir.
// =============================================================================
`default_nettype none

module aday_secici_abl #(
    parameter integer SIMETRI = 1
) (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        frame_start,
    input  wire        frame_done,

    // pupil_detector_v2 aday akışı
    input  wire        aday_gecerli,
    input  wire [8:0]  aday_x,
    input  wire [7:0]  aday_y,
    input  wire [7:0]  aday_c_disc,
    input  wire [7:0]  aday_max2,
    input  wire [7:0]  aday_p0,
    input  wire [7:0]  aday_yan_min,
    input  wire [7:0]  aday_yan_max,
    input  wire [7:0]  aday_alt,
    input  wire [7:0]  aday_kas_alti,
    input  wire [7:0]  aday_k_disc,
    input  wire [7:0]  aday_k_max2,
    input  wire [7:0]  aday_k_min,
    input  wire [7:0]  aday_k_max,
    input  wire [7:0]  aday_alt3,

    // Kare sonu çıkışı: 4 yuva (yuva i, vektörün i. dilimi)
    output reg         cikis_hazir,          // 1 vuruşluk "yeni liste hazır"
    output reg  [3:0]  cikis_dolu,           // yuva i dolu mu
    output reg  [47:0] cikis_puan,           // 4 x 12 bit işaretli: sıralama puanı
    output reg  [47:0] cikis_bpuan,          // 4 x 12 bit işaretli: büyük disk puanı (özellik)
    output reg  [35:0] cikis_x,              // 4 x 9 bit
    output reg  [31:0] cikis_y,              // 4 x 8 bit
    output reg  [351:0] cikis_ham            // 4 x 11 x 8 bit: c,max2,p0,yan_min,yan_max,alt,kas,kc,kmax2,kmin,kmax
);

    localparam integer K = 4;
    localparam integer BASTIRMA = 12;
    localparam integer HAM = 88;

    // -------------------------------------------------------------------------
    // Aşama 1: girişleri yakala, farkları hesapla
    // -------------------------------------------------------------------------
    reg        a1_gecerli;
    reg [8:0]  a1_x;
    reg [7:0]  a1_y;
    reg [HAM-1:0] a1_ham;
    reg [7:0]  a1_c, a1_max2, a1_kc, a1_kmax2;
    reg signed [9:0] a1_dmin, a1_dmax, a1_dalt, a1_yay, a1_kasfark;
    reg signed [9:0] a1_kdmin, a1_kdmax, a1_kdalt, a1_kyay, a1_kkasfark, a1_kalt3;

    function signed [9:0] fark;
        input [7:0] a, b;
        fark = $signed({2'b00, a}) - $signed({2'b00, b});
    endfunction

    function signed [9:0] kasf;   // max(d + 16 - kas, 0)
        input [7:0] d, kas;
        kasf = ($signed({2'b00, d}) + 10'sd16 > $signed({2'b00, kas})) ?
               ($signed({2'b00, d}) + 10'sd16 - $signed({2'b00, kas})) : 10'sd0;
    endfunction

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            a1_gecerli <= 1'b0;
            a1_x <= 9'd0; a1_y <= 8'd0; a1_ham <= {HAM{1'b0}};
            a1_c <= 8'd0; a1_max2 <= 8'd0; a1_kc <= 8'd0; a1_kmax2 <= 8'd0;
            a1_dmin <= 10'sd0; a1_dmax <= 10'sd0; a1_dalt <= 10'sd0; a1_yay <= 10'sd0; a1_kasfark <= 10'sd0;
            a1_kdmin <= 10'sd0; a1_kdmax <= 10'sd0; a1_kdalt <= 10'sd0; a1_kyay <= 10'sd0;
            a1_kkasfark <= 10'sd0; a1_kalt3 <= 10'sd0;
        end else begin
            a1_gecerli <= aday_gecerli;
            if (aday_gecerli) begin
                a1_x    <= aday_x;
                a1_y    <= aday_y;
                a1_ham  <= {aday_k_max, aday_k_min, aday_k_max2, aday_k_disc,
                            aday_kas_alti, aday_alt, aday_yan_max, aday_yan_min,
                            aday_p0, aday_max2, aday_c_disc};
                a1_c     <= aday_c_disc;
                a1_max2  <= aday_max2;
                a1_kc    <= aday_k_disc;
                a1_kmax2 <= aday_k_max2;
                a1_dmin  <= fark(aday_yan_min, aday_c_disc);
                a1_dmax  <= fark(aday_yan_max, aday_c_disc);
                a1_dalt  <= fark(aday_alt,     aday_c_disc);
                a1_yay   <= fark(aday_max2,    aday_p0);
                a1_kasfark <= kasf(aday_c_disc, aday_kas_alti);
                a1_kdmin <= fark(aday_k_min,   aday_k_disc);
                a1_kdmax <= fark(aday_k_max,   aday_k_disc);
                a1_kdalt <= fark(aday_alt,     aday_k_disc);
                a1_kyay  <= fark(aday_k_max2,  aday_p0);
                a1_kkasfark <= kasf(aday_k_disc, aday_kas_alti);
                a1_kalt3 <= fark(aday_alt3,    aday_k_disc);
            end
        end
    end

    // -------------------------------------------------------------------------
    // Aşama 2: aday şartları ve puanlar
    // -------------------------------------------------------------------------
    function [5:0] kirp;          // kırp(v, 0, ust)
        input signed [9:0] v;
        input [5:0] ust;
        kirp = (v <= 0) ? 6'd0 : (v >= $signed({4'd0, ust})) ? ust : v[5:0];
    endfunction

    wire [7:0] ust_fark = (a1_y < 8'd118) ? (8'd118 - a1_y) : 8'd0;

    function signed [12:0] puan_f;
        input [7:0] d, m2;
        input [5:0] kmin_c, kmax_c, kalt_c;
        input signed [9:0] kasfark_v;
        input [7:0] ustf;
        puan_f = ($signed({5'd0, 8'd128}) - $signed({5'd0, d})) * 4
               + ($signed({5'd0, 8'd128}) - $signed({5'd0, m2})) * 2
               + $signed({7'd0, kmin_c}) * 2
               + $signed({7'd0, kmax_c})
               + $signed({7'd0, kalt_c})
               - $signed({{3{kasfark_v[9]}}, kasfark_v}) * 4
               - $signed({5'd0, ustf}) * 3;
    endfunction

    wire signed [12:0] b_puan_w = puan_f(a1_c, a1_max2, kirp(a1_dmin, 6'd32), kirp(a1_dmax, 6'd48),
                                         kirp(a1_dalt, 6'd36), a1_kasfark, ust_fark);
    wire signed [12:0] k_puan_w = puan_f(a1_kc, a1_kmax2, kirp(a1_kdmin, 6'd32), kirp(a1_kdmax, 6'd48),
                                         kirp(a1_kdalt, 6'd36), a1_kkasfark, ust_fark);

    // Uçurum / göz köşesi simetri koruması (12-bit işaretli, taşmasız, 0 DSP):
    // İki yan da diskten karanlık olmamalı (dmin >= 0) ve parlak yan karanlık yanın
    // 4 katı + 28'i aşmamalı (karanlık göz çukuru + parlak yanak kenarını eler).
    wire signed [11:0] b_sim_ust = {a1_dmin[9:0], 2'b00} + 12'sd28;
    wire signed [11:0] k_sim_ust = {a1_kdmin[9:0], 2'b00} + 12'sd28;
    wire b_sim = (SIMETRI == 0) ? 1'b1 : ((a1_dmin  >= 10'sd0) && ($signed({{2{a1_dmax[9]}},  a1_dmax})  <= b_sim_ust));
    wire k_sim = (SIMETRI == 0) ? 1'b1 : ((a1_kdmin >= 10'sd0) && ($signed({{2{a1_kdmax[9]}}, a1_kdmax}) <= k_sim_ust));

    wire b_ok = (a1_c < 8'd104) && (a1_max2 < 8'd124) && (a1_yay <= 10'sd48) && (a1_dmax >= 10'sd8) && b_sim;
    wire k_ok = (a1_kc < 8'd104) && (a1_kmax2 < 8'd124) && (a1_kyay <= 10'sd48) &&
                (a1_kdmax >= 10'sd12) && (a1_kalt3 >= 10'sd0) && k_sim;

    wire signed [12:0] sira_w = (b_ok && k_ok) ? ((b_puan_w > k_puan_w) ? b_puan_w : k_puan_w) :
                                b_ok ? b_puan_w : k_puan_w;

    reg               a2_gecerli;
    reg [8:0]         a2_x;
    reg [7:0]         a2_y;
    reg [HAM-1:0]     a2_ham;
    reg signed [11:0] a2_puan;
    reg signed [11:0] a2_bpuan;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            a2_gecerli <= 1'b0;
            a2_x <= 9'd0; a2_y <= 8'd0; a2_ham <= {HAM{1'b0}}; a2_puan <= 12'sd0; a2_bpuan <= 12'sd0;
        end else begin
            a2_gecerli <= a1_gecerli && (b_ok || k_ok);
            if (a1_gecerli) begin
                a2_x     <= a1_x;
                a2_y     <= a1_y;
                a2_ham   <= a1_ham;
                a2_puan  <= sira_w[11:0];
                a2_bpuan <= b_puan_w[11:0];
            end
        end
    end

    // -------------------------------------------------------------------------
    // Aşama 3: 4 yuvalı listeyi güncelle
    // -------------------------------------------------------------------------
    reg               y_dolu  [0:K-1];
    reg signed [11:0] y_puan  [0:K-1];
    reg signed [11:0] y_bpuan [0:K-1];
    reg [8:0]         y_x     [0:K-1];
    reg [7:0]         y_y     [0:K-1];
    reg [HAM-1:0]     y_ham   [0:K-1];

    wire [K-1:0] yakin;
    genvar gi;
    generate
        for (gi = 0; gi < K; gi = gi + 1) begin : g_yakin
            wire [9:0] dx = (a2_x >= y_x[gi]) ? ({1'b0, a2_x} - {1'b0, y_x[gi]}) : ({1'b0, y_x[gi]} - {1'b0, a2_x});
            wire [8:0] dy = (a2_y >= y_y[gi]) ? ({1'b0, a2_y} - {1'b0, y_y[gi]}) : ({1'b0, y_y[gi]} - {1'b0, a2_y});
            assign yakin[gi] = y_dolu[gi] && (dx <= BASTIRMA) && (dy <= BASTIRMA);
        end
    endgenerate

    wire       yakin_var = |yakin;
    wire [1:0] yakin_i   = yakin[0] ? 2'd0 : yakin[1] ? 2'd1 : yakin[2] ? 2'd2 : 2'd3;
    wire       bos_var = !(y_dolu[0] && y_dolu[1] && y_dolu[2] && y_dolu[3]);
    wire [1:0] bos_i   = !y_dolu[0] ? 2'd0 : !y_dolu[1] ? 2'd1 : !y_dolu[2] ? 2'd2 : 2'd3;

    wire       m01_1  = (y_puan[1] < y_puan[0]);
    wire       m23_3  = (y_puan[3] < y_puan[2]);
    wire signed [11:0] m01 = m01_1 ? y_puan[1] : y_puan[0];
    wire signed [11:0] m23 = m23_3 ? y_puan[3] : y_puan[2];
    wire [1:0] m01_i = m01_1 ? 2'd1 : 2'd0;
    wire [1:0] m23_i = m23_3 ? 2'd3 : 2'd2;
    wire       sag_kucuk = (m23 < m01);
    wire [1:0] min_i  = sag_kucuk ? m23_i : m01_i;
    wire signed [11:0] min_p = sag_kucuk ? m23 : m01;
    wire signed [11:0] yakin_p = y_puan[yakin_i];

    reg       yaz;
    reg [1:0] yaz_i;
    always @(*) begin
        yaz   = 1'b0;
        yaz_i = 2'd0;
        if (a2_gecerli) begin
            if (yakin_var) begin
                yaz   = (a2_puan > yakin_p);
                yaz_i = yakin_i;
            end else if (bos_var) begin
                yaz   = 1'b1;
                yaz_i = bos_i;
            end else begin
                yaz   = (a2_puan > min_p);
                yaz_i = min_i;
            end
        end
    end

    integer i;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            for (i = 0; i < K; i = i + 1) begin
                y_dolu[i] <= 1'b0; y_puan[i] <= 12'sd0; y_bpuan[i] <= 12'sd0;
                y_x[i] <= 9'd0; y_y[i] <= 8'd0; y_ham[i] <= {HAM{1'b0}};
            end
        end else if (frame_start) begin
            for (i = 0; i < K; i = i + 1) y_dolu[i] <= 1'b0;
        end else if (yaz) begin
            y_dolu[yaz_i]  <= 1'b1;
            y_puan[yaz_i]  <= a2_puan;
            y_bpuan[yaz_i] <= a2_bpuan;
            y_x[yaz_i]     <= a2_x;
            y_y[yaz_i]     <= a2_y;
            y_ham[yaz_i]   <= a2_ham;
        end
    end

    // -------------------------------------------------------------------------
    // Kare sonu: listeyi çıkışa kopyala
    // -------------------------------------------------------------------------
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            cikis_hazir <= 1'b0;
            cikis_dolu  <= 4'd0;
            cikis_puan  <= 48'd0;
            cikis_bpuan <= 48'd0;
            cikis_x     <= 36'd0;
            cikis_y     <= 32'd0;
            cikis_ham   <= {4*HAM{1'b0}};
        end else begin
            cikis_hazir <= frame_done;
            if (frame_done) begin
                cikis_dolu  <= {y_dolu[3], y_dolu[2], y_dolu[1], y_dolu[0]};
                cikis_puan  <= {y_puan[3], y_puan[2], y_puan[1], y_puan[0]};
                cikis_bpuan <= {y_bpuan[3], y_bpuan[2], y_bpuan[1], y_bpuan[0]};
                cikis_x     <= {y_x[3], y_x[2], y_x[1], y_x[0]};
                cikis_y     <= {y_y[3], y_y[2], y_y[1], y_y[0]};
                cikis_ham   <= {y_ham[3], y_ham[2], y_ham[1], y_ham[0]};
            end
        end
    end

endmodule

`default_nettype wire
