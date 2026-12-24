// =============================================================================
// Modül: top_usb_v2  (HDMI'SIZ, BOL RAM'Lİ, SD-OPTİMİZE ANA SİSTEM SÜRÜMÜ)
// Hedef : Tang Nano 9K (GW1NR-LV9QN88PC6/I5)
//
// top_v2'den farkları:
//   1) HDMI (vga_timing, osd_renderer, tmds_encoder, hdmi_tx) TAMAMEN KALDIRILDI.
//   2) Ping-pong çift kare tamponu (24 BSRAM) yerine TEK 160x120 USB tamponu
//      (frame_buffer_tek_bram, 10-12 BSRAM) -> 12-14 BSRAM (~%50) ve ~%20 mantık BOŞALDI!
//   3) SD kart okuyucu 2x hızlandırıldı (6.3 MHz SPI, ~41 ms açılış) + USB 'R' (0x52)
//      komutuyla kartı sıfırlamadan/sökmeden SD karttan ağırlık yeniden okuma eklendi.
//   4) Açılışta YENİ yöntem (sinir ağı) seçili başlar (yine 'E'/'N' ile değişebilir).
//   5) Orijinal v1 ve v2 dosyalarına HİÇ DOKUNULMADI.
// =============================================================================
`default_nettype none

`include "abl_param.vh"

module top_ablasyon (
    input  wire       clk_27m,
    input  wire       btn_s1_n,
    input  wire       btn_s2_n,
    output wire [5:0] led,

    // USB-UART (BL702 Köprüsü: Pin 18 = RX, Pin 17 = TX)
    input  wire       uart_rx,
    output wire       uart_tx,

    // OV7670 Kamera Arayüzü
    output wire       cam_sioc,
    inout  wire       cam_siod,
    input  wire       cam_vsync,
    input  wire       cam_href,
    input  wire       cam_pclk,
    output wire       cam_xclk,
    output wire       cam_rst_n,
    output wire       cam_pwdn,
    input  wire [7:0] cam_data,

    // Kart üstü microSD yuvası (SPI modu) - ağırlıklar AGIRLIK.BIN'den okunur
    output wire       sd_sclk,
    output wire       sd_mosi,
    output wire       sd_cs_n,
    input  wire       sd_miso
);

    wire rst_n = btn_s1_n;

    // -------------------------------------------------------------------------
    // 1. Saat Üretimi (rPLL + CLKDIV5 -> 25.2 MHz piksel/sistem saati)
    // -------------------------------------------------------------------------
    wire clk_tmds_unused;
    wire clk_pix;
    wire pll_lock;
    wire video_rst_n = rst_n & pll_lock;

    clock_pll u_clock_pll (
        .clk_27m (clk_27m),
        .rst_n   (rst_n),
        .clk_tmds(clk_tmds_unused),
        .clk_pix (clk_pix),
        .pll_lock(pll_lock)
    );

    // -------------------------------------------------------------------------
    // 2. OV7670 Sabit Kontrol Pinleri ve XCLK Üretimi (12.6 MHz = 25.2 MHz / 2)
    // -------------------------------------------------------------------------
    assign cam_rst_n = 1'b1;
    assign cam_pwdn  = 1'b0;

    reg xclk_div;
    always @(posedge clk_pix or negedge video_rst_n) begin
        if (!video_rst_n) begin
            xclk_div <= 1'b0;
        end else begin
            xclk_div <= ~xclk_div;
        end
    end
    assign cam_xclk = xclk_div;

    // -------------------------------------------------------------------------
    // 3. S2 Butonu Ark Önleyici
    // -------------------------------------------------------------------------
    wire s2_level;
    wire s2_pressed;

    debounce #(
        .CLK_FREQ_HZ(27_000_000),
        .DEBOUNCE_MS(20)
    ) u_debounce_s2 (
        .clk        (clk_27m),
        .rst_n      (rst_n),
        .btn_in_n   (btn_s2_n),
        .btn_level  (s2_level),
        .btn_pressed(s2_pressed)
    );

    reg s2_degis_27;
    always @(posedge clk_27m or negedge rst_n) begin
        if (!rst_n) begin
            s2_degis_27 <= 1'b0;
        end else if (s2_pressed) begin
            s2_degis_27 <= ~s2_degis_27;
        end
    end

    // -------------------------------------------------------------------------
    // 4. OV7670 SCCB Başlatma Kontrolcüsü
    // -------------------------------------------------------------------------
    wire cam_init_done;

    ov7670_controller #(
        .CLK_FREQ_HZ(27_000_000)
    ) u_ov7670_ctrl (
        .clk      (clk_27m),
        .rst_n    (rst_n),
        .init_done(cam_init_done),
        .cam_sioc (cam_sioc),
        .cam_siod (cam_siod)
    );

    // -------------------------------------------------------------------------
    // 5. OV7670 DVP Görüntü Yakalayıcı (Senkron + Medyan Gürültü Filtreli)
    // -------------------------------------------------------------------------
    wire        pixel_valid;
    wire [8:0]  pixel_x;
    wire [7:0]  pixel_y;
    wire [7:0]  pixel_y8;
    wire        frame_start;
    wire        frame_done;
    wire        fb_we;
    wire [14:0] fb_addr;
    wire [7:0]  fb_wdata;
    wire [7:0]  avg_luma;
    wire        vsync_toggle;
    wire        pclk_toggle;

    dvp_capture u_dvp_capture (
        .clk         (clk_pix),
        .rst_n       (video_rst_n),
        .cam_pclk    (cam_pclk),
        .cam_vsync   (cam_vsync),
        .cam_href    (cam_href),
        .cam_data    (cam_data),
        .pixel_valid (pixel_valid),
        .pixel_x     (pixel_x),
        .pixel_y     (pixel_y),
        .pixel_y8    (pixel_y8),
        .frame_start (frame_start),
        .frame_done  (frame_done),
        .fb_we       (fb_we),
        .fb_addr     (fb_addr),
        .fb_wdata    (fb_wdata),
        .avg_luma    (avg_luma),
        .vsync_toggle(vsync_toggle),
        .pclk_toggle (pclk_toggle)
    );

    // -------------------------------------------------------------------------
    // 6. USB-UART Köprüsü (v3: HIL + 160x120/80x60 USB görüntü + 'R' SD yenile)
    // -------------------------------------------------------------------------
    wire        hil_active;
    wire        hil_pixel_valid;
    wire [8:0]  hil_pixel_x;
    wire [7:0]  hil_pixel_y;
    wire [7:0]  hil_pixel_y8;
    wire        hil_frame_start;
    wire        hil_frame_done;
    wire        hil_fb_we;
    wire [14:0] hil_fb_addr;
    wire [7:0]  hil_fb_wdata;
    wire        dump_active;
    wire [12:0] dump_fb_addr;
    wire [7:0]  fb_rd_data;

    wire        pupil_valid;
    wire [8:0]  pupil_x;
    wire [7:0]  pupil_y;
    wire [7:0]  active_thresh;
    wire [8:0]  core_x;
    wire [7:0]  core_y;
    wire        glint_valid;
    wire [8:0]  glint_x;
    wire [7:0]  glint_y;

    reg         stream_active;
    wire        yontem_yeni;
    wire        uart_yontem_ayarla;
    wire        uart_yontem_deger;
    wire        uart_sd_yeniden_oku;
    wire        uart_w_busy, uart_w_yaz;
    wire [7:0]  uart_w_adres;
    wire [31:0] uart_w_veri;
    wire [3:0]  sd_durum;
    wire [31:0] sd_teshis;

    uart_hil_bridge_v3 #(
        .CLK_DIV(27)
    ) u_uart_hil_bridge (
        .yontem_yeni    (yontem_yeni),
        .yontem_ayarla  (uart_yontem_ayarla),
        .yontem_deger   (uart_yontem_deger),
        .sd_bilgi       ({4'hA, sd_durum}),
        .sd_teshis      (sd_teshis),
        .sd_yeniden_oku (uart_sd_yeniden_oku),
        .uart_w_busy    (uart_w_busy),
        .uart_w_yaz     (uart_w_yaz),
        .uart_w_adres   (uart_w_adres),
        .uart_w_veri    (uart_w_veri),
        .clk            (clk_pix),
        .rst_n          (video_rst_n),
        .uart_rx        (uart_rx),
        .uart_tx        (uart_tx),
        .hil_active     (hil_active),
        .hil_pixel_valid(hil_pixel_valid),
        .hil_pixel_x    (hil_pixel_x),
        .hil_pixel_y    (hil_pixel_y),
        .hil_pixel_y8   (hil_pixel_y8),
        .hil_frame_start(hil_frame_start),
        .hil_frame_done (hil_frame_done),
        .hil_fb_we      (hil_fb_we),
        .hil_fb_addr    (hil_fb_addr),
        .hil_fb_wdata   (hil_fb_wdata),
        .dump_active    (dump_active),
        .dump_fb_addr   (dump_fb_addr),
        .dump_fb_data   (fb_rd_data),
        .cam_init_done  (cam_init_done),
        .stream_active  (stream_active),
        .pupil_valid    (pupil_valid),
        .pupil_x        (pupil_x),
        .pupil_y        (pupil_y),
        .core_x         (core_x),
        .core_y         (core_y),
        .active_thresh  (active_thresh),
        .glint_valid    (glint_valid)
    );

    wire        eff_pixel_valid = hil_active ? hil_pixel_valid : pixel_valid;
    wire [8:0]  eff_pixel_x     = hil_active ? hil_pixel_x     : pixel_x;
    wire [7:0]  eff_pixel_y     = hil_active ? hil_pixel_y     : pixel_y;
    wire [7:0]  eff_pixel_y8    = hil_active ? hil_pixel_y8    : pixel_y8;
    wire        eff_frame_start = hil_active ? hil_frame_start : frame_start;
    wire        eff_frame_done  = hil_active ? hil_frame_done  : frame_done;
    wire        eff_fb_we       = hil_active ? hil_fb_we       : fb_we;
    wire [14:0] eff_fb_addr     = hil_active ? hil_fb_addr     : fb_addr;
    wire [7:0]  eff_fb_wdata    = hil_active ? hil_fb_wdata    : fb_wdata;

    // -------------------------------------------------------------------------
    // 7. Göz Bebeği Tespiti: ESKİ + YENİ (4 aday + sinir ağı + hızlı SD yükleyici)
    // -------------------------------------------------------------------------
    wire        eski_valid;
    wire [8:0]  eski_x, eski_core_x;
    wire [7:0]  eski_y, eski_core_y;

    wire        a_gecerli;
    wire [8:0]  a_x;
    wire [7:0]  a_y, a_c, a_max2, a_p0, a_ymin, a_ymax, a_alt, a_kas;
    wire [7:0]  a_kc, a_kmax2, a_kmin, a_kmax, a_alt3;

    pupil_detector_abl #(.SEKIL(`ABL_SEKIL)) u_pupil_detector (
        .clk          (clk_pix),
        .rst_n        (video_rst_n),
        .pixel_valid  (eff_pixel_valid),
        .pixel_x      (eff_pixel_x),
        .pixel_y      (eff_pixel_y),
        .pixel_y8     (eff_pixel_y8),
        .frame_start  (eff_frame_start),
        .frame_done   (eff_frame_done),
        .pupil_valid  (eski_valid),
        .pupil_x      (eski_x),
        .pupil_y      (eski_y),
        .active_thresh(active_thresh),
        .core_x       (eski_core_x),
        .core_y       (eski_core_y),
        .glint_valid  (glint_valid),
        .glint_x      (glint_x),
        .glint_y      (glint_y),
        .aday_gecerli (a_gecerli),
        .aday_x       (a_x),
        .aday_y       (a_y),
        .aday_c_disc  (a_c),
        .aday_max2    (a_max2),
        .aday_p0      (a_p0),
        .aday_yan_min (a_ymin),
        .aday_yan_max (a_ymax),
        .aday_alt     (a_alt),
        .aday_kas_alti(a_kas),
        .aday_k_disc  (a_kc),
        .aday_k_max2  (a_kmax2),
        .aday_k_min   (a_kmin),
        .aday_k_max   (a_kmax),
        .aday_alt3    (a_alt3)
    );

    wire         c_hazir;
    wire [3:0]   c_dolu;
    wire [47:0]  c_puan, c_bpuan;
    wire [35:0]  c_x;
    wire [31:0]  c_y;
    wire [351:0] c_ham;

    aday_secici_abl #(.SIMETRI(`ABL_SIMETRI)) u_aday_secici (
        .clk(clk_pix), .rst_n(video_rst_n),
        .frame_start(eff_frame_start), .frame_done(eff_frame_done),
        .aday_gecerli(a_gecerli), .aday_x(a_x), .aday_y(a_y),
        .aday_c_disc(a_c), .aday_max2(a_max2), .aday_p0(a_p0),
        .aday_yan_min(a_ymin), .aday_yan_max(a_ymax), .aday_alt(a_alt), .aday_kas_alti(a_kas),
        .aday_k_disc(a_kc), .aday_k_max2(a_kmax2), .aday_k_min(a_kmin), .aday_k_max(a_kmax),
        .aday_alt3(a_alt3),
        .cikis_hazir(c_hazir), .cikis_dolu(c_dolu), .cikis_puan(c_puan), .cikis_bpuan(c_bpuan),
        .cikis_x(c_x), .cikis_y(c_y), .cikis_ham(c_ham)
    );

    // USB 'R' komutuyla temiz 4 vuruşluk SD sıfırlama darbesi (kamerayı etkilemez)
    reg [2:0] sd_rst_say;
    reg       sd_rst_n_r;
    always @(posedge clk_pix or negedge video_rst_n) begin
        if (!video_rst_n) begin
            sd_rst_say <= 3'd0;
            sd_rst_n_r <= 1'b0;
        end else if (uart_sd_yeniden_oku) begin
            sd_rst_say <= 3'd4;
            sd_rst_n_r <= 1'b0;
        end else if (sd_rst_say != 3'd0) begin
            sd_rst_say <= sd_rst_say - 3'd1;
            sd_rst_n_r <= 1'b0;
        end else begin
            sd_rst_n_r <= 1'b1;
        end
    end

    wire        sd_w_yaz, sd_gecerli;
    wire [7:0]  sd_w_adres;
    wire [31:0] sd_w_veri;

    // 2x hızlı SD okuma: 6.3 MHz SPI (HIZLI_YARIM=1), ~41 ms açılış (BEKLE_BIT=20)
    sd_agirlik_yukleyici #(
        .YAVAS_YARIM(63),
        .HIZLI_YARIM(1),
        .BEKLE_BIT  (20)
    ) u_sd_yukleyici (
        .clk(clk_pix), .rst_n(sd_rst_n_r),
        .sd_sclk(sd_sclk), .sd_mosi(sd_mosi), .sd_cs_n(sd_cs_n), .sd_miso(sd_miso),
        .w_yaz(sd_w_yaz), .w_adres(sd_w_adres), .w_veri(sd_w_veri),
        .agirlik_gecerli(sd_gecerli), .durum(sd_durum), .teshis(sd_teshis)
    );

    wire        n_hazir, n_bulundu;
    wire [8:0]  n_x;
    wire [7:0]  n_y;
    wire [31:0] n_z;

    wire        uart_w_sel  = uart_w_busy || uart_w_yaz;
    wire        w_yaz_eff   = uart_w_sel ? uart_w_yaz   : sd_w_yaz;
    wire [7:0]  w_adres_eff = uart_w_sel ? uart_w_adres : sd_w_adres;
    wire [31:0] w_veri_eff  = uart_w_sel ? uart_w_veri  : sd_w_veri;
    wire        w_gec_eff   = !uart_w_sel && sd_gecerli;

    sinir_agi_abl #(
        .AGIRLIK_DOSYASI("agirlik.hex"),
        .W_BIT(`ABL_W_BIT),
        .KOYULUK(`ABL_KOYULUK),
        .KAFES(`ABL_KAFES),
        .C_GAP(`ABL_C_GAP),
        .KAFES_W(`ABL_KAFES_W)
    ) u_sinir_agi (
        .clk(clk_pix), .rst_n(video_rst_n),
        .basla(c_hazir), .aday_dolu(c_dolu), .aday_puan(c_puan), .aday_bpuan(c_bpuan),
        .aday_x(c_x), .aday_y(c_y), .aday_ham(c_ham),
        .agirlik_gecerli(w_gec_eff), .w_yaz(w_yaz_eff), .w_adres(w_adres_eff), .w_veri(w_veri_eff),
        .yeni_hazir(n_hazir), .yeni_bulundu(n_bulundu),
        .yeni_x(n_x), .yeni_y(n_y), .yeni_z(n_z)
    );

    reg        yeni_valid_r;
    reg [8:0]  yeni_x_r;
    reg [7:0]  yeni_y_r;

    // Canlı kamera için 2-karelik anlık sıçrama & tek-kare parazit süzgeci
    // (HIL modunda baypas edilir -> tek karelik HIL testi %100 ham ve bit-birebir kalır)
    reg        kilit_var;
    reg [8:0]  kilit_x;
    reg [7:0]  kilit_y;
    reg        bek_var;
    reg [8:0]  bek_x;
    reg [7:0]  bek_y;
    reg        yok_say;

    wire [8:0] dx_kilit    = (n_x >= kilit_x) ? (n_x - kilit_x) : (kilit_x - n_x);
    wire [7:0] dy_kilit    = (n_y >= kilit_y) ? (n_y - kilit_y) : (kilit_y - n_y);
    wire       yakin_kilit = (dx_kilit <= 9'd24) && (dy_kilit <= 8'd20);

    wire [8:0] dx_bek      = (n_x >= bek_x)   ? (n_x - bek_x)   : (bek_x - n_x);
    wire [7:0] dy_bek      = (n_y >= bek_y)   ? (n_y - bek_y)   : (bek_y - n_y);
    wire       yakin_bek   = (dx_bek <= 9'd18) && (dy_bek <= 8'd16);

    always @(posedge clk_pix or negedge video_rst_n) begin
        if (!video_rst_n) begin
            yeni_valid_r <= 1'b0;
            yeni_x_r     <= 9'd160;
            yeni_y_r     <= 8'd144;
            kilit_var    <= 1'b0;
            kilit_x      <= 9'd160;
            kilit_y      <= 8'd144;
            bek_var      <= 1'b0;
            bek_x        <= 9'd160;
            bek_y        <= 8'd144;
            yok_say      <= 1'b0;
        end else begin
            if (hil_active) begin
                kilit_var <= 1'b0;
                bek_var   <= 1'b0;
                yok_say   <= 1'b0;
            end
            if (n_hazir) begin
                // Ham çıkış (HIL için)
                yeni_valid_r <= n_bulundu;
                if (n_bulundu) begin
                    yeni_x_r <= n_x;
                    yeni_y_r <= n_y;
                end

                // Canlı 2-karelik sıçrama & titreme önleyici
                if (!hil_active) begin
                    if (n_bulundu) begin
                        yok_say <= 1'b0;
                        if (kilit_var && yakin_kilit) begin
                            // Normal takip: 0 gecikme ile hemen güncelle
                            kilit_x <= n_x;
                            kilit_y <= n_y;
                            bek_var <= 1'b0;
                        end else if (bek_var && yakin_bek) begin
                            // 2 ardışık kare aynı yeni yerde -> kilidi taşı / kur
                            kilit_var <= 1'b1;
                            kilit_x   <= n_x;
                            kilit_y   <= n_y;
                            bek_var   <= 1'b0;
                        end else begin
                            // 1. kare sıçrama veya ilk kilit: beklemede tut, anlık atlamayı bastır
                            bek_var <= 1'b1;
                            bek_x   <= n_x;
                            bek_y   <= n_y;
                        end
                    end else begin
                        bek_var <= 1'b0;
                        if (kilit_var) begin
                            if (yok_say) begin
                                kilit_var <= 1'b0;
                                yok_say   <= 1'b0;
                            end else begin
                                yok_say   <= 1'b1;
                            end
                        end else begin
                            yok_say <= 1'b0;
                        end
                    end
                end
            end
        end
    end

    wire       yeni_valid_out = hil_active ? yeni_valid_r : kilit_var;
    wire [8:0] yeni_x_out     = hil_active ? yeni_x_r     : kilit_x;
    wire [7:0] yeni_y_out     = hil_active ? yeni_y_r     : kilit_y;

    reg       yontem_r;
    always @(posedge clk_pix or negedge video_rst_n) begin
        if (!video_rst_n) begin
            yontem_r <= 1'b1;   // HDMI'sız ana sürümde açılışta doğrudan YENİ yöntem
        end else if (uart_yontem_ayarla) begin
            yontem_r <= uart_yontem_deger; // S2 (JTAGSEL_N) yerine yalnızca güvenilir USB 'N'/'E'
        end
    end
    assign yontem_yeni = yontem_r;

    assign pupil_valid = yontem_yeni ? yeni_valid_out : eski_valid;
    assign pupil_x     = yontem_yeni ? yeni_x_out     : eski_x;
    assign pupil_y     = yontem_yeni ? yeni_y_out     : eski_y;
    assign core_x      = yontem_yeni ? yeni_x_out     : eski_core_x;
    assign core_y      = yontem_yeni ? yeni_y_out     : eski_core_y;

    // -------------------------------------------------------------------------
    // 8. 80x60 @ 8-bit Ping-Pong Çift Tamponlu USB Kare Tamponu (~6-8 BSRAM -> 16+ BSRAM BOŞ!)
    //    Kamera kesintisiz 30 FPS Bank A'ya yazarken USB kesintisiz ~18 FPS Bank B'den okur!
    // -------------------------------------------------------------------------
    reg swap_pending;
    always @(posedge clk_pix or negedge video_rst_n) begin
        if (!video_rst_n) begin
            swap_pending <= 1'b0;
        end else if (eff_frame_done && dump_active) begin
            swap_pending <= 1'b1;
        end else if (!dump_active && swap_pending) begin
            swap_pending <= 1'b0;
        end
    end

    wire fb_swap_trig = (eff_frame_done && !dump_active) || (!dump_active && swap_pending);

    wire        pp_we   = eff_pixel_valid && (eff_pixel_x[1:0] == 2'b00) && (eff_pixel_y[1:0] == 2'b00) &&
                          (eff_pixel_x < 9'd320) && (eff_pixel_y < 8'd240);
    wire [5:0]  pp_y60  = eff_pixel_y[7:2];
    wire [6:0]  pp_x80  = eff_pixel_x[8:2];
    wire [12:0] pp_addr = ({1'b0, pp_y60, 6'd0} + {3'd0, pp_y60, 4'd0}) + {6'd0, pp_x80};

    frame_buffer_pp80_bram u_frame_buffer (
        .clk       (clk_pix),
        .rst_n     (video_rst_n),
        .frame_done(fb_swap_trig),
        .wr_en     (pp_we),
        .wr_addr   (pp_addr),
        .wr_data   (eff_pixel_y8),
        .rd_addr   (dump_fb_addr),
        .rd_data   (fb_rd_data)
    );

    always @(posedge clk_pix or negedge video_rst_n) begin
        if (!video_rst_n) begin
            stream_active <= 1'b0;
        end else if (eff_fb_we) begin
            stream_active <= 1'b1;
        end
    end

    // -------------------------------------------------------------------------
    // 9. LED Tanılama Çıkışları (Aktif Düşük, Bank 3 = LVCMOS18)
    // -------------------------------------------------------------------------
    assign led = ~{
        yontem_yeni,    // LED[5]: YANIK = YENİ yöntem seçili
        pupil_valid,    // LED[4]: Göz bebeği tespit edildi
        stream_active,  // LED[3]: Görüntü akışı aktif
        vsync_toggle,   // LED[2]: VSYNC kare sayacı
        pclk_toggle,    // LED[1]: PCLK aktivitesi
        cam_init_done   // LED[0]: SCCB ayarları tamamlandı
    };

endmodule

`default_nettype wire
