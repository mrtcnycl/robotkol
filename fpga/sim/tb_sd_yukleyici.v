// =============================================================================
// SADECE SİMÜLASYON: sd_agirlik_yukleyici testi.
// Sahte SD kart modeline bağlar, yüklemenin bitmesini bekler, belleğe yazılan
// kelimeleri beklenen ağırlıklarla (beklenen.hex) karşılaştırır.
// Çıktı satırları tools/sd_sim_testi.py tarafından okunur.
// =============================================================================
`timescale 1ns/1ps
module tb_sd_yukleyici;
    reg clk = 0, rst_n = 0;
    always #19.84 clk = ~clk;                   // 25.2 MHz

    wire sclk, mosi, cs_n, miso;
    wire w_yaz, gecerli;
    wire [7:0] w_adres;
    wire [31:0] w_veri;
    wire [3:0] durum;

    sd_agirlik_yukleyici #(.YAVAS_YARIM(7), .HIZLI_YARIM(3), .BEKLE_BIT(8)) dut (
        .clk(clk), .rst_n(rst_n),
        .sd_sclk(sclk), .sd_mosi(mosi), .sd_cs_n(cs_n), .sd_miso(miso),
        .w_yaz(w_yaz), .w_adres(w_adres), .w_veri(w_veri), .agirlik_gecerli(gecerli),
        .durum(durum)
    );

    sd_kart_model kart (.sclk(sclk), .mosi(mosi), .cs_n(cs_n), .miso(miso));

    reg [31:0] beklenen [0:129];
    reg [31:0] yazilan  [0:255];
    reg        yazildi  [0:255];
    integer i, yazma_sayisi, hata, gecersiz_vurus;

    initial begin
        $readmemh("beklenen.hex", beklenen);
        for (i = 0; i < 256; i = i + 1) yazildi[i] = 0;
        yazma_sayisi = 0; gecersiz_vurus = 0;
    end

    always @(posedge clk) begin
        if (w_yaz) begin
            yazilan[w_adres] <= w_veri;
            yazildi[w_adres] <= 1;
            yazma_sayisi = yazma_sayisi + 1;
        end
        if (!gecerli) gecersiz_vurus = gecersiz_vurus + 1;
    end

    initial begin
        #200 rst_n = 1;
        wait (durum != 0);
        #2000;
        hata = 0;
        if (durum == 1) begin
            for (i = 0; i < 130; i = i + 1)
                if (!yazildi[i] || yazilan[i] !== beklenen[i]) hata = hata + 1;
        end
        $display("SONUC durum=%0d yazma=%0d hatali_kelime=%0d gecerli=%0d gecersiz_vurus=%0d sure_us=%0d",
                 durum, yazma_sayisi, hata, gecerli, gecersiz_vurus, $time / 1000);
        $finish;
    end

    initial begin
        #400_000_000;
        $display("SONUC zaman_asimi durum=%0d st=%0d", durum, dut.st);
        $finish;
    end
endmodule
