// =============================================================================
// Modül: sd_agirlik_yukleyici  (YENİ YÖNTEM - 3. parça)
// Açıklama:
//   Kart açılınca (veya S1 sıfırlamasından sonra) bir kez çalışır:
//     1) Kart üstü microSD yuvasındaki kartı SPI modunda başlatır.
//     2) FAT32 dosya sisteminde, kök klasörde AGIRLIK.BIN dosyasını bulur.
//     3) Dosyayı bir kez okuyup DOĞRULAR (başlık "GBNN", sürüm 2, 130 kelime, CRC32).
//     4) Dosya sağlamsa ikinci kez okur ve 130 kelimeyi sinir_agi belleğine yazar.
//   Karta HİÇBİR ŞEY yazmaz; sadece okur.
//
//   Bir sorun olursa (kart yok, FAT32 değil, dosya yok, dosya bozuk) belleğe hiçbir
//   şey yazılmaz: sinir_agi tasarıma gömülü ağırlıklarla (agirlik.hex) çalışmaya
//   devam eder. Sonuç "durum" çıkışından okunur (USB 'S' komutu ile bilgisayara gider).
//
//   durum: 0 = çalışıyor, 1 = SD karttan yüklendi,
//          2 = kart cevap vermiyor (takılı değil?), 3 = kart başlatılamadı,
//          4 = FAT32 bulunamadı, 5 = AGIRLIK.BIN bulunamadı,
//          6 = dosya bozuk (başlık/boyut/CRC), 7 = okuma hatası
//
//   Küme (cluster) boyutu 512 bayt ile 64 KB arası olabilir. Kök klasör ve dosya
//   birden fazla kümeye yayılmışsa FAT tablosundaki "sonraki küme" zinciri izlenir
//   (ilk denemedeki kartın kümesi 512 bayttı: dosya 2 ayrı kümede).
//
// Dosya biçimi (tools/model_hazirla.py yazar, küçük uçlu):
//   "GBNN" | sürüm (2 bayt) = 2 | kelime sayısı (2 bayt) = 130 | 130 x int32 | CRC32
//   = 532 bayt. CRC32, ilk 528 bayt üzerinden (zlib.crc32 ile aynı).
// =============================================================================
`default_nettype none

module sd_agirlik_yukleyici #(
    parameter integer YAVAS_YARIM = 63,   // başlatma: 25.2 MHz / (2*64) ≈ 197 kHz
    parameter integer HIZLI_YARIM = 3,    // okuma   : 25.2 MHz / (2*4)  ≈ 3.15 MHz
    parameter integer BEKLE_BIT   = 21    // açılışta 2^21 vuruş ≈ 83 ms bekle
) (
    input  wire        clk,
    input  wire        rst_n,

    // microSD (SPI modu)
    output reg         sd_sclk,
    output reg         sd_mosi,
    output reg         sd_cs_n,
    input  wire        sd_miso,

    // sinir_agi ağırlık belleğine yazma
    output reg         w_yaz,
    output reg  [7:0]  w_adres,
    output reg  [31:0] w_veri,
    output wire        agirlik_gecerli,   // yazma sürerken 0 (o an karar "yok")

    output reg  [3:0]  durum,
    output wire [31:0] teshis            // hata ayıklama: okunan alanlar (USB 'S' ile gider)
);

    // -------------------------------------------------------------------------
    // 1) SPI bayt motoru (mod 0: SCK boşta 0, yükselen kenarda örnekle)
    // -------------------------------------------------------------------------
    reg        spi_basla;
    reg  [7:0] spi_tx;
    reg        yavas;
    reg        spi_mesgul;
    reg        spi_bitti;
    reg  [7:0] spi_rx;
    reg  [6:0] bol_say;
    reg  [2:0] bit_say;
    reg  [7:0] tx_sr, rx_sr;
    reg        miso_r;

    localparam [6:0] YV = YAVAS_YARIM;
    localparam [6:0] HZ = HIZLI_YARIM;
    wire [6:0] yarim = yavas ? YV : HZ;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            sd_sclk <= 1'b0; sd_mosi <= 1'b1; miso_r <= 1'b1;
            spi_mesgul <= 1'b0; spi_bitti <= 1'b0; spi_rx <= 8'hFF;
            bol_say <= 7'd0; bit_say <= 3'd0; tx_sr <= 8'hFF; rx_sr <= 8'hFF;
        end else begin
            miso_r    <= sd_miso;
            spi_bitti <= 1'b0;
            if (spi_basla && !spi_mesgul) begin
                spi_mesgul <= 1'b1;
                tx_sr      <= spi_tx;
                sd_mosi    <= spi_tx[7];
                bit_say    <= 3'd0;
                bol_say    <= 7'd0;
                sd_sclk    <= 1'b0;
            end else if (spi_mesgul) begin
                if (bol_say == yarim) begin
                    bol_say <= 7'd0;
                    if (!sd_sclk) begin
                        sd_sclk <= 1'b1;                       // yükselen kenar: oku
                        rx_sr   <= {rx_sr[6:0], miso_r};
                    end else begin
                        sd_sclk <= 1'b0;                       // düşen kenar: sonraki bit
                        if (bit_say == 3'd7) begin
                            spi_mesgul <= 1'b0;
                            spi_bitti  <= 1'b1;
                            spi_rx     <= rx_sr;
                            sd_mosi    <= 1'b1;
                        end else begin
                            bit_say <= bit_say + 3'd1;
                            tx_sr   <= {tx_sr[6:0], 1'b1};
                            sd_mosi <= tx_sr[6];
                        end
                    end
                end else begin
                    bol_say <= bol_say + 7'd1;
                end
            end
        end
    end

    // -------------------------------------------------------------------------
    // 2) CRC32 (zlib ile aynı). Her bayt 8 vuruşta, bit bit işlenir.
    // -------------------------------------------------------------------------
    reg        crc_sifirla, crc_al;
    reg  [7:0] crc_bayt;
    reg [31:0] crc;
    reg  [7:0] crc_sr;
    reg  [3:0] crc_kalan;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            crc <= 32'hFFFFFFFF; crc_sr <= 8'd0; crc_kalan <= 4'd0;
        end else if (crc_sifirla) begin
            crc <= 32'hFFFFFFFF; crc_kalan <= 4'd0;
        end else if (crc_al) begin
            crc_sr <= crc_bayt; crc_kalan <= 4'd8;
        end else if (crc_kalan != 4'd0) begin
            crc       <= (crc >> 1) ^ (((crc[0] ^ crc_sr[0]) == 1'b1) ? 32'hEDB88320 : 32'd0);
            crc_sr    <= crc_sr >> 1;
            crc_kalan <= crc_kalan - 4'd1;
        end
    end
    wire [31:0] crc_son = ~crc;

    // -------------------------------------------------------------------------
    // 3) Ana durum makinesi
    // -------------------------------------------------------------------------
    localparam [5:0]
        S_BEKLE = 6'd0,  S_ISIT = 6'd1,  S_ISIT_D = 6'd2,
        S_SPI   = 6'd3,                                         // bayt bitene kadar bekle
        S_KOMUT = 6'd4,  S_KOMUT_D = 6'd5, S_R1 = 6'd6, S_R1_D = 6'd7,
        S_KAPAT = 6'd8,  S_EK = 6'd9,  S_EK_D = 6'd10,
        S_C0 = 6'd11, S_C0_R = 6'd12, S_C8 = 6'd13, S_C8_R = 6'd14, S_C8_EK = 6'd15,
        S_A55 = 6'd16, S_A55_R = 6'd17, S_A41 = 6'd18, S_A41_R = 6'd19,
        S_C58 = 6'd20, S_C58_R = 6'd21, S_C58_EK = 6'd22, S_C16 = 6'd23, S_C16_R = 6'd24,
        S_HAZIR = 6'd25,
        S_OKU = 6'd26, S_OKU_R = 6'd27, S_TOKEN = 6'd28, S_TOKEN_D = 6'd29,
        S_VERI = 6'd30, S_VERI_D = 6'd31, S_CRC1 = 6'd32, S_CRC1_D = 6'd33,
        S_SEKTOR_SON = 6'd34,
        S_H1 = 6'd35, S_H2 = 6'd36, S_H3 = 6'd37, S_KL1 = 6'd38, S_KL2 = 6'd39,
        S_BITTI = 6'd40, S_HATA = 6'd41, S_SONRAKI = 6'd42;

    localparam [2:0] A_MBR = 3'd0, A_VBR = 3'd1, A_KOK = 3'd2, A_DOGRULA = 3'd3, A_YAZ = 3'd4,
                     A_FAT = 3'd5;

    reg [5:0]  st, spi_donus, komut_donus, kapat_donus, ek_donus;
    reg [BEKLE_BIT:0] bekle;
    reg [3:0]  say;              // ısınma baytları / komut baytı / R1 denemesi
    reg [5:0]  komut_no;
    reg [31:0] komut_arg;
    reg [7:0]  komut_crc;
    reg [7:0]  r1;
    reg [31:0] ocr;
    reg [1:0]  ek_say;
    reg [11:0] deneme;           // CMD0 / ACMD41 tekrar sayacı
    reg [15:0] token_say;
    reg        v2, ccs;

    reg [2:0]  asama;
    reg [31:0] sektor;
    reg [8:0]  idx;              // sektör içindeki bayt
    reg        ikinci;           // dosyanın 2. sektörü mü

    // MBR / VBR alanları
    reg [7:0]  ptip;
    reg [31:0] bolum;            // bölüm başlangıcı (sonra geçici değişken olarak da kullanılır)
    reg        imza55, imzaAA, bps_ok, fat16_sifir;
    reg [7:0]  spk;              // küme başına sektör
    reg [15:0] ayrilmis;
    reg [7:0]  fat_adet;
    reg [31:0] fat_boy;
    reg [31:0] veri_bas;         // veri alanının ilk sektörü
    reg [31:0] kume;             // şu an okunan küme (kök klasör veya dosya)
    reg [2:0]  kaydir_say;
    reg [31:0] fat_bas;          // FAT tablosunun ilk sektörü
    reg [31:0] dosya_kume;       // AGIRLIK.BIN'in ilk kümesi
    reg [2:0]  asama_kayit;      // FAT okunurken asıl aşama
    reg        devam;            // FAT'tan sonraki kümeye geçiş (baştan başlatma yok)

    // Kök klasör taraması / küme içindeki sektör
    reg [7:0]  kok_say;
    reg        eslesme, boyut_ok, son_kayit, bulundu;
    reg [31:0] aday_kume;

    // Dosya doğrulama / yazma
    reg        baslik_ok, crc_ok;
    reg [23:0] kelime;

    wire [9:0] g = {ikinci, idx};             // dosya içindeki bayt numarası
    wire [4:0] e = idx[4:0];                  // klasör kaydı içindeki bayt

    // Aranan kısa dosya adı: "AGIRLIK BIN"
    function [7:0] ad_bayt(input [3:0] n);
        case (n)
            4'd0: ad_bayt = 8'h41; 4'd1: ad_bayt = 8'h47; 4'd2: ad_bayt = 8'h49; 4'd3: ad_bayt = 8'h52;
            4'd4: ad_bayt = 8'h4C; 4'd5: ad_bayt = 8'h49; 4'd6: ad_bayt = 8'h4B; 4'd7: ad_bayt = 8'h20;
            4'd8: ad_bayt = 8'h42; 4'd9: ad_bayt = 8'h49; default: ad_bayt = 8'h4E;
        endcase
    endfunction

    // Dosya başlığı: "GBNN", 02 00, 82 00
    function [7:0] baslik_bayt(input [2:0] n);
        case (n)
            3'd0: baslik_bayt = 8'h47; 3'd1: baslik_bayt = 8'h42; 3'd2: baslik_bayt = 8'h4E;
            3'd3: baslik_bayt = 8'h4E; 3'd4: baslik_bayt = 8'h02; 3'd5: baslik_bayt = 8'h00;
            3'd6: baslik_bayt = 8'h82; default: baslik_bayt = 8'h00;
        endcase
    endfunction

    // log2(küme başına sektör); 2'nin kuvveti değilse 0 ve geçersiz
    reg [2:0] spk_log; reg spk_ok;
    always @(*) begin
        spk_ok = 1'b1;
        case (spk)
            8'd1: spk_log = 3'd0;   8'd2: spk_log = 3'd1;   8'd4: spk_log = 3'd2;   8'd8: spk_log = 3'd3;
            8'd16: spk_log = 3'd4;  8'd32: spk_log = 3'd5;  8'd64: spk_log = 3'd6;
            8'd128: spk_log = 3'd7;
            default: begin spk_log = 3'd0; spk_ok = 1'b0; end
        endcase
    end

    // Gönderilecek komut baytı (0: senkron FF, 1..6: komut)
    reg [7:0] komut_bayt;
    always @(*) begin
        case (say)
            4'd1: komut_bayt = {2'b01, komut_no};
            4'd2: komut_bayt = komut_arg[31:24];
            4'd3: komut_bayt = komut_arg[23:16];
            4'd4: komut_bayt = komut_arg[15:8];
            4'd5: komut_bayt = komut_arg[7:0];
            4'd6: komut_bayt = komut_crc;
            default: komut_bayt = 8'hFF;
        endcase
    end

    // Teşhis: [7:0] bölüm tipi, [15:8] küme başına sektör, [23:16] kontrol bitleri,
    //         [31:24] {aşama, v2, ccs, okunan sektörün ilk baytı (üst 3 bit)}
    reg [7:0] ilk_bayt;
    assign teshis = {asama, v2, ccs, ilk_bayt[7:5],
                     imza55, imzaAA, bps_ok, fat16_sifir, spk_ok,
                     (fat_adet == 8'd1 || fat_adet == 8'd2), (kume >= 32'd2), (ptip == 8'h0B || ptip == 8'h0C),
                     spk, ptip};

    reg yaziliyor, yaz_bozuldu;
    assign agirlik_gecerli = !yaziliyor && !yaz_bozuldu;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            st <= S_BEKLE; spi_donus <= S_BEKLE; komut_donus <= S_BEKLE;
            kapat_donus <= S_BEKLE; ek_donus <= S_BEKLE;
            bekle <= 0; say <= 4'd0;
            komut_no <= 6'd0; komut_arg <= 32'd0; komut_crc <= 8'hFF;
            r1 <= 8'hFF; ocr <= 32'd0; ek_say <= 2'd0; deneme <= 12'd0; token_say <= 16'd0;
            v2 <= 1'b0; ccs <= 1'b0;
            asama <= A_MBR; sektor <= 32'd0; idx <= 9'd0; ikinci <= 1'b0;
            ptip <= 8'd0; bolum <= 32'd0; imza55 <= 1'b0; imzaAA <= 1'b0; bps_ok <= 1'b0;
            fat16_sifir <= 1'b0; spk <= 8'd0; ayrilmis <= 16'd0; fat_adet <= 8'd0;
            fat_boy <= 32'd0; veri_bas <= 32'd0; kume <= 32'd0; kaydir_say <= 3'd0;
            fat_bas <= 32'd0; dosya_kume <= 32'd0; asama_kayit <= A_MBR; devam <= 1'b0;
            kok_say <= 8'd0; eslesme <= 1'b0; boyut_ok <= 1'b0; son_kayit <= 1'b0;
            bulundu <= 1'b0; aday_kume <= 32'd0;
            baslik_ok <= 1'b0; crc_ok <= 1'b0; kelime <= 24'd0;
            spi_basla <= 1'b0; spi_tx <= 8'hFF; yavas <= 1'b1; sd_cs_n <= 1'b1;
            crc_sifirla <= 1'b0; crc_al <= 1'b0; crc_bayt <= 8'd0;
            w_yaz <= 1'b0; w_adres <= 8'd0; w_veri <= 32'd0;
            yaziliyor <= 1'b0; yaz_bozuldu <= 1'b0;
            durum <= 4'd0; ilk_bayt <= 8'd0;
        end else begin
            spi_basla   <= 1'b0;
            crc_sifirla <= 1'b0;
            crc_al      <= 1'b0;
            w_yaz       <= 1'b0;

            case (st)
                // ---------------- Açılış ----------------
                S_BEKLE: begin
                    sd_cs_n <= 1'b1;
                    bekle   <= bekle + 1'b1;
                    if (bekle[BEKLE_BIT]) begin say <= 4'd0; st <= S_ISIT; end
                end
                S_ISIT: begin                                  // CS=1 iken 80 saat vuruşu
                    spi_tx <= 8'hFF; spi_basla <= 1'b1; spi_donus <= S_ISIT_D; st <= S_SPI;
                end
                S_ISIT_D: begin
                    if (say == 4'd9) begin deneme <= 12'd0; st <= S_C0; end
                    else begin say <= say + 4'd1; st <= S_ISIT; end
                end

                // ---------------- Ortak: bir bayt gönder/al ----------------
                S_SPI: if (spi_bitti) st <= spi_donus;

                // ---------------- Ortak: komut gönder + R1 bekle ----------------
                S_KOMUT: begin
                    sd_cs_n <= 1'b0;
                    spi_tx <= komut_bayt; spi_basla <= 1'b1; spi_donus <= S_KOMUT_D; st <= S_SPI;
                end
                S_KOMUT_D: begin
                    if (say == 4'd6) begin say <= 4'd0; st <= S_R1; end
                    else begin say <= say + 4'd1; st <= S_KOMUT; end
                end
                S_R1: begin
                    spi_tx <= 8'hFF; spi_basla <= 1'b1; spi_donus <= S_R1_D; st <= S_SPI;
                end
                S_R1_D: begin
                    if (!spi_rx[7]) begin r1 <= spi_rx; st <= komut_donus; end
                    else if (say == 4'd15) begin r1 <= 8'hFF; st <= komut_donus; end
                    else begin say <= say + 4'd1; st <= S_R1; end
                end
                S_EK: begin                                    // R1'den sonraki 4 bayt
                    spi_tx <= 8'hFF; spi_basla <= 1'b1; spi_donus <= S_EK_D; st <= S_SPI;
                end
                S_EK_D: begin
                    ocr <= {ocr[23:0], spi_rx};
                    if (ek_say == 2'd3) st <= ek_donus;
                    else begin ek_say <= ek_say + 2'd1; st <= S_EK; end
                end
                S_KAPAT: begin                                 // CS=1 + 1 boş bayt
                    sd_cs_n <= 1'b1;
                    spi_tx <= 8'hFF; spi_basla <= 1'b1; spi_donus <= kapat_donus; st <= S_SPI;
                end

                // ---------------- Kart başlatma ----------------
                S_C0: begin                                    // CMD0: boşta moduna geç
                    komut_no <= 6'd0; komut_arg <= 32'd0; komut_crc <= 8'h95;
                    say <= 4'd0; komut_donus <= S_C0_R; st <= S_KOMUT;
                end
                S_C0_R: begin
                    if (r1 == 8'h01) begin
                        kapat_donus <= S_C8; st <= S_KAPAT;
                    end else if (deneme == 12'd15) begin
                        durum <= 4'd2; st <= S_HATA;           // kart cevap vermiyor
                    end else begin
                        deneme <= deneme + 12'd1; kapat_donus <= S_C0; st <= S_KAPAT;
                    end
                end
                S_C8: begin                                    // CMD8: SD sürüm 2 mi?
                    komut_no <= 6'd8; komut_arg <= 32'h000001AA; komut_crc <= 8'h87;
                    say <= 4'd0; komut_donus <= S_C8_R; st <= S_KOMUT;
                end
                S_C8_R: begin
                    if (r1 == 8'h01) begin
                        ek_say <= 2'd0; ek_donus <= S_C8_EK; st <= S_EK;
                    end else if (r1[2]) begin                  // "geçersiz komut": eski SD (v1)
                        v2 <= 1'b0; deneme <= 12'd0; kapat_donus <= S_A55; st <= S_KAPAT;
                    end else begin
                        durum <= 4'd3; st <= S_HATA;
                    end
                end
                S_C8_EK: begin
                    if (ocr[11:0] == 12'h1AA) begin
                        v2 <= 1'b1; deneme <= 12'd0; kapat_donus <= S_A55; st <= S_KAPAT;
                    end else begin
                        durum <= 4'd3; st <= S_HATA;
                    end
                end
                S_A55: begin                                   // CMD55 (+ACMD41)
                    komut_no <= 6'd55; komut_arg <= 32'd0; komut_crc <= 8'h65;
                    say <= 4'd0; komut_donus <= S_A55_R; st <= S_KOMUT;
                end
                S_A55_R: begin
                    if (r1[7:1] != 7'd0) begin durum <= 4'd3; st <= S_HATA; end
                    else begin kapat_donus <= S_A41; st <= S_KAPAT; end
                end
                S_A41: begin                                   // ACMD41: başlat
                    komut_no <= 6'd41; komut_arg <= v2 ? 32'h40000000 : 32'd0; komut_crc <= 8'h77;
                    say <= 4'd0; komut_donus <= S_A41_R; st <= S_KOMUT;
                end
                S_A41_R: begin
                    if (r1 == 8'h00) begin
                        kapat_donus <= S_C58; st <= S_KAPAT;
                    end else if (r1 == 8'h01 && deneme != 12'd4000) begin
                        deneme <= deneme + 12'd1; kapat_donus <= S_A55; st <= S_KAPAT;
                    end else begin
                        durum <= 4'd3; st <= S_HATA;
                    end
                end
                S_C58: begin                                   // CMD58: SDHC mi? (CCS biti)
                    if (!v2) begin
                        ccs <= 1'b0; st <= S_C16;
                    end else begin
                        komut_no <= 6'd58; komut_arg <= 32'd0; komut_crc <= 8'hFD;
                        say <= 4'd0; komut_donus <= S_C58_R; st <= S_KOMUT;
                    end
                end
                S_C58_R: begin
                    if (r1 != 8'h00) begin durum <= 4'd3; st <= S_HATA; end
                    else begin ek_say <= 2'd0; ek_donus <= S_C58_EK; st <= S_EK; end
                end
                S_C58_EK: begin
                    ccs <= ocr[30];
                    kapat_donus <= ocr[30] ? S_HAZIR : S_C16; st <= S_KAPAT;
                end
                S_C16: begin                                   // CMD16: blok = 512 bayt (eski kartlar)
                    komut_no <= 6'd16; komut_arg <= 32'd512; komut_crc <= 8'h15;
                    say <= 4'd0; komut_donus <= S_C16_R; st <= S_KOMUT;
                end
                S_C16_R: begin
                    if (r1 != 8'h00) begin durum <= 4'd3; st <= S_HATA; end
                    else begin kapat_donus <= S_HAZIR; st <= S_KAPAT; end
                end
                S_HAZIR: begin
                    yavas  <= 1'b0;                            // artık hızlı saat
                    asama  <= A_MBR;
                    sektor <= 32'd0;
                    st     <= S_OKU;
                end

                // ---------------- Bir sektör oku (CMD17) ----------------
                S_OKU: begin
                    komut_no <= 6'd17; komut_arg <= ccs ? sektor : {sektor[22:0], 9'd0};
                    komut_crc <= 8'hFF;
                    say <= 4'd0; komut_donus <= S_OKU_R; st <= S_KOMUT;
                end
                S_OKU_R: begin
                    if (r1 != 8'h00) begin durum <= 4'd7; st <= S_HATA; end
                    else begin token_say <= 16'd0; st <= S_TOKEN; end
                end
                S_TOKEN: begin
                    spi_tx <= 8'hFF; spi_basla <= 1'b1; spi_donus <= S_TOKEN_D; st <= S_SPI;
                end
                S_TOKEN_D: begin
                    if (spi_rx == 8'hFE) begin idx <= 9'd0; st <= S_VERI; end
                    else if (spi_rx != 8'hFF || token_say == 16'hFFFF) begin durum <= 4'd7; st <= S_HATA; end
                    else begin token_say <= token_say + 16'd1; st <= S_TOKEN; end
                end
                S_VERI: begin
                    spi_tx <= 8'hFF; spi_basla <= 1'b1; spi_donus <= S_VERI_D; st <= S_SPI;
                end
                S_VERI_D: begin
                    // ---- Gelen baytı (spi_rx) aşamaya göre işle ----
                    if (idx == 9'd0) ilk_bayt <= spi_rx;
                    case (asama)
                        A_MBR: begin
                            if (idx == 9'd450) ptip <= spi_rx;
                            if (idx == 9'd454) bolum[7:0]   <= spi_rx;
                            if (idx == 9'd455) bolum[15:8]  <= spi_rx;
                            if (idx == 9'd456) bolum[23:16] <= spi_rx;
                            if (idx == 9'd457) bolum[31:24] <= spi_rx;
                            if (idx == 9'd510) imza55 <= (spi_rx == 8'h55);
                            if (idx == 9'd511) imzaAA <= (spi_rx == 8'hAA);
                        end
                        A_VBR: begin
                            if (idx == 9'd11) bps_ok <= (spi_rx == 8'h00);
                            if (idx == 9'd12) bps_ok <= bps_ok && (spi_rx == 8'h02);
                            if (idx == 9'd13) spk <= spi_rx;
                            if (idx == 9'd14) ayrilmis[7:0]  <= spi_rx;
                            if (idx == 9'd15) ayrilmis[15:8] <= spi_rx;
                            if (idx == 9'd16) fat_adet <= spi_rx;
                            if (idx == 9'd22) fat16_sifir <= (spi_rx == 8'h00);
                            if (idx == 9'd23) fat16_sifir <= fat16_sifir && (spi_rx == 8'h00);
                            if (idx == 9'd36) fat_boy[7:0]   <= spi_rx;
                            if (idx == 9'd37) fat_boy[15:8]  <= spi_rx;
                            if (idx == 9'd38) fat_boy[23:16] <= spi_rx;
                            if (idx == 9'd39) fat_boy[31:24] <= spi_rx;
                            if (idx == 9'd44) kume[7:0]   <= spi_rx;
                            if (idx == 9'd45) kume[15:8]  <= spi_rx;
                            if (idx == 9'd46) kume[23:16] <= spi_rx;
                            if (idx == 9'd47) kume[31:24] <= spi_rx;
                            if (idx == 9'd510) imza55 <= (spi_rx == 8'h55);
                            if (idx == 9'd511) imzaAA <= (spi_rx == 8'hAA);
                        end
                        A_KOK: begin
                            if (!son_kayit && !bulundu) begin
                                if (e == 5'd0) begin
                                    if (spi_rx == 8'h00) son_kayit <= 1'b1;   // klasör bitti
                                    eslesme  <= (spi_rx == ad_bayt(4'd0));
                                    boyut_ok <= 1'b1;
                                end else if (e <= 5'd10) begin
                                    eslesme <= eslesme && (spi_rx == ad_bayt(e[3:0]));
                                end else if (e == 5'd11) begin
                                    // klasör (0x10), birim adı (0x08) ve uzun ad (0x0F) kayıtları değil
                                    eslesme <= eslesme && ((spi_rx & 8'h18) == 8'h00);
                                end
                                if (e == 5'd20) aday_kume[23:16] <= spi_rx;
                                if (e == 5'd21) aday_kume[31:24] <= spi_rx;
                                if (e == 5'd26) aday_kume[7:0]   <= spi_rx;
                                if (e == 5'd27) aday_kume[15:8]  <= spi_rx;
                                if (e == 5'd28) boyut_ok <= boyut_ok && (spi_rx == 8'h14);   // 532 = 0x214
                                if (e == 5'd29) boyut_ok <= boyut_ok && (spi_rx == 8'h02);
                                if (e == 5'd30) boyut_ok <= boyut_ok && (spi_rx == 8'h00);
                                if (e == 5'd31 && eslesme && boyut_ok && spi_rx == 8'h00) begin
                                    bulundu    <= 1'b1;
                                    kume       <= {4'h0, aday_kume[27:0]};
                                    dosya_kume <= {4'h0, aday_kume[27:0]};
                                end
                            end
                        end
                        A_DOGRULA: begin
                            if (g < 10'd528) begin crc_bayt <= spi_rx; crc_al <= 1'b1; end
                            if (g < 10'd8 && spi_rx != baslik_bayt(g[2:0])) baslik_ok <= 1'b0;
                            if (g >= 10'd528 && g < 10'd532 && spi_rx != crc_son[{g[1:0], 3'b000} +: 8])
                                crc_ok <= 1'b0;
                        end
                        A_FAT: begin                           // kume'nin FAT kaydı = sonraki küme
                            if (idx[8:2] == kume[6:0]) begin
                                case (idx[1:0])
                                    2'd0: aday_kume[7:0]   <= spi_rx;
                                    2'd1: aday_kume[15:8]  <= spi_rx;
                                    2'd2: aday_kume[23:16] <= spi_rx;
                                    default: aday_kume[31:24] <= spi_rx;
                                endcase
                            end
                        end
                        A_YAZ: begin
                            if (g >= 10'd8 && g < 10'd528) begin
                                case (g[1:0])
                                    2'd0: kelime[7:0]   <= spi_rx;
                                    2'd1: kelime[15:8]  <= spi_rx;
                                    2'd2: kelime[23:16] <= spi_rx;
                                    default: begin
                                        w_veri  <= {spi_rx, kelime};
                                        w_adres <= g[9:2] - 8'd2;
                                        w_yaz   <= 1'b1;
                                    end
                                endcase
                            end
                        end
                        default: ;
                    endcase
                    // ---- sonraki bayt ----
                    if (idx == 9'd511) begin say <= 4'd0; st <= S_CRC1; end
                    else begin idx <= idx + 9'd1; st <= S_VERI; end
                end
                S_CRC1: begin                                  // sektörün 2 baytlık CRC'si (kullanılmaz)
                    spi_tx <= 8'hFF; spi_basla <= 1'b1; spi_donus <= S_CRC1_D; st <= S_SPI;
                end
                S_CRC1_D: begin
                    if (say == 4'd1) begin kapat_donus <= S_SEKTOR_SON; st <= S_KAPAT; end
                    else begin say <= say + 4'd1; st <= S_CRC1; end
                end

                // ---------------- Sektör bitti: sonraki adım ----------------
                S_SEKTOR_SON: begin
                    case (asama)
                        A_MBR: begin
                            if (!(imza55 && imzaAA)) begin durum <= 4'd4; st <= S_HATA; end
                            else begin
                                // 1. bölüm FAT32 ise oradan; değilse kartın başında VBR var say
                                if (!(ptip == 8'h0B || ptip == 8'h0C)) begin
                                    bolum <= 32'd0; sektor <= 32'd0;
                                end else begin
                                    sektor <= bolum;
                                end
                                asama <= A_VBR; st <= S_OKU;
                            end
                        end
                        A_VBR: begin
                            if (!(imza55 && imzaAA && bps_ok && fat16_sifir && spk_ok &&
                                  (fat_adet == 8'd1 || fat_adet == 8'd2) && kume >= 32'd2)) begin
                                durum <= 4'd4; st <= S_HATA;
                            end else begin
                                st <= S_H1;
                            end
                        end
                        A_KOK: begin
                            if (bulundu) begin
                                asama <= A_DOGRULA; st <= S_KL1;
                            end else if (son_kayit) begin
                                durum <= 4'd5; st <= S_HATA;
                            end else begin
                                st <= S_SONRAKI;               // klasörün sonraki sektörü
                            end
                        end
                        A_DOGRULA: begin
                            if (!ikinci) begin
                                ikinci <= 1'b1; st <= S_SONRAKI;
                            end else if (baslik_ok && crc_ok) begin
                                kume <= dosya_kume;            // dosyanın başına dön, bu kez yaz
                                asama <= A_YAZ; st <= S_KL1;
                            end else begin
                                durum <= 4'd6; st <= S_HATA;
                            end
                        end
                        A_YAZ: begin
                            if (!ikinci) begin
                                ikinci <= 1'b1; st <= S_SONRAKI;
                            end else begin
                                yaziliyor <= 1'b0;
                                durum <= 4'd1; st <= S_BITTI;  // SD karttan yüklendi
                            end
                        end
                        A_FAT: begin                           // sonraki küme okundu
                            asama <= asama_kayit;
                            if (aday_kume[27:0] < 28'd2 || aday_kume[27:0] >= 28'hFFFFFF8) begin
                                // zincir bitti: klasörde dosya yok / dosya beklenenden kısa
                                durum <= (asama_kayit == A_KOK) ? 4'd5 : 4'd6;
                                st <= S_HATA;
                            end else begin
                                kume  <= {4'h0, aday_kume[27:0]};
                                devam <= 1'b1;
                                st    <= S_KL1;
                            end
                        end
                        default: st <= S_HATA;
                    endcase
                end

                // Aynı kümede sonraki sektör; küme bittiyse FAT'tan sonraki kümeyi bul
                S_SONRAKI: begin
                    if (kok_say != spk - 8'd1) begin
                        kok_say <= kok_say + 8'd1; sektor <= sektor + 32'd1; st <= S_OKU;
                    end else begin
                        asama_kayit <= asama; asama <= A_FAT;
                        sektor <= fat_bas + {7'd0, kume[31:7]};   // her FAT sektöründe 128 kayıt
                        st <= S_OKU;
                    end
                end

                // ---------------- Adres hesapları ----------------
                // veri_bas = bölüm + ayrılmış + fat_adet * fat_boy
                S_H1: begin
                    veri_bas <= bolum + {16'd0, ayrilmis};
                    fat_bas  <= bolum + {16'd0, ayrilmis};
                    st <= S_H2;
                end
                S_H2: begin veri_bas <= veri_bas + fat_boy; st <= S_H3; end
                S_H3: begin
                    if (fat_adet == 8'd2) veri_bas <= veri_bas + fat_boy;
                    st <= S_KL1;                               // kök klasör kümesinin sektörü
                end
                // sektor = veri_bas + (kume - 2) * spk
                S_KL1: begin bolum <= kume - 32'd2; kaydir_say <= 3'd0; st <= S_KL2; end
                S_KL2: begin
                    if (kaydir_say != spk_log) begin
                        bolum <= {bolum[30:0], 1'b0}; kaydir_say <= kaydir_say + 3'd1;
                    end else begin
                        sektor  <= veri_bas + bolum;
                        kok_say <= 8'd0;
                        devam   <= 1'b0;
                        if (!devam) begin                      // bir aşamanın ilk kümesi
                            case (asama)
                                A_VBR: begin
                                    asama <= A_KOK; son_kayit <= 1'b0; bulundu <= 1'b0;
                                end
                                A_DOGRULA: begin
                                    ikinci <= 1'b0; baslik_ok <= 1'b1; crc_ok <= 1'b1;
                                    crc_sifirla <= 1'b1;
                                end
                                A_YAZ: begin
                                    ikinci <= 1'b0; yaziliyor <= 1'b1;
                                end
                                default: ;
                            endcase
                        end
                        st <= S_OKU;
                    end
                end

                S_BITTI: begin sd_cs_n <= 1'b1; end
                S_HATA: begin
                    sd_cs_n <= 1'b1;
                    if (yaziliyor) begin yaziliyor <= 1'b0; yaz_bozuldu <= 1'b1; end
                end
                default: st <= S_HATA;
            endcase
        end
    end

endmodule

`default_nettype wire
