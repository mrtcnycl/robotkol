// =============================================================================
// Modül: frame_buffer_tek_bram  (HDMI'sız / USB-only tek kare tamponu)
// Açıklama:
//   HDMI kaldırıldığı için ping-pong çift tampona (24 BSRAM) gerek kalmaz.
//   Tek 160x120 @ 8-bit tampon (19.200 bayt) yalnızca 10-12 BSRAM kullanır ->
//   FPGA'da 12-14 BSRAM bloğu (~%50) tamamen boşa çıkar!
//   USB üzerinden 0xC5 (160x120) veya 0xC6 (80x60) okunurken dump_active=1
//   olur ve kamera yazması kısa süreliğine durdurularak yırtılmasız okuma sağlanır.
// =============================================================================
`default_nettype none

module frame_buffer_tek_bram (
    input  wire        clk,
    input  wire        wr_en,        // dump_active=0 iken etkin olmalı
    input  wire [14:0] wr_addr,      // 0..19199
    input  wire [7:0]  wr_data,
    input  wire [14:0] rd_addr,      // 0..19199
    output reg  [7:0]  rd_data
);

    // Tek 160x120 tampon = 19.200 bayt
    reg [7:0] mem [0:19199];

    always @(posedge clk) begin
        if (wr_en) begin
            mem[wr_addr] <= wr_data;
        end
        rd_data <= mem[rd_addr];
    end

endmodule

`default_nettype wire
