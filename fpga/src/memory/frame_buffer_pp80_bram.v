// =============================================================================
// Modül: frame_buffer_pp80_bram  (HDMI'sız, 18 FPS, Yırtılmasız Ping-Pong 80x60)
// Açıklama:
//   2 adet 80x60 @ 8-bit ping-pong tampon = 2 * 4800 = 9600 bayt (~6-8 BSRAM).
//   - Kamera Bank A'ya kesintisiz 30 FPS yazarken, USB Bank B'yi kesintisiz ~18 FPS
//     okur -> SIFIR yırtılma, SIFIR bekleme, SIFIR donma!
//   - Eski 24 BSRAM'lik ping-pong yerine ~6-8 BSRAM kullanır -> 16-18 BSRAM BOŞALIR!
//   - Göz bebeği tespiti (pupil_detector_v2) doğrudan canlı 320x240 piksel akışından
//     çalıştığı için takip doğruluğundan HİÇBİR şey kaybedilmez.
// =============================================================================
`default_nettype none

module frame_buffer_pp80_bram (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        frame_done,   // Kare bitti (ve dump_active=0) -> bank değiştir
    input  wire        wr_en,
    input  wire [12:0] wr_addr,      // 0..4799
    input  wire [7:0]  wr_data,
    input  wire [12:0] rd_addr,      // 0..4799
    output reg  [7:0]  rd_data
);

    reg [7:0] mem [0:9599];
    reg wr_bank;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            wr_bank <= 1'b0;
        end else if (frame_done) begin
            wr_bank <= ~wr_bank;
        end
    end

    wire [13:0] full_wr_addr = wr_bank ? ({1'b0, wr_addr} + 14'd4800) : {1'b0, wr_addr};
    wire [13:0] full_rd_addr = wr_bank ? {1'b0, rd_addr} : ({1'b0, rd_addr} + 14'd4800);

    always @(posedge clk) begin
        if (wr_en) begin
            mem[full_wr_addr] <= wr_data;
        end
        rd_data <= mem[full_rd_addr];
    end

endmodule

`default_nettype wire
