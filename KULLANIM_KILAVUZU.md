# Kullanım Kılavuzu — FPGA ile Göz Bebeği Takibi (Tang Nano 9K)

Bütün komutlar **proje klasöründe açılmış terminalde** yazılır:
`Downloads\robotkol-main-yeni\robotkol-main`

---

## A. Sistem ne yapıyor? (Hocaya anlatacakların)

### A1. Genel resim
```
[OV7670 kamera] -> [FPGA: göz bebeği nerede?] -> USB -> [Bilgisayar / ileride Raspberry Pi] -> [Robot kol]
```
- **Kamera** göze bakar, saniyede ~30 görüntü verir (siyah-beyaz, 320x240).
- **FPGA** (Tang Nano 9K) her görüntüde göz bebeğinin yerini bulur ve "göz bebeği şurada"
  ya da "göz bebeği yok" der. **Kararı FPGA verir.** Bilgisayar sadece gösterir.
- İleride **Raspberry Pi** aynı USB komutlarıyla konumu okuyup, bakılan yerde bir nesne varsa
  robot kola "git al" diyecek.

### A2. FPGA neden?
- FPGA bir işlemci değildir; devre gibi çalışır. Görüntü kameradan piksel piksel akarken,
  **görüntüyü bir yere kaydetmeden, akış sırasında** hesap yapar.
- Bu yüzden çok hızlı ve gecikmesi çok düşüktür (karar, görüntü bittiği anda hazırdır)
  ve az güç harcar. Bir bilgisayar gerekmez.

### A3. Eski yöntem (arkadaşın) ve sorunu
- Görüntüde "koyu ve yuvarlak" bölgeyi arar, **tek bir kazanan** seçer ve hiçbir zaman
  "bulamadım" demez.
- Açık renkli gözlerde iris koyu olmadığı için bazen **kaşı** göz bebeği sanıyordu.
  Göz kapalıyken de bir yer göstermeye devam ediyordu.

### A4. Yeni yöntem: Şekil + Kontrast + Sinir Ağı (hocanın önerisi)
1. **Şekil:** FPGA her noktada iki boy "koyu disk" arar:
   - büyük disk (koyu gözler için),
   - küçük disk (açık renkli gözlerdeki küçük göz bebeği için).
2. **Kontrast:** Adayın sağında/solunda beyaz göz akı, altında daha açık bölge var mı?
   Altında koyu bir göz var mı (varsa o bölge muhtemelen **kaş**tır)?
3. **Adaylar:** Her görüntüde en iyi **4 aday** saklanır (birbirine çok yakın olanlar elenir).
4. **Sinir ağı:** Her aday için ölçülen **14 sayı** (şekil + kontrast özellikleri) küçük bir
   sinir ağına verilir: 14 giriş → 8 gizli nöron (ReLU) → 1 puan.
   - En yüksek puanlı aday seçilir.
   - Puanı eşiğin altındaysa **"göz bebeği yok"** denir (kapalı göz).
5. Bunların **hepsi FPGA içinde** çalışır. Ağ tamsayıyla hesaplanır (FPGA'da ondalık sayı yok).

### A5. Model nasıl eğitildi? (bilgisayarda)
1. **Kayıt:** FPGA kamerasıyla farklı kişilerden göz kayıtları alındı:
   - koyu gözlü: arkadaşın videoları, kişi 1,
   - açık renkli gözlü: kişi 2, kişi 3,
   - koyu gözlü: kişi 4.
   Normal ve loş ışık, açık ve kapalı göz.
2. **Etiketleme:** Her karede göz bebeğinin yeri elle işaretlendi (`etiketle.py`).
   Göz kapalıysa "yok".
3. **Örnekler:** Her karede FPGA ile aynı yöntemle 4 aday çıkarıldı.
   - Etikete yakın aday = **doğru** (1).
   - Diğerleri (kaş, kirpik, göz kenarı) = **yanlış** (0).
4. **Çoğaltma:** Işığa dayanıklı olsun diye her görüntünün parlaklığı ve kontrastı
   değiştirilerek 6 kopya daha üretildi (daha karanlık, daha parlak, düşük ve yüksek kontrast).
5. **Eğitim:** Küçük ağ, "doğru adaya yüksek, yanlışlara düşük puan" verecek şekilde eğitildi.
   Eşik ayrıca seçildi.
6. **Tamsayıya çevirme:** Ağırlıklar tamsayıya çevrildi. Kartın kararı Python'un kararıyla
   **birebir aynı** (SD karttan yüklenen ağırlıklarla kartta ölçüldü: vid4'te 95/95 kare).
7. **Dürüst ölçüm:** Test edilen kişi, o testin eğitiminde **hiç yoktu**
   (her kişi, kendisi hariç diğerleriyle eğitilen modelle ölçüldü).
   Ölçütler ayrı ayrı sayıldı: isabet, yakın, **yanlış yer (kaş vb.)**, **kaçırma**, yanlış alarm.

### A6. SD kart neden?
- Eğitilen modelin **ağırlıkları** (130 sayı, `AGIRLIK.BIN`, 532 bayt) microSD kartta durur.
- FPGA açılınca kartı okur:
  1. FAT32 dosya sisteminde dosyayı bulur.
  2. CRC32 kontrol numarasıyla dosyanın sağlam olduğunu doğrular.
  3. Ağırlıkları sinir ağının belleğine yazar.
- **Faydası:** Model yeniden eğitilince FPGA'yı yeniden derlemek gerekmez. Yeni dosyayı SD
  karta kopyalamak yeter. "Eğitim bilgisayarda, karar FPGA'da" ayrımı böyle sağlanır.
- **Güvenlik:**
  - Kart yoksa veya dosya bozuksa FPGA hiçbir şey yazmaz; tasarıma gömülü ağırlıklarla çalışır.
  - FPGA karta asla yazmaz, karttaki diğer dosyalara dokunmaz.

### A7. FPGA kaynakları
- **v2 (HDMI + SD):** Mantık ~%99, BSRAM 26/26 dolu, `25.2 MHz` ihlalsiz.
- **v2_usb (HDMI'sız güncel ana sistem — `fpga/v2_usb/`, `v6_1_kose.fs`):**
  - HDMI kaldırıldı, `80x60` ping-pong USB tamponu ile **BSRAM `10/26 (%39)`** (`16` BSRAM boş), `Logic %84`, `CLS %97`, **`clk_pix Fmax = 25.316 MHz` (0 Setup / 0 Hold)**.
  - Donanımda **sol-sağ göz köşesi kafesi (`sinir_agi_v3.v`)**, **uçurum simetri koruması (`aday_secici_v2.v`)** ve canlı **2-karelik sıçrama süzgeci (`top_usb_v2.v`)** bulunur; Raspberry Pi'ye takıldığında tek başına çalışır.
  - **Hızlı kısayollar:**
    - `RONTGEN_AC.bat`: `~18.5 FPS` canlı eşmerkezli halkalı takip (`1=v5.1`, `2=v5.2`, `3=v6`, `4=v6.1` ile 6 ms'de USB'den canlı model değiştirme, `S=foto`).
    - `ISIK_TESTI_AC.bat`: `50 / 71 / 100 / 141 / 200 cm` ve `Işıksız` kademelerinde tek kayıtta **Eski Model vs Yeni Model** fiziksel FPGA karşılaştırması.

---

## B. Hocanın karşısında: sırasıyla ne yapacaksın?

**Evde önceden:**
- SD kartta `AGIRLIK.BIN` olsun.
- Bilgisayar şarjlı olsun.
- Bu kılavuz açık olsun.

1. **USB kablosu çıkarken** SD kartı Tang Nano'nun arkasındaki yuvaya tak ("klik").
2. Kameranın kablolarının yerinde olduğunu kontrol et.
3. USB kablosunu Tang Nano'ya ve bilgisayara tak. (HDMI monitör varsa onu da takabilirsin, şart değil.)
4. Terminali proje klasöründe aç ve tasarımı yükle:
   ```
   py -3.9 tools\yeni_tasarimi_yukle.py --surum v5_sd_kart
   ```
   Görmen gereken: `Kartta yeni tasarım çalışıyor. Seçili yöntem: YENİ` (LED 5 yanar).
5. Ağırlıkların SD karttan okunduğunu göster:
   ```
   py -3.9 tools\sd_durum.py
   ```
   Görmen gereken: `AĞIRLIKLAR SD KARTTAN YÜKLENDİ (kod 1)`
6. **Canlı gösterim:**
   ```
   py -3.9 tools\canli_goster.py
   ```
   - Kamerayı gözüne tut (kaşın da görüntüye girsin). **Mor çarpı** göz bebeğinde olmalı.
   - Gözünü kapat → üstte **"YOK"** yazmalı.
   - Pencere seçiliyken **E** → eski yöntem (yeşil artı): kaşa/kenara kayabildiğini göster.
     **N** → yeni yönteme dön.
   - **Q** ile çık.
7. **Sayılarla sonuç (dürüst ölçüm, kişi ayrımlı):**
   ```
   py -3.9 tools\olc.py --yeni
   ```
   En alttaki iki **TOPLAM** bloğuna bak: önce ESKİ, sonra YENİ yöntem, aynı 834 kare.
   Her kişi, kendisinin olmadığı bir eğitimle ölçüldü. Sonuçlar (2 Aralık 2026):

   | | Eski | Yeni |
   |---|---|---|
   | İsabet (≤ 8 px) | %46,0 | **%64,5** |
   | Yanlış yer (kaş vb.) | %23,5 | **%3,0** |
   | Kaçırma | %5,6 | %21,2 |
   | Yanlış alarm (kapalı gözde yer göstermek) | %77,1 | **%35,7** |

   Hocaya böyle anlat:
   - **Kaşı seçme hatası 8 kat azaldı.**
   - **Bedeli:** emin olmadığında "yok" diyor, bu yüzden kaçırma arttı.
   - Kaçırmayı azaltmak için daha fazla kişiden veri gerekiyor.
   (`olc.py --yeni-fpga` kartın kendi kararlarını gösterir; ama o model bu kayıtlarla eğitildiği için
   sayıları olduğundan iyi görünür. Asıl ölçüm `--yeni`.)
8. **Karşılaştırma videoları:** `paylasim` klasöründeki `.mp4` dosyalarını aç
   (solda eski, sağda yeni yöntem, aynı görüntüler).

**İsteğe bağlı — SD kartın gerçekten kullanıldığını göstermek için:**
1. USB'yi çıkar, SD kartı çıkar, USB'yi tak.
2. 4. adımla tasarımı yükle, sonra `sd_durum.py` çalıştır.
   Sonuç `SD kart cevap vermiyor (kod 2)` olur; sistem gömülü ağırlıklarla çalışmaya devam eder.
3. Kartı geri takarken yine önce USB'yi çıkar.

---

## C. Kablo çıkarsa ne yapacaksın?

Belirtiler: LED 5 söner, `canli_goster` "DURDU" der veya program "v5_sd_kart yüklü değil" der.
(Kart kapanıp açıldığı için arkadaşının eski tasarımına döner. SD kart ve dosyalar etkilenmez.)

1. USB kablosunu tekrar tak.
2. Tasarımı yeniden yükle:
   ```
   py -3.9 tools\yeni_tasarimi_yukle.py --surum v5_sd_kart
   ```
3. Kaldığın programı tekrar çalıştır (ör. `py -3.9 tools\canli_goster.py`).

---

## D. Geliştirme işleri (yeni kişi, yeniden eğitim)

### D1. Yeni kişiden kayıt
```
py -3.9 tools\kamera_kayit.py kisi5 acik 60 --sesli
py -3.9 tools\kayit_izle.py
```
- `kisi5` = kişinin adı. **Her kişiye ayrı ad ver.**
- `acik` / `koyu` = göz rengi, `60` = süre (saniye).
- Kapalı göz bölümleri için sona `--kapali` ekle.

### D2. Etiketleme
```
py -3.9 tools\etiketle.py
py -3.9 tools\etiketle.py kisi5
```
- Tıkla = göz bebeği merkezi
- Enter = onayla
- Y = göz bebeği yok
- B = geri
- Q = kaydet ve çık

### D3. Bilgisayarda ölçme (kişi ayrımıyla)
```
py -3.9 tools\yeni_yontem.py
py -3.9 tools\olc.py --yeni
```

### D4. Yeniden eğitip SD karta koymak
1. Modeli eğit:
   ```
   py -3.9 tools\model_hazirla.py
   ```
   Görmen gereken: `Yazıldı: analiz\model\AGIRLIK.BIN (532 bayt)`
2. USB'yi çıkar, SD kartı bilgisayara tak.
3. `analiz\model\AGIRLIK.BIN` dosyasını kartın en üst klasörüne kopyala, eskisinin üzerine yaz.
4. Kartı "Kaldır" ile çıkar, Tang Nano'ya tak, USB'yi tak.
5. B4 (tasarımı yükle) ve B5 (`sd_durum`) adımlarını yap.

### D5. Kartta test ve karşılaştırma videosu
```
py -3.9 tools\yeni_yontem_fpga.py
py -3.9 tools\olc.py --yeni-fpga
py -3.9 tools\karsilastirma_videosu.py kisi5
py -3.9 tools\paylasim_videosu.py KAYDIN_TAM_ADI "Kisi 5"
```
- Son komutta kaydın tam adı gerekir (ör. `kisi5_acik_20261202_101500`).
  Tam adı `analiz\karsilastirma` klasöründeki dosya adından bulabilirsin.
- Yüz kayıtlarını izinsiz paylaşma.

### D6. Sürümler
```
py -3.9 tools\yeni_tasarimi_yukle.py --liste
```

| Sürüm | Ne |
|---|---|
| v0_arkadas_orijinal | arkadaşının tasarımı |
| v2_kucuk_disk | yeni yöntem + küçük disk |
| v3_isik_cogaltmali | ışık çoğaltmalı eğitim |
| v4_bes_kisi | 5 kişiyle eğitim (ağırlıklar gömülü) |
| **v5_sd_kart** | v4 + ağırlıklar SD karttan (**kullanılacak olan**) |

---

## E. Sorun giderme

| Belirti | Ne yap |
|---|---|
| `COM portu yok` | USB kablosu takılı mı? Başka USB girişi dene. |
| "v5_sd_kart yüklü değil" / LED 5 sönük | Kablo çıkmış: C bölümü. |
| `sd_durum` kod 2 (kart cevap vermiyor) | USB'yi çıkar, kartı yuvaya tam it, USB'yi tak, tasarımı yükle. |
| `sd_durum` kod 5 (dosya yok) | Dosya kartın en üst klasöründe ve tam `AGIRLIK.BIN` adıyla mı? |
| `sd_durum` kod 6 (bozuk) | Dosyayı `analiz\model`'den yeniden kopyala. |
| Canlı görüntü simsiyah | Kamera karanlığa bakıyor veya kapağı kapalı; ışığı aç, göze tut. |

## F. Henüz yapılmayanlar
1. **Ana sistem sürümü:** HDMI ve büyük görüntü belleği çıkar; Raspberry Pi USB'den bağlanır.
2. **Kalibrasyon:** göz bebeği konumu → bakılan nokta.
3. **Raspberry Pi örnek programı:** konumu okuyup robot kola iletmek.
4. **GitHub klasörü ve raporun güncellenmesi.**
