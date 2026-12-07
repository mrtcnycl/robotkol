# Yeni Yöntem (v2): Şekil + Kontrast + Küçük Sinir Ağı + SD Karttan Ağırlık

Bu belge, orijinal `pupil_detector.v` (v9) yöntemine **eklenen** yeni göz bebeği seçme yöntemini anlatır.
Orijinal tasarımın hiçbir dosyası değiştirilmemiştir; yeni tasarım ayrı bir proje olarak (`fpga/v2/`) derlenir.
Kullanım adımları: [`KULLANIM_KILAVUZU.md`](../KULLANIM_KILAVUZU.md).

> **Durum (7 Aralık 2026) — neyin nasıl test edildiği:**
>
> | Nasıl test edildi | Ne |
> |---|---|
> | **Gerçek kartta** | `top_v2` (kamera, HDMI, USB) çalışıyor. **Ağırlıklar SD karttan okunuyor** (durum kodu 1; 32 GB FAT32, 512 B küme). SD'den yüklenen ağırlıklarla yeni yöntem HIL'de `vid4`'ün 95/95 karesinde Python ile birebir aynı karar verdi (önceki gömülü ağırlıklı sürüm: 690/690). USB'den yöntem seçimi ve canlı önizleme (`tools/canli_goster.py`, ~18 kare/sn) çalışıyor. |
> | **Bilgisayarda / simülasyonda** | Başarı oranları (kişiye göre ayrılmış; kart = Python olduğu için kart için de geçerli). Verilog = Python (Icarus). SD okuyucu sahte kartla 7/7 durum. Zamanlama (Gowin raporu). |
> | **Test edilmedi / çalışmıyor** | Canlı kamerada gözle sistematik ölçüm. **S2 düğmesi** yöntemi güvenilir değiştirmiyor (yerine USB komutu). Kalibrasyon ve robot kol bağlantısı henüz yok. |

## Neden?

Eski yöntem her karede **tek bir kazanan** seçer ve hiçbir zaman "yok" demez.
- Açık renkli gözlerde iris koyu olmadığı için **kaş** veya göz kenarı göz bebeğinden daha yüksek puan alabiliyor.
- Göz kapalıyken de bir yer göstermeye devam ediyor.

## Yöntem

1. **Aday üretme** (`pupil_detector_v2.v` + `aday_secici.v`):
   - Eski yöntemin aynı taramasından her karede **en iyi 4 aday** tutulur.
   - Birbirine 12 pikselden yakın adaylar tek aday sayılır.
   - İki boy disk aranır: büyük disk (koyu göz) ve **küçük disk** (açık renkli gözlerde küçük görünen göz bebeği).
2. **Özellikler (şekil + kontrast), aday başına 14 sayı:**
   - **Büyük disk:** koyuluk, ikinci en parlak nokta, merkez, disk içi yayılma, sağ/sol/alt kontrast, kaş testi
     (2 değer), disk puanı.
   - **Küçük disk:** 4 değer.
   - Konum (x, y) bilerek **kullanılmaz**, çünkü ağ kameranın tutuluş yerini ezberliyordu.
3. **Küçük sinir ağı** (`sinir_agi.v`):
   - 14 → 8 (ReLU) → 1; 130 sayı (ağırlıklar + kaydırma).
   - En yüksek puanlı aday seçilir. Puan eşiğin altındaysa **"göz bebeği yok"** denir.
   - Tamamen tamsayı aritmetik, tek çarpıcı; 4 aday için ~1600 vuruş (~65 µs).
4. **Ağırlıklar SD kartta** (`sd_agirlik_yukleyici.v`):
   - Açılışta FAT32 kartın kök klasöründen `AGIRLIK.BIN` okunur, CRC32 ile doğrulanır ve ağın belleğine yazılır.
   - Kart yoksa ya da dosya bozuksa tasarıma gömülü ağırlıklar (`agirlik.hex`) kullanılır.
   - Model değişince FPGA yeniden derlenmez; dosya kopyalanır.

**Eğitim** bilgisayarda (Python + numpy). Her aday "doğru" (etikete yakın) ya da "yanlış" (kaş, kirpik,
göz kenarı) olarak işaretlenir. Görüntüler ışık değişimleriyle 6 kat çoğaltılır (parlaklık −60…+25, kontrast ×0,5…×1,25).
**Canlı karar FPGA'da** verilir.

## Sonuçlar (kişiye göre ayrılmış test)

Her kişi, **kendisinin olmadığı** bir eğitimle test edildi. Mesafeler 320×240 ölçeğinde.
- **İsabet:** ≤ 8 px.
- **Yanlış yer:** > 15 px (kaş vb.).
- **Kaçırma:** göz bebeği var ama "yok" dedi.
- **Yanlış alarm:** göz bebeği yokken (kapalı göz) yer gösterdi.

| Kişi / kamera | Yöntem | İsabet | Yanlış yer | Kaçırma | Yanlış alarm | Kare (var/yok) |
|---|---|---|---|---|---|---|
| Kişi 1 · OV7670 · koyu göz | eski | %51,5 | %24,4 | %1,0 | %89,3 | 402 / 84 |
| | **yeni** | **%74,4** | **%5,0** | %5,5 | **%40,5** | |
| Kişi 2 · OV7670 · açık renk göz | eski | %63,2 | %8,5 | %6,8 | %42,4 | 117 / 33 |
| | **yeni** | **%66,7** | **%0,9** | %30,8 | **%0,0** | |
| Kişi 3 · OV7670 · açık renk göz | eski | %24,1 | %29,9 | %40,2 | %35,0 | 87 / 40 |
| | **yeni** | **%94,3** | **%0,0** | **%5,7** | **%12,5** | |
| Kişi 4 · OV7670 · koyu göz | eski | %38,9 | %33,3 | %0,0 | %100 | 36 / 55 |
| | **yeni** | **%77,8** | **%5,6** | %2,8 | %87,3 | |
| Kişi 5 · telefon videoları (`test_videos`) | eski | %35,4 | %26,0 | %0,0 | %91,9 | 192 / 37 |
| | **yeni** | %26,6 | **%1,0** | %58,9 | **%5,4** | |
| **Toplam** | eski | %46,0 | %23,5 | %5,6 | %77,1 | 834 / 249 |
| | **yeni** | **%64,5** | **%3,0** | %21,2 | **%35,7** | |

**Özet ve sınırlar:**
- **Kaşı / yanlış yeri seçme %23,5 → %3,0.** Kapalı gözde yer gösterme %77 → %36.
- **Bedeli: kaçırma arttı (%5,6 → %21,2).** Yeni yöntem emin değilse "yok" diyor.
- Telefon videolarında (farklı kamera) kaçırma çok yüksek (%59).
- Kişi 4'ün kısık gözlerinde yanlış alarm yüksek.
- Çok parlak ışıkta ve çok küçük göz bebeğinde zayıf.
- Kişi sayısı az (OV7670 ile 4 kişi). Daha fazla kişiden veri en önemli eksik.

## Doğrulama

| Kontrol | Sonuç |
|---|---|
| `tools/eski_yontem_sim.py` (Python) = gerçek FPGA (HIL), eski yöntem | 685 / 685 kare |
| Verilog (Icarus) = Python: eski yöntem, 4 aday, sinir ağı kararı (`tools/verilog_test_aday.py`) | 16 / 16 kare |
| Gerçek kart (gömülü ağırlık, v4) = Python tamsayı model | 690 / 690 kare |
| **Gerçek kart (SD'den ağırlık, v5) = Python tamsayı model** | **95 / 95 kare (vid4)** |
| SD okuyucu, sahte kart (`tools/sd_sim_testi.py`): SDHC, SDSC, bölümsüz, 512 B küme + parçalı dosya, bozuk dosya, dosya yok, kart yok | 7 / 7 |

## Sentez (Gowin V1.9.11.03 Education, GW1NR-9C; araç raporu)

| Kaynak | top (orijinal) | top_v2 (v5) | Toplam |
|---|---|---|---|
| CLS (mantık hücresi grubu) | — | 4267 (**%99**) | 4320 |
| Mantık (LUT/ALU) | 4055 (%47) | ~7750 (%90) | 8640 |
| BSRAM | 25 | **26** | 26 |
| DSP | 2 | 3 | 10 |
| Piksel saati Fmax (hedef 25,2 MHz) | 20,36 MHz | **25,28 MHz** | |
| Geç kalan yol | 28 | **0** | |

FPGA dolu. HDMI ve 24 bloklu çift kare tamponu çıkarılan bir "ana sistem" sürümü planlanıyor. O sürümde görüntü
yalnızca USB'den küçük önizleme olarak alınacak; konum Raspberry Pi'ye USB ile gidecek.

## Eklenen dosyalar

| Dosya | Görevi |
|---|---|
| `fpga/src/top_v2.v` | `top.v` kopyası; eski + yeni yöntem + SD okuyucu. LED 5 yanık = yeni yöntem |
| `fpga/src/core/uart_hil_bridge_v2.v` | + `'N'`/`'E'` (yöntem), `'S'` (SD durumu); telemetri bit 3 = yöntem |
| `fpga/src/core/sd_agirlik_yukleyici.v` | microSD (SPI) + FAT32 + CRC32 → ağırlık belleği |
| `fpga/src/vision/pupil_detector_v2.v` | `pupil_detector.v` kopyası + aday çıkışları + küçük disk + zamanlama düzeltmesi |
| `fpga/src/vision/aday_secici.v` | En iyi 4 aday |
| `fpga/src/vision/sinir_agi.v` | Küçük sinir ağı ve karar |
| `fpga/src/vision/agirlik.hex` | Gömülü yedek ağırlıklar |
| `fpga/src/tang_nano_9k_v2.cst` / `.sdc` | + SD kart pinleri / piksel saati tanımı |
| `fpga/v2/eye_tracker_9k_v2.gprj`, `build_v2.tcl` | Ayrı Gowin projesi |
| `fpga/v2/surumler/v5_sd_kart.fs` | Hazır derlenmiş v2 tasarımı |
| `fpga/sim/*.v` | Icarus testbench'leri + sahte SD kart modeli |
| `analiz/model/AGIRLIK.BIN` | **SD karta kopyalanacak** ağırlık dosyası |
| `analiz/model/agirlik.hex`, `model.npz` | Aynı model (simülasyon / Python) |
| `tools/*.py` | Kayıt, etiketleme, ölçüm, eğitim, simülasyon, kart araçları (`KULLANIM_KILAVUZU.md`) |

Orijinal `top.v`, `pupil_detector.v`, `uart_hil_bridge.v`, `.gprj`, `.cst`, `.sdc` dosyaları **değişmedi**.
Kamera kayıtları ve etiketler yüz görüntüsü içerdiği için depoya **eklenmemiştir** (`.gitignore`).

## Sıradaki adımlar
1. Ana sistem sürümü: HDMI ve çift kare tamponu çıkarılır, Raspberry Pi USB'den bağlanır.
2. Kalibrasyon: göz bebeği konumu → bakılan nokta.
3. Raspberry Pi örnek programı ve robot kol.
4. Daha fazla kişiden veri; kaçırma oranını düşürmek.
