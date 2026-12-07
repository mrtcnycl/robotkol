// =============================================================================
// Testbench: tb_aday_secici
// pupil_detector_v2 + aday_secici + sinir_agi modüllerini, gerçek FPGA'daki HIL köprüsünün
// (uart_hil_bridge.v) verdiği piksel akışının aynısıyla besler.
// Kareler sim_kareler.hex dosyasından okunur (tools/verilog_test_aday.py hazırlar).
// Her karenin sonunda eski yöntemin çıkışları ve yeni modülün 4 adayı
// sim_cikis.txt dosyasına yazılır; Python bunları kendi sonuçlarıyla karşılaştırır.
// =============================================================================
`timescale 1ns/1ps
`default_nettype none

module tb_aday_secici;

    parameter integer KARE_SAYISI = 12;
    parameter integer BOSLUK      = 9;     // iki bayt arası boş saat vuruşu (HIL'de ~270)
    localparam integer KARE_BAYT  = 40960; // 160 satır x 256 sütun

    reg clk = 1'b0;
    always #20 clk = ~clk;                 // 25 MHz

    reg        rst_n       = 1'b0;
    reg        pixel_valid = 1'b0;
    reg [8:0]  pixel_x     = 9'd287;
    reg [7:0]  pixel_y     = 8'd64;
    reg [7:0]  pixel_y8    = 8'd0;
    reg        frame_start = 1'b0;
    reg        frame_done  = 1'b0;

    reg [7:0] bellek [0:KARE_SAYISI*KARE_BAYT-1];

    // --- Test edilen modüller ---
    wire       pupil_valid, glint_valid;
    wire [8:0] pupil_x, core_x, glint_x;
    wire [7:0] pupil_y, core_y, glint_y, active_thresh;
    wire       a_gecerli;
    wire [8:0] a_x;
    wire [7:0] a_y, a_c, a_max2, a_p0, a_ymin, a_ymax, a_alt, a_kas;
    wire [7:0] a_kc, a_kmax2, a_kmin, a_kmax, a_alt3;

    pupil_detector_v2 u_pd (
        .clk(clk), .rst_n(rst_n),
        .pixel_valid(pixel_valid), .pixel_x(pixel_x), .pixel_y(pixel_y), .pixel_y8(pixel_y8),
        .frame_start(frame_start), .frame_done(frame_done),
        .pupil_valid(pupil_valid), .pupil_x(pupil_x), .pupil_y(pupil_y),
        .active_thresh(active_thresh), .core_x(core_x), .core_y(core_y),
        .glint_valid(glint_valid), .glint_x(glint_x), .glint_y(glint_y),
        .aday_gecerli(a_gecerli), .aday_x(a_x), .aday_y(a_y),
        .aday_c_disc(a_c), .aday_max2(a_max2), .aday_p0(a_p0),
        .aday_yan_min(a_ymin), .aday_yan_max(a_ymax), .aday_alt(a_alt), .aday_kas_alti(a_kas),
        .aday_k_disc(a_kc), .aday_k_max2(a_kmax2), .aday_k_min(a_kmin), .aday_k_max(a_kmax),
        .aday_alt3(a_alt3)
    );

    wire         c_hazir;
    wire [3:0]   c_dolu;
    wire [47:0]  c_puan, c_bpuan;
    wire [35:0]  c_x;
    wire [31:0]  c_y;
    wire [351:0] c_ham;

    aday_secici u_as (
        .clk(clk), .rst_n(rst_n), .frame_start(frame_start), .frame_done(frame_done),
        .aday_gecerli(a_gecerli), .aday_x(a_x), .aday_y(a_y),
        .aday_c_disc(a_c), .aday_max2(a_max2), .aday_p0(a_p0),
        .aday_yan_min(a_ymin), .aday_yan_max(a_ymax), .aday_alt(a_alt), .aday_kas_alti(a_kas),
        .aday_k_disc(a_kc), .aday_k_max2(a_kmax2), .aday_k_min(a_kmin), .aday_k_max(a_kmax),
        .aday_alt3(a_alt3),
        .cikis_hazir(c_hazir), .cikis_dolu(c_dolu), .cikis_puan(c_puan), .cikis_bpuan(c_bpuan),
        .cikis_x(c_x), .cikis_y(c_y), .cikis_ham(c_ham)
    );

    // Yeni yöntem 2. parça: sinir ağı (ağırlıklar agirlik.hex dosyasından)
    wire        n_hazir, n_bulundu;
    wire [8:0]  n_x;
    wire [7:0]  n_y;
    wire [31:0] n_z;

    sinir_agi #(.AGIRLIK_DOSYASI("agirlik.hex")) u_na (
        .clk(clk), .rst_n(rst_n),
        .basla(c_hazir), .aday_dolu(c_dolu), .aday_puan(c_puan), .aday_bpuan(c_bpuan),
        .aday_x(c_x), .aday_y(c_y), .aday_ham(c_ham),
        .agirlik_gecerli(1'b1), .w_yaz(1'b0), .w_adres(8'd0), .w_veri(32'd0),
        .yeni_hazir(n_hazir), .yeni_bulundu(n_bulundu),
        .yeni_x(n_x), .yeni_y(n_y), .yeni_z(n_z)
    );

    integer f, k, b, j, s, h, bekle;

    initial begin
        $readmemh("sim_kareler.hex", bellek);
        // BSRAM simülasyonda başta 'x' olur; Python modeliyle aynı olsun diye 0 yapılır
        for (j = 0; j < 2048; j = j + 1) u_pd.line_buf[j] = 8'd0;
        f = $fopen("sim_cikis.txt", "w");

        repeat (5) @(posedge clk);
        rst_n = 1'b1;
        repeat (5) @(posedge clk);

        for (k = 0; k < KARE_SAYISI; k = k + 1) begin
            // 0x5A 0xA5 alındığında HIL köprüsünün yaptığı
            @(posedge clk);
            frame_start <= 1'b1; pixel_x <= 9'd287; pixel_y <= 8'd64;
            @(posedge clk);
            frame_start <= 1'b0;

            for (b = 0; b < KARE_BAYT; b = b + 1) begin
                repeat (BOSLUK) @(posedge clk);
                // Köprüdeki gibi: pixel_valid, pixel_y8 ve bir SONRAKİ pixel_x aynı anda güncellenir
                pixel_valid <= 1'b1;
                pixel_y8    <= bellek[k*KARE_BAYT + b];
                if (pixel_x == 9'd32) begin
                    pixel_x <= 9'd287;
                    pixel_y <= (pixel_y == 8'd223) ? 8'd64 : pixel_y + 8'd1;
                end else begin
                    pixel_x <= pixel_x - 9'd1;
                end
                @(posedge clk);
                pixel_valid <= 1'b0;
            end

            repeat (8) @(posedge clk);
            frame_done <= 1'b1;
            @(posedge clk);
            frame_done <= 1'b0;
            // Sinir ağının kararını bekle (en fazla 5000 vuruş)
            bekle = 0;
            while (!n_hazir && bekle < 5000) begin
                @(posedge clk);
                bekle = bekle + 1;
            end
            repeat (2) @(posedge clk);

            $fwrite(f, "%0d %0d %0d %0d %0d %0d %0d", k, pupil_valid, pupil_x, pupil_y,
                    core_x, core_y, active_thresh);
            for (s = 0; s < 4; s = s + 1) begin
                $fwrite(f, " | %0d %0d %0d %0d", c_dolu[s], $signed(c_puan[s*12 +: 12]),
                        c_x[s*9 +: 9], c_y[s*8 +: 8]);
                for (h = 0; h < 11; h = h + 1)
                    $fwrite(f, " %0d", c_ham[s*88 + h*8 +: 8]);
                $fwrite(f, " %0d", $signed(c_bpuan[s*12 +: 12]));
            end
            $fwrite(f, " # %0d %0d %0d %0d %0d\n", n_bulundu, n_x, n_y, $signed(n_z), bekle);
            $display("kare %0d bitti (sinir agi %0d vurusta karar verdi)", k, bekle);
        end
        $fclose(f);
        $finish;
    end

endmodule

`default_nettype wire
