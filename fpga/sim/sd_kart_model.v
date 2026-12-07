// =============================================================================
// SADECE SİMÜLASYON: SPI modunda çalışan basit bir microSD kart modeli.
//   - Sektör içerikleri sd_imaj/sektorler.hex (bayt bayt) ve hangi sektör
//     numarası olduklarını sd_imaj/harita.hex dosyasından okur
//     (tools/sd_imaj_uret.py üretir). Haritada olmayan sektörler sıfırdır.
//   - +yok   : kart takılı değil (MISO hep 1)
//   - +sdsc  : eski tip kart (bayt adresli, CMD8'e "geçersiz komut" der)
// =============================================================================
`timescale 1ns/1ps
module sd_kart_model #(
    parameter integer N_SEKTOR = 16
) (
    input  wire sclk,
    input  wire mosi,
    input  wire cs_n,
    output wire miso
);
    reg [7:0]  veri  [0:N_SEKTOR*512-1];
    reg [31:0] harita[0:N_SEKTOR-1];
    reg yok, sdsc;

    initial begin
        $readmemh("sd_imaj/sektorler.hex", veri);
        $readmemh("sd_imaj/harita.hex", harita);
        yok  = $test$plusargs("yok");
        sdsc = $test$plusargs("sdsc");
    end

    reg [7:0]  rx_sr, tx_sr;
    reg [2:0]  bc;
    reg [7:0]  komut [0:5];
    reg [2:0]  kn;
    reg [7:0]  cevap [0:600];
    integer    c_uz, c_pos, acmd41_sayac, i, s, bulunan;
    reg        acmd, hazir;
    reg        miso_r;

    initial begin
        bc = 0; kn = 0; c_uz = 0; c_pos = 0; acmd41_sayac = 0; acmd = 0; hazir = 0;
        tx_sr = 8'hFF; miso_r = 1'b1;
    end

    assign miso = (yok || cs_n) ? 1'b1 : miso_r;

    always @(negedge cs_n) begin bc = 0; end

    task ekle(input [7:0] b); begin cevap[c_uz] = b; c_uz = c_uz + 1; end endtask

    task komut_isle;
        reg [5:0]  no;
        reg [31:0] arg;
        begin
            no  = komut[0][5:0];
            arg = {komut[1], komut[2], komut[3], komut[4]};
            c_uz = 0; c_pos = 0;
            ekle(8'hFF);                                   // NCR
            if (acmd && no == 6'd41) begin
                acmd41_sayac = acmd41_sayac + 1;
                if (acmd41_sayac >= 3) begin hazir = 1; ekle(8'h00); end
                else ekle(8'h01);
            end else begin
                case (no)
                    6'd0:  ekle(8'h01);
                    6'd8:  if (sdsc) ekle(8'h05);
                           else begin ekle(8'h01); ekle(8'h00); ekle(8'h00); ekle(8'h01); ekle(arg[7:0]); end
                    6'd55: ekle(hazir ? 8'h00 : 8'h01);
                    6'd58: begin ekle(8'h00); ekle(sdsc ? 8'h80 : 8'hC0); ekle(8'hFF); ekle(8'h80); ekle(8'h00); end
                    6'd16: ekle(8'h00);
                    6'd17: begin
                        s = sdsc ? (arg >> 9) : arg;
                        ekle(8'h00); ekle(8'hFF); ekle(8'hFF); ekle(8'hFE);
                        bulunan = -1;
                        for (i = 0; i < N_SEKTOR; i = i + 1) if (harita[i] == s) bulunan = i;
                        for (i = 0; i < 512; i = i + 1) ekle(bulunan >= 0 ? veri[bulunan*512 + i] : 8'h00);
                        ekle(8'hAB); ekle(8'hCD);              // sektör CRC (kontrol edilmez)
                    end
                    default: ekle(8'h04);
                endcase
            end
            acmd = (no == 6'd55);
        end
    endtask

    always @(posedge sclk) if (!cs_n && !yok) begin
        rx_sr = {rx_sr[6:0], mosi};
        bc = bc + 1;
        if (bc == 0) begin
            if (kn == 0 && rx_sr[7:6] == 2'b01) begin komut[0] = rx_sr; kn = 1; end
            else if (kn != 0) begin
                komut[kn] = rx_sr; kn = kn + 1;
                if (kn == 6) begin kn = 0; komut_isle; end
            end
        end
    end

    always @(negedge sclk) if (!cs_n && !yok) begin
        if (bc == 0) begin
            if (c_pos < c_uz) begin tx_sr = cevap[c_pos]; c_pos = c_pos + 1; end
            else tx_sr = 8'hFF;
        end else begin
            tx_sr = {tx_sr[6:0], 1'b1};
        end
        #5 miso_r = tx_sr[7];
    end

    // CS kalkınca bekleyen cevap iptal
    always @(posedge cs_n) begin c_uz = 0; c_pos = 0; miso_r = 1'b1; end
endmodule
