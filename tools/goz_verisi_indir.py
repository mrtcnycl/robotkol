# tools/goz_verisi_indir.py
# Amaç: Halka açık akademik göz veri setlerini (BioID + MRL Eyes) indirip
#       analiz\dis_fotolar\ham\ altına açmak. (Depoya girmez: .gitignore)
#
# Kullanım:
#   python tools\goz_verisi_indir.py

import sys
import urllib.request
import zipfile
from pathlib import Path

PROJE = Path(__file__).resolve().parent.parent
HAM = PROJE / "analiz" / "dis_fotolar" / "ham"

DOSYALAR = [
    ("BioID-FD-Eyepos-V1.2.zip", "https://www.bioid.com/uploads/BioID-FD-Eyepos-V1.2.zip", "bioid_eye"),
    ("BioID-FaceDatabase-V1.2.zip", "https://www.bioid.com/uploads/BioID-FaceDatabase-V1.2.zip", "bioid_img"),
    ("mrlEyes_2018_01.zip", "http://mrl.cs.vsb.cz/data/eyedataset/mrlEyes_2018_01.zip", "mrl"),
]


def indir(url: str, hedef: Path):
    if hedef.exists() and hedef.stat().st_size > 1024:
        print(f"[MEVCUT] {hedef.name} ({hedef.stat().st_size / 1e6:.1f} MB)")
        return
    hedef.parent.mkdir(parents=True, exist_ok=True)
    tmp = hedef.with_suffix(".part")
    print(f"[İNDİRİLİYOR] {hedef.name} <- {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
        toplam = int(r.headers.get("Content-Length") or 0)
        okunan = 0
        while True:
            parca = r.read(1024 * 256)
            if not parca:
                break
            f.write(parca)
            okunan += len(parca)
            if toplam and (okunan % (10 * 1024 * 1024) < len(parca) or okunan == toplam):
                print(f"   {okunan / 1e6:6.1f} / {toplam / 1e6:6.1f} MB (%{100 * okunan / toplam:5.1f})", flush=True)
    tmp.replace(hedef)
    print(f"[TAMAM] {hedef.name}")


def main():
    HAM.mkdir(parents=True, exist_ok=True)
    sadece_bioid = "--sadece-bioid" in sys.argv
    liste = DOSYALAR[:2] if sadece_bioid else DOSYALAR
    for ad, url, klasor in liste:
        zip_yol = HAM / ad
        indir(url, zip_yol)
        hedef_dir = HAM / klasor
        if hedef_dir.exists() and any(hedef_dir.iterdir()):
            print(f"[AÇILMIŞ] {hedef_dir.relative_to(PROJE)}")
            continue
        print(f"[AÇILIYOR] {ad} -> {hedef_dir.relative_to(PROJE)}")
        hedef_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_yol, "r") as zf:
            if klasor == "mrl":
                # MRL Eyes'tan 37 kişinin tamamından dengeli örnek (tüm kapalı gözler + loş/açık gözler) al
                uyeler = [m for m in zf.namelist() if m.lower().endswith(".png")]
                # Her kişiden en fazla 40 kapalı + 20 açık göz çıkar (diski şişirmeden hızlı)
                sayac = {}
                secilen = []
                for m in uyeler:
                    isim = Path(m).stem.split("_")
                    if len(isim) < 7:
                        continue
                    kisi, durum = isim[0], isim[4]  # 0=kapalı, 1=açık
                    anahtar = (kisi, durum)
                    limit = 40 if durum == "0" else 20
                    if sayac.get(anahtar, 0) < limit:
                        sayac[anahtar] = sayac.get(anahtar, 0) + 1
                        secilen.append(m)
                print(f"   MRL Eyes: {len(uyeler)} dosyadan {len(secilen)} dengeli örnek çıkarılıyor...")
                for m in secilen:
                    zf.extract(m, hedef_dir)
            else:
                zf.extractall(hedef_dir)
        print(f"[HAZIR] {hedef_dir.relative_to(PROJE)}")


if __name__ == "__main__":
    main()
