# AGENTS.md — Geliştirici ve Otonom Ajan Kılavuzu

Bu belge, **Tang Nano 9K FPGA Tabanlı Gerçek Zamanlı Göz Bebeği Takip Sistemi** üzerinde çalışan yapay zeka
ajanları (Codex, Claude Code vb.) ve geliştiriciler için donanım kısıtlarını, mimari kuralları, derleme/yükleme
komutlarını ve doğrulama iş akışlarını tanımlar.

Depoda **üç ana tasarım** ve bir **ablasyon paketi** vardır:

| Tasarım | Üst modül / proje | Ne |
|---|---|---|
| **v1 (orijinal)** | `fpga/src/top.v`, `fpga/eye_tracker_9k.gprj`, `fpga/build.tcl` | `pupil_detector.v` (v9) — tek kazanan, "yok" demez |
| **v2 (HDMI + SD)** | `fpga/src/top_v2.v`, `fpga/v2/eye_tracker_9k_v2.gprj`, `fpga/v2/build_v2.tcl` | v1 + şekil/kontrast adayları + küçük sinir ağı + SD karttan ağırlık |
| **v2_usb (HDMI'sız ana sistem)** | `fpga/src/top_usb_v2.v`, `fpga/v2_usb/eye_tracker_9k_usb_v2.gprj`, `fpga/v2_usb/build_usb_v2.tcl` | HDMI'sız (`10/26` BSRAM, `18.5 FPS` 80×60 ping-pong) + `aday_secici_v2` (simetri koruması) + `sinir_agi_v3` (sol-sağ göz köşesi kafesi + bağıl koyuluk) + 6 ms USB ağırlık yükleme (`uart_hil_bridge_v3`) + SD (`6.3 MHz` SPI) |
| **v2_usb/ablasyon** | `fpga/v2_usb/ablasyon/top_ablasyon.v`, `eye_tracker_abl.gprj`, `build_abl.tcl` | Parametreli ablasyon kopyaları (`pupil_detector_abl`, `aday_secici_abl`, `sinir_agi_abl`, `abl_param.vh`): 17 FPGA tasarımı (M0–M3 modül, 16/12/8-bit kuantizasyon, ROI şekli, `C_GAP`/`KAFES_W` taraması) |

**Kural:** v1 dosyaları değiştirilmez. v2 değişiklikleri `*_v2.*` kopyalarında ve yeni modüllerde yapılır.
Ayrıntılı yöntem: `docs/YENI_YONTEM.md`. Kullanım ve komutlar: `KULLANIM_KILAVUZU.md`.

---

## 1. Donanım Hedefi ve Araç Zinciri

- **FPGA**: Sipeed Tang Nano 9K, Gowin `GW1NR-LV9QN88PC6/I5` (`GW1NR-9C`, cihaz kodu `gw1nr9c-004`)
- **Kamera**: OV7670 (FIFO'suz DVP + SCCB), `320x240` QVGA, yalnızca 8-bit `Y` (parlaklık)
- **Video**: HDMI `640x480 @ 60Hz` (`25.2 MHz` piksel saati, `126 MHz` TMDS, `OSER10`)
- **USB-UART**: kart üstü BL702, `921600` baud 8N1 (Pin `17` = `uart_tx`, Pin `18` = `uart_rx`).
  COM port numarası bilgisayara göre değişir (COM4, COM7...). `tools/` araçları portu kendisi bulur.
- **microSD (v2)**: kart üstü yuva, SPI modu — Pin `36` = `sd_sclk`, `37` = `sd_mosi`, `38` = `sd_cs_n`,
  `39` = `sd_miso` (Bank 2, `LVCMOS33`).
- **Sentez + PnR**:
  ```powershell
  & "C:\Gowin\Gowin_V1.9.11.03_Education_x64\IDE\bin\gw_sh.exe" fpga/build.tcl      # v1
  & "C:\Gowin\Gowin_V1.9.11.03_Education_x64\IDE\bin\gw_sh.exe" fpga/v2/build_v2.tcl # v2
  ```
- **Yükleme**: `programmer_cli.exe --device GW1NR-9C --run 2` (SRAM, geçici) veya `--run 5` (embFlash, kalıcı).
  v2 için hazır araç (SRAM): `py -3.9 tools\yeni_tasarimi_yukle.py --surum v5_sd_kart`
  (hazır bitstream: `fpga/v2/surumler/v5_sd_kart.fs`).
  Not: `programmer_cli` bazı ortamlarda `PYTHON*` ortam değişkenleri yüzünden çöker; araç bunları temizler.
- **Simülasyon**: Icarus Verilog (`iverilog`, `vvp`), Python 3.9 + numpy + OpenCV.

---

## 2. Kritik Donanım Kısıtları ve Kurallar

1. **BSRAM (26 blok) — v2'de 26/26 DOLU**
   - `frame_buffer_bram.v`: ping-pong `2 x 160x120` → **24 BSRAM**
   - `pupil_detector(_v2).v`: `16 x 128` dairesel satır tamponu → **1 BSRAM**
   - `sinir_agi.v` ağırlık belleği (`256 x 32`) → **1 BSRAM**
   - **Kural:** v2'ye BSRAM kullanan yeni bir şey eklenemez. Yer gerekiyorsa önce HDMI/çift kare tamponu
     çıkarılmalı (planlanan "ana sistem" sürümü).
2. **Mantık alanı — v2'de CLS ~%99**
   - v2 sığıyor ama sınırda. Büyük ekleme yapmadan önce sentez raporuna bakın
     (`fpga/v2/impl/pnr/eye_tracker_9k_v2.rpt.txt`).
3. **Zamanlama — piksel saati 25.2 MHz, v2 Fmax ≈ 25.24–25.28 MHz (pay çok az)**
   - `tang_nano_9k_v2.sdc` `clk_pix`'i `u_clock_pll/u_clkdiv5/CLKOUT` üzerinde tanımlar.
   - `pupil_detector_v2.v` içinde kritik yollar ek boru hattı yazmaçlarıyla (`pipe1b`, `p3`) bölünmüştür;
     bunlar kaldırılırsa zamanlama bozulur.
   - Her değişiklikten sonra: "Numbers of Setup Violated Endpoints 0" ve `clk_pix` Fmax ≥ 25.2 MHz olmalı
     (`fpga/v2/impl/pnr/eye_tracker_9k_v2_tr_content.html`).
4. **Banka voltajları**
   - Bank 1/2 (`3.3V`): `clk_27m` (52), kamera, UART (17, 18), HDMI (68–75), SD kart (36–39) → `LVCMOS33`.
   - Bank 3 (`1.8V`): butonlar (3, 4) ve LED'ler (10, 11, 13–16) → **kesinlikle `LVCMOS18`**.
5. **Kamera sinyal bütünlüğü**
   - `dvp_capture.v` içindeki çift kademeli senkronizatör, `pclk` darbe filtresi ve 3 piksellik medyan filtre
     korunmalıdır.
   - Kamera yatay aynalıdır (`x = 319 - x_cnt`): bir satırda `pixel_x` 319'dan 0'a azalır.
6. **S2 düğmesi (Pin 4, JTAGSEL_N)** v2'de yöntem değiştirmek için bağlıdır, ama kartta güvenilir çalışmıyor.
   Yöntem seçimi için USB komutlarını (`'N'` / `'E'`) kullanın.

---

## 3. Göz Bebeği Tespiti

### 3.1 Eski yöntem — `pupil_detector.v` (v9)
1. **Glint köprüleme:** 3 noktalı parlak darbe bastırma + 2 noktalı yatay minimum.
2. **9 noktalı `16x12` koyu disk:**
   - Turnuva ağacıyla en parlak nokta (`max1`) atılır: `c_disc = (sum9 - max1) >> 3`.
   - `max2 < 108` ve `max2 - c0 <= 40` şart koşulur.
3. **Göz akı çevresi ve kaş reddi:**
   - Sol/sağ (`±22/±28 px`) ve alt (`+20 px`) kontrast aranır.
   - `+26 px` altında koyu bölge varsa aday kaş olarak cezalandırılır.
4. **Yerel ağırlık merkezi:** `±13x10 px` pencerede hesaplanır.

Her karede **tek kazanan** seçer, hiçbir zaman "yok" demez.

### 3.2 Yeni yöntem (v2) — şekil + kontrast + sinir ağı

1. **`pupil_detector_v2.v`:** v9'un aynısı, ek olarak her adayın ham ölçümlerini dışarı verir (`aday_*`):
   - büyük disk,
   - **küçük disk**: merkez, `(0,±2)`, `(±2,0)`, `(±2,±2)`; halka aynı satırda `±5/±6` — açık renkli gözlerdeki
     küçük göz bebeği için,
   - yan/alt kontrast, kaş testi.
2. **`aday_secici.v`:**
   - Her karede **en iyi 4 aday** tutulur. Birbirine 12 px (Chebyshev) yakın adaylar tek aday sayılır.
   - Aday şartı: büyük disk VEYA küçük disk geçerli.
   - Sıralama puanı: geçen diskin puanı.
3. **`sinir_agi.v`:**
   - 14 özellik → 8 gizli nöron (ReLU) → 1 puan, tamamen tamsayı.
   - Tek çarpıcı, bir çarpma-toplama 3 vuruş; 4 aday ≈ 1600 vuruş.
   - En yüksek `z` kazanır. Eşitlikte sıralama puanı, o da eşitse küçük yuva numarası.
   - `z >= 0` ise "bulundu", değilse **"yok"**.
   - Özellikler ve bellek düzeni modülün başında yazılıdır:
     `0..111 W1`, `112..119 B1`, `120..127 W2`, `128 B2`, `129 KAYDIR1`.
   - Konum (x, y) bilerek özellik değildir (ağ konumu ezberliyordu).
4. **`sd_agirlik_yukleyici.v`:**
   - Açılışta (ve S1 sıfırlamasında) SD kartı SPI ile başlatır: SDSC/SDHC.
   - FAT32'de kök klasörde `AGIRLIK.BIN` arar. FAT zincirini izler; küme 512 B – 64 KB olabilir.
   - Dosyayı **önce doğrular**: başlık `GBNN`, sürüm 2, 130 kelime, boyut 532, CRC32.
   - Ancak sağlamsa ikinci okumada ağırlık belleğine yazar.
   - Hata durumunda hiçbir şey yazmaz; `agirlik.hex` ile gömülü ağırlıklar kalır.
   - Karta **asla yazmaz**.
   - Durum kodları: `0` çalışıyor, `1` SD'den yüklendi, `2` kart yok, `3` başlatılamadı, `4` FAT32 yok,
     `5` dosya yok, `6` dosya bozuk, `7` okuma hatası.

**Bit-birebirlik kuralı:** Python modeli (`tools/eski_yontem_sim.py`, `tools/yeni_yontem.py`,
`tools/model_hazirla.py: karar_tamsayi`) ile Verilog **birebir aynı** sonucu vermelidir. Verilog'da algoritmayı
değiştiren herkes Python modelini de değiştirmeli ve aşağıdaki testleri çalıştırmalıdır.

---

## 4. USB-UART Protokolü (`uart_hil_bridge.v` / `uart_hil_bridge_v2.v` / `uart_hil_bridge_v3.v`)

| Komut | Cevap |
|---|---|
| `0x54` (`'T'`) | 8 bayt telemetri `[0xAA, 0x55, durum, pupil_x[7:0], pupil_y, core_x[7:0], core_y, active_thresh]` |
| `0xC5` | 8 bayt telemetri + `160x120` gri görüntü (19 208 bayt) |
| `0xC6` | 8 bayt telemetri + `80x60` gri görüntü (4 808 bayt, ~18 FPS) |
| `0x5A 0xA5` + 40 960 bayt | `256x160` HIL karesi (X 287→32, Y 64..223) → 8 bayt sonuç |
| `0x00` | HIL modundan çıkıp canlı kameraya dön |
| **v2:** `0x4E` (`'N'`) / `0x45` (`'E'`) | Yeni / eski yöntemi seç (cevap yok) |
| **v2:** `0x53` (`'S'`) | Telemetri paketi; bayt 3–6 = SD teşhis bilgisi, bayt 7 = `0xA0 \| SD durum kodu` |
| **v2_usb (`v3`):** `0x57 0xA7` + 520 bayt | 130 × int32 ağırlığı (`W1`, `B1`, `W2`, `B2`, `KAYDIR1`) 6 ms'de BSRAM'e yazar → 8 bayt ACK. (`uart_w_busy = (cmd_state == CMD_W_LOAD) \|\| uart_w_yaz` son kelime `KAYDIR1` yazımını korur.) |

Durum baytı: bit0 `pupil_valid`, bit1 `pupil_x[8]`, bit2 `core_x[8]`, **bit3 seçili yöntem (1 = yeni, v2)**,
bit4 `glint_valid`, bit5 `stream_active`, bit6 `cam_init_done`, bit7 `hil_active`.

> HDMI'da kesintisiz 60 Hz görüntü için `0xC5`/`0xC6` istekleri durdurulmalıdır: okuma sırasında
> `dump_active` kare tamponunun okuma portunu kısa süreliğine UART'a verir.

---

## 5. Doğrulama İş Akışı (değişiklikten sonra sırayla)

```powershell
py -3.9 tools\verilog_test_aday.py   # Verilog (pupil_detector_v2 + aday_secici + sinir_agi) = Python
py -3.9 tools\sd_sim_testi.py        # SD okuyucu, sahte kartla 7 durum (beklenen: 7/7)
& "C:\Gowin\Gowin_V1.9.11.03_Education_x64\IDE\bin\gw_sh.exe" fpga/v2/build_v2.tcl   # sığma + zamanlama
py -3.9 tools\yeni_tasarimi_yukle.py   # son derlenen v2'yi karta yükle (SRAM)
py -3.9 tools\sd_durum.py              # beklenen: kod 1 (SD'den yüklendi)
py -3.9 tools\yeni_yontem_fpga.py vid4 # kart = Python, beklenen: %100
python tools\ablasyon_bitbirebir_test.py # v2_usb/ablasyon 16/12/8-bit USB ağırlık + FPGA = Python (%100)
```

---

## 6. Model Eğitimi (bilgisayarda)

1. `tools/kamera_kayit.py`: kayıt.
2. `tools/etiketle.py`: elle etiket.
3. `tools/yeni_yontem.py`: kişiye göre ayrılmış eğitim ve test.
4. `tools/olc.py --yeni`: ölçüm.
5. `tools/model_hazirla.py`: bütün kişilerle son model.
   - Çıktılar: `analiz/model/AGIRLIK.BIN` (SD karta), `agirlik.hex` (tasarıma gömülü yedek ve simülasyon), `model.npz`.
   - SD kart dosya biçimi: `"GBNN"`, u16 sürüm = 2, u16 kelime sayısı = 130, 130 × int32 (küçük uçlu),
     ardından CRC32 (zlib) — toplam 532 bayt.

Ağırlık değişince FPGA'yı yeniden derlemek gerekmez: `AGIRLIK.BIN` SD kartın kök klasörüne kopyalanır.

---

## 7. Gizlilik Kuralı

Kamera kayıtları, etiketler, sonuç CSV'leri ve karşılaştırma videoları **gerçek kişilerin yüzünü** içerir.
Bunlar **asla depoya eklenmez**: `analiz/kareler`, `kayitlar`, `etiketler`, `eski_yontem`, `yeni_yontem`,
`karsilastirma`, `isik_testi`, `ablasyon` ve `paylasim/`. Bkz. `.gitignore`. Depoda yalnızca kod, tasarım ve eğitilmiş ağırlıklar bulunur.
