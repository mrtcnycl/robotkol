// tang_nano_9k_v2.sdc - arkadaşın tang_nano_9k.sdc dosyasının kopyası + piksel saati tanımı
// 27 MHz sistem saati (Periyot = 37.037 ns)
create_clock -name clk_27m -period 37.037 -waveform {0 18.518} [get_ports {clk_27m}]

// OV7670 PCLK girişi (Maksimum ~13.5 MHz, Periyot = 74.074 ns)
create_clock -name cam_pclk -period 74.074 -waveform {0 37.037} [get_ports {cam_pclk}]

// v2 EKİ: 25.2 MHz piksel saati (PLL + CLKDIV5 çıkışı) açıkça tanımlandı.
// Orijinalde tanımsızdı; araç uyarı veriyor ve 27 MHz alanından gelen, neredeyse hiç
// değişmeyen "kamera hazır" gibi sinyalleri de zamanlama hatası sayıyordu.
create_clock -name clk_pix -period 39.683 -waveform {0 19.841} [get_pins {u_clock_pll/u_clkdiv5/CLKOUT}]

// Farklı saat alanları (asenkron). Alanlar arası sinyaller tasarımda zaten
// senkronize ediliyor veya yavaş değişen durum bitleri (cam_init_done, yöntem seçimi).
set_clock_groups -asynchronous -group [get_clocks {clk_27m}] -group [get_clocks {cam_pclk}] -group [get_clocks {clk_pix}]
