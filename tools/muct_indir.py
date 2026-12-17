import os, tarfile, urllib.request
from pathlib import Path

HEDEF = Path("analiz/dis_fotolar/ham/muct")
HEDEF.mkdir(parents=True, exist_ok=True)
BASE = "https://raw.githubusercontent.com/StephenMilborrow/muct/master/"

DOSYALAR = [
    "muct-landmarks-v1.tar.gz",
    "muct-a-jpg-v1.tar.gz",
    "muct-b-jpg-v1.tar.gz",
]

for ad in DOSYALAR:
    yol = HEDEF / ad
    if not yol.exists() or yol.stat().st_size < 100_000:
        print(f"Indiriliyor: {ad} ...", flush=True)
        urllib.request.urlretrieve(BASE + ad, str(yol))
        print(f"  OK: {yol.stat().st_size / 1e6:.1f} MB", flush=True)
    else:
        print(f"Mevcut: {ad} ({yol.stat().st_size / 1e6:.1f} MB)", flush=True)
    with tarfile.open(str(yol), "r:gz") as tf:
        tf.extractall(str(HEDEF))
    print(f"  Acildi: {ad}", flush=True)

# Inspect extracted files
jpgs = list(HEDEF.rglob("*.jpg"))
csvs = list(HEDEF.rglob("*.csv"))
print(f"\nToplam JPG: {len(jpgs)}, CSV: {[c.name for c in csvs]}")
if csvs:
    lines = csvs[0].read_text(encoding="utf-8", errors="ignore").splitlines()[:4]
    for l in lines:
        print("  ", l[:140])
