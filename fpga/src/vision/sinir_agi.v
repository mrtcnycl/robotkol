// =============================================================================
// Modül: sinir_agi  (YENİ YÖNTEM - 2. parça)
// Açıklama:
//   aday_secici'nin her karede verdiği en fazla 4 adaya küçük bir sinir ağıyla
//   puan verir, en yüksek puanlı adayı seçer; puanı eşiğin altındaysa
//   "göz bebeği yok" der. tools/model_hazirla.py içindeki karar_tamsayi()
//   fonksiyonunun BİREBİR donanım karşılığıdır.
//
//   Ağ: 14 özellik -> 8 gizli nöron (ReLU) -> 1 puan, tamamen tamsayı.
//     f[0..9]   büyük disk: c, max2, p0, max2-p0, yan_min-c, yan_max-c, alt-c,
//               kas-c, max(c+16-kas,0), büyük disk puanı
//     f[10..13] küçük disk: kc, kmax2-p0, kmin-kc, kmax-kc
//     acc_j = B1[j] + sum_i f[i]*W1[j][i]
//     h_j   = min( max(acc_j,0) >> KAYDIR1 , 32767 )
//     z     = B2 + sum_j h_j*W2[j]
//   Kazanan: z'si en büyük aday; eşitlikte sıralama puanı yüksek olan; o da eşitse
//   küçük yuva numarası. z >= 0 ise bulundu.
//
//   Ağırlıklar 256 x 32 bitlik küçük bir bellekte durur (FPGA'daki son boş blok RAM).
//   Bu bellek SD karttan doldurulabilir (w_yaz/w_adres/w_veri girişleri).
//   Simülasyonda ve SD kart yokken AGIRLIK_DOSYASI (.hex) ile yüklenir.
//
//   Hesap sırayla, tek bir çarpıcıyla yapılır: bir çarpma-toplama 3 saat vuruşu.
//   4 aday için toplam ~1600 vuruş (~65 mikrosaniye); bir kare ~33 milisaniye.
//
// Bellek düzeni (32 bit işaretli): 0..111 W1[j*14+i], 112..119 B1, 120..127 W2,
//                                  128 B2, 129 KAYDIR1
// =============================================================================
`default_nettype none

module sinir_agi #(
    parameter AGIRLIK_DOSYASI = ""
) (
    input  wire         clk,
    input  wire         rst_n,

    // aday_secici çıkışları
    input  wire         basla,              // aday_secici.cikis_hazir
    input  wire [3:0]   aday_dolu,
    input  wire [47:0]  aday_puan,          // sıralama puanı (eşitlik bozucu)
    input  wire [47:0]  aday_bpuan,         // büyük disk puanı (özellik f[9])
    input  wire [35:0]  aday_x,
    input  wire [31:0]  aday_y,
    input  wire [351:0] aday_ham,           // 4 x 11 x 8 bit

    // Ağırlık belleğine yazma (SD kart okuyucu için)
    input  wire         agirlik_gecerli,    // ağırlıklar yüklü mü? değilse hep "yok"
    input  wire         w_yaz,
    input  wire [7:0]   w_adres,
    input  wire [31:0]  w_veri,

    // Sonuç
    output reg          yeni_hazir,         // 1 vuruşluk "karar hazır"
    output reg          yeni_bulundu,
    output reg  [8:0]   yeni_x,
    output reg  [7:0]   yeni_y,
    output reg  [31:0]  yeni_z              // kazananın ağ puanı (test için)
);

    // -------------------------------------------------------------------------
    // Ağırlık belleği (1 okuma vuruşu gecikmeli)
    // -------------------------------------------------------------------------
    reg  [31:0] agirlik [0:255];
    reg  [31:0] ram_cikis;
    reg  [7:0]  ram_adres;      // aşağıda durum makinesine göre (kombinasyonel) seçilir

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
                     D_SON    = 5'd16;

    reg [4:0]  durum;
    reg [2:0]  aday;            // 0..4
    reg [3:0]  i;               // özellik 0..13
    reg [2:0]  j;               // gizli nöron 0..7
    reg [4:0]  kaydir;

    reg signed [11:0] f   [0:13];  // özellikler
    reg        [15:0] h   [0:7];   // gizli katman
    reg signed [39:0] acc;
    reg signed [32:0] carpim;

    reg               en_iyi_var;
    reg signed [39:0] en_iyi_z;
    reg signed [11:0] en_iyi_puan;
    reg [8:0]         en_iyi_x;
    reg [7:0]         en_iyi_y;

    // Bellek adresi (bulunulan duruma göre)
    always @(*) begin
        case (durum)
            D_K_OKU:  ram_adres = 8'd129;
            D_B1_OKU: ram_adres = 8'd112 + {5'd0, j};
            D_W1_OKU: ram_adres = {1'b0, j, 4'b0000} - {4'd0, j, 1'b0} + {4'd0, i};   // j*14 + i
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

    integer k;
    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            durum <= D_BOS;
            aday <= 3'd0; i <= 4'd0; j <= 3'd0; kaydir <= 5'd0;
            acc <= 40'sd0; carpim <= 33'sd0;
            en_iyi_var <= 1'b0; en_iyi_z <= 40'sd0; en_iyi_puan <= 12'sd0;
            en_iyi_x <= 9'd0; en_iyi_y <= 8'd0;
            yeni_hazir <= 1'b0; yeni_bulundu <= 1'b0;
            yeni_x <= 9'd0; yeni_y <= 8'd0; yeni_z <= 32'd0;
            for (k = 0; k < 14; k = k + 1) f[k] <= 12'sd0;
            for (k = 0; k < 8; k = k + 1)  h[k] <= 16'd0;
        end else begin
            yeni_hazir <= 1'b0;
            case (durum)
                D_BOS: begin
                    if (basla) begin
                        aday <= 3'd0;
                        en_iyi_var <= 1'b0;
                        durum <= D_K_OKU;
                    end
                end

                D_K_OKU: durum <= D_K_AL;
                D_K_AL: begin
                    kaydir <= ram_cikis[4:0];
                    durum  <= D_ADAY;
                end

                D_ADAY: begin
                    if (aday == 3'd4) begin
                        durum <= D_SON;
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

                // --- En iyi adayı güncelle ---
                D_KARS: begin
                    if (!en_iyi_var || (acc > en_iyi_z) || ((acc == en_iyi_z) && (puan_s > en_iyi_puan))) begin
                        en_iyi_var  <= 1'b1;
                        en_iyi_z    <= acc;
                        en_iyi_puan <= puan_s;
                        en_iyi_x    <= aday_x[a2*9 +: 9];
                        en_iyi_y    <= aday_y[a2*8 +: 8];
                    end
                    aday  <= aday + 3'd1;
                    durum <= D_ADAY;
                end

                D_SON: begin
                    yeni_bulundu <= agirlik_gecerli && en_iyi_var && (en_iyi_z >= 0);
                    yeni_x       <= en_iyi_x;
                    yeni_y       <= en_iyi_y;
                    yeni_z       <= en_iyi_z[31:0];
                    yeni_hazir   <= 1'b1;
                    durum        <= D_BOS;
                end

                default: durum <= D_BOS;
            endcase
        end
    end

endmodule

`default_nettype wire
