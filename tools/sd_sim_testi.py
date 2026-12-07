# tools/sd_sim_testi.py
# SD kart okuyucusunu (fpga/src/core/sd_agirlik_yukleyici.v) BİLGİSAYARDA,
# sahte bir SD kartla, 6 farklı durumda dener:
#   normal kart, eski tip (SDSC) kart, bölüm tablosuz kart,
#   bozuk dosya, dosya yok, kart takılı değil.
# Her durumda beklenen sonucu (yüklendi / hata kodu) ve belleğe yazılan
# kelimelerin doğru olup olmadığını kontrol eder.
#
# Kullanım (proje klasöründen):  py -3.9 tools\sd_sim_testi.py

import shutil
import subprocess
import sys
from pathlib import Path

PROJE = Path(__file__).resolve().parent.parent
SIM = PROJE / "fpga" / "sim"
CALISMA = PROJE / "analiz" / "sd_sim"

DURUM_ADI = {1: "SD karttan yüklendi", 2: "kart cevap vermiyor", 3: "kart başlatılamadı",
             4: "FAT32 bulunamadı", 5: "AGIRLIK.BIN bulunamadı", 6: "dosya bozuk", 7: "okuma hatası"}

# (ad, görüntü modu, simülasyon seçeneği, beklenen durum)
DENEMELER = [
    ("Normal kart (SDHC)",        "normal",   [],         1),
    ("Eski tip kart (SDSC)",      "normal",   ["+sdsc"],  1),
    ("Bölüm tablosuz kart",       "mbrsiz",   [],         1),
    ("512 baytlık küme (parçalı)", "kucuk_kume", [],      1),
    ("Bozuk dosya",               "bozuk",    [],         6),
    ("Dosya yok",                 "dosyasiz", [],         5),
    ("Kart takılı değil",         "normal",   ["+yok"],   2),
]


def arac_bul(ad):
    yol = shutil.which(ad)
    if yol:
        return yol
    yedek = Path(r"C:\iverilog\bin") / f"{ad}.exe"
    if yedek.exists():
        return str(yedek)
    print(f"HATA: {ad} bulunamadı.")
    sys.exit(1)


def main():
    iverilog, vvp = arac_bul("iverilog"), arac_bul("vvp")
    CALISMA.mkdir(parents=True, exist_ok=True)
    shutil.copy(PROJE / "analiz" / "model" / "agirlik.hex", CALISMA / "beklenen.hex")
    r = subprocess.run([iverilog, "-g2005", "-o", str(CALISMA / "tb.vvp"), "-s", "tb_sd_yukleyici",
                        str(SIM / "tb_sd_yukleyici.v"), str(SIM / "sd_kart_model.v"),
                        str(PROJE / "fpga" / "src" / "core" / "sd_agirlik_yukleyici.v")],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout, r.stderr)
        sys.exit(1)
    basarili = 0
    for ad, mod, secenek, beklenen in DENEMELER:
        subprocess.run([sys.executable, str(PROJE / "tools" / "sd_imaj_uret.py"), mod],
                       capture_output=True, check=True)
        if (CALISMA / "sd_imaj").exists():
            shutil.rmtree(CALISMA / "sd_imaj")
        shutil.copytree(SIM / "sd_imaj", CALISMA / "sd_imaj")
        r = subprocess.run([vvp, "-n", "tb.vvp", *secenek], cwd=str(CALISMA), capture_output=True, text=True)
        satir = next((s for s in r.stdout.splitlines() if s.startswith("SONUC")), "SONUC çıktı yok")
        alan = dict(p.split("=") for p in satir.split()[1:] if "=" in p)
        durum = int(alan.get("durum", -1))
        tamam = durum == beklenen
        if beklenen == 1:
            tamam = tamam and alan.get("hatali_kelime") == "0" and alan.get("yazma") == "130"
        else:
            tamam = tamam and alan.get("yazma") == "0"      # hata varsa belleğe HİÇ yazılmamalı
        basarili += tamam
        print(f"{'TAMAM' if tamam else 'HATA '}  {ad:24s} -> {DURUM_ADI.get(durum, satir)}"
              f"  (yazılan kelime: {alan.get('yazma', '?')}, hatalı: {alan.get('hatali_kelime', '?')})")
    print(f"\n{basarili}/{len(DENEMELER)} deneme beklendiği gibi.")


if __name__ == "__main__":
    main()
