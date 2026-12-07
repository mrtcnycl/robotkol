# tools/sd_imaj_uret.py
# SADECE SİMÜLASYON İÇİN: Küçük, sahte bir FAT32 SD kart görüntüsü üretir.
# Gerçek karttaki gibi: bölüm tablosu (MBR), FAT32 açılış sektörü, kök klasörde
# başka dosyalar (birim adı, uzun adlı dosya, klasör, silinmiş dosya) ve
# AGIRLIK.BIN. Sadece okunacak sektörler yazılır (fpga/sim/sd_imaj/).
#
# Kullanım:
#   py -3.9 tools\sd_imaj_uret.py            -> normal kart
#   py -3.9 tools\sd_imaj_uret.py bozuk      -> dosyanın bir baytı bozuk (CRC tutmamalı)
#   py -3.9 tools\sd_imaj_uret.py dosyasiz   -> AGIRLIK.BIN yok
#   py -3.9 tools\sd_imaj_uret.py mbrsiz     -> bölüm tablosu yok (kartın başı direkt FAT32)

import struct
import sys
from pathlib import Path

PROJE = Path(__file__).resolve().parent.parent
CIKTI = PROJE / "fpga" / "sim" / "sd_imaj"
DOSYA = PROJE / "analiz" / "model" / "AGIRLIK.BIN"

BOLUM = 8192          # bölüm başlangıcı
SPK = 64              # küme başına sektör (32 KB, 32 GB kartlardaki gibi)
AYRILMIS = 32
FAT_BOY = 3797
VERI_BAS = BOLUM + AYRILMIS + 2 * FAT_BOY
DOSYA_KUME = 7


def kume_sektor(k):
    return VERI_BAS + (k - 2) * SPK


def kayit(ad11, attr, kume, boyut):
    return (ad11 + struct.pack("<BBBHHHHHHHI", attr, 0, 0, 0, 0, 0, kume >> 16, 0, 0, kume & 0xFFFF, boyut))


def kucuk_kume():
    """Küme = 1 sektör (512 bayt). Kök klasör 2 kümeye (2 -> 140), dosya 2 kümeye
    (300 -> 205) dağılmış; FAT zinciri izlenmeden bulunamaz. FAT kayıtları 2 farklı
    FAT sektöründe (küme 2/140 -> FAT sektörü 0/1, küme 205/300 -> 1/2)."""
    spk, ayr, fat_boy = 1, 32, 480000
    fat = BOLUM + ayr
    veri = fat + 2 * fat_boy
    ks = lambda k: veri + (k - 2)                                  # noqa: E731
    s = {}
    mbr = bytearray(512)
    mbr[446 + 4] = 0x0C
    struct.pack_into("<II", mbr, 446 + 8, BOLUM, 60000000)
    mbr[510:512] = b"\x55\xAA"
    s[0] = mbr
    vbr = bytearray(512)
    vbr[0:3] = b"\xEB\x58\x90"
    struct.pack_into("<HBHB", vbr, 11, 512, spk, ayr, 2)
    struct.pack_into("<I", vbr, 36, fat_boy)
    struct.pack_into("<I", vbr, 44, 2)
    vbr[510:512] = b"\x55\xAA"
    s[BOLUM] = vbr
    zincir = {2: 140, 140: 0x0FFFFFFF, 300: 205, 205: 0x0FFFFFFF}
    for k, n in zincir.items():
        fs = fat + k // 128
        s.setdefault(fs, bytearray(512))
        struct.pack_into("<I", s[fs], (k % 128) * 4, n)
    kok = bytearray()
    kok += kayit(b"SAMSUNG    ", 0x08, 0, 0)
    while len(kok) < 512:
        kok += kayit(b"BELGE%02d TXT" % (len(kok) // 32), 0x20, 9, 100)
    kok += kayit(b"FOTOGR~1JPG", 0x20, 4, 123456)
    kok += kayit(b"AGIRLIK BIN", 0x20, 300, 532)
    kok += bytes(1024 - len(kok))
    s[ks(2)] = kok[:512]
    s[ks(140)] = kok[512:]
    return s, ks(300), ks(205)


def main():
    mod = sys.argv[1] if len(sys.argv) > 1 else "normal"
    icerik = bytearray(DOSYA.read_bytes())
    assert len(icerik) == 532, "AGIRLIK.BIN 532 bayt olmalı"
    if mod == "bozuk":
        icerik[300] ^= 0x01

    if mod == "kucuk_kume":
        sektorler, d1, d2 = kucuk_kume()
        d = icerik + bytes(1024 - len(icerik))
        sektorler[d1] = d[:512]
        sektorler[d2] = d[512:]
        yaz(sektorler, mod)
        return

    sektorler = {}

    vbr = bytearray(512)
    vbr[0:3] = b"\xEB\x58\x90"
    vbr[3:11] = b"MSDOS5.0"
    struct.pack_into("<HBHB", vbr, 11, 512, SPK, AYRILMIS, 2)
    struct.pack_into("<I", vbr, 36, FAT_BOY)
    struct.pack_into("<I", vbr, 44, 2)            # kök klasör kümesi
    vbr[82:90] = b"FAT32   "
    vbr[510:512] = b"\x55\xAA"

    if mod == "mbrsiz":
        # bölüm yok: VBR kartın 0. sektöründe, adresler 0'dan başlar
        fark = BOLUM
    else:
        fark = 0
        mbr = bytearray(512)
        mbr[446 + 4] = 0x0C
        struct.pack_into("<II", mbr, 446 + 8, BOLUM, 60000000)
        mbr[510:512] = b"\x55\xAA"
        sektorler[0] = mbr
    sektorler[BOLUM - fark] = vbr

    # Kök klasör: 1. sektörü başka kayıtlarla doldur, AGIRLIK.BIN 2. sektörde
    kok = bytearray()
    kok += kayit(b"SAMSUNG    ", 0x08, 0, 0)                       # birim adı
    kok += kayit(b"SYSTEM~1   ", 0x16, 3, 0)                       # gizli klasör
    uzun = bytearray(32); uzun[0] = 0x41; uzun[11] = 0x0F           # uzun ad kaydı
    kok += uzun
    kok += kayit(b"FOTOGR~1JPG", 0x20, 4, 123456)
    kok += kayit(b"\xE5GIRLIK BIN", 0x20, 5, 532)                   # silinmiş eski kopya
    kok += kayit(b"AGIRLIK TXT", 0x20, 6, 532)                     # adı benzer, uzantı farklı
    kok += kayit(b"DCIM       ", 0x10, 8, 0)                       # klasör
    while len(kok) < 512:
        kok += kayit(b"BELGE%02d TXT" % (len(kok) // 32), 0x20, 9, 100)
    if mod != "dosyasiz":
        kok += kayit(b"AGIRLIK BIN", 0x20, DOSYA_KUME, 532)
    kok += bytes(32)                                                # klasör sonu
    kok += bytes(1024 - len(kok))
    sektorler[kume_sektor(2) - fark] = kok[:512]
    sektorler[kume_sektor(2) + 1 - fark] = kok[512:1024]

    d = icerik + bytes(1024 - len(icerik))
    sektorler[kume_sektor(DOSYA_KUME) - fark] = d[:512]
    sektorler[kume_sektor(DOSYA_KUME) + 1 - fark] = d[512:]

    yaz(sektorler, mod)


N_SEKTOR = 16   # fpga/sim/sd_kart_model.v ile aynı


def yaz(sektorler, mod):
    CIKTI.mkdir(parents=True, exist_ok=True)
    nolar = sorted(sektorler)
    assert len(nolar) <= N_SEKTOR
    with open(CIKTI / "sektorler.hex", "w") as f:
        for n in nolar:
            for b in sektorler[n]:
                f.write(f"{b:02x}\n")
        for _ in range(N_SEKTOR - len(nolar)):
            for _ in range(512):
                f.write("00\n")
    with open(CIKTI / "harita.hex", "w") as f:
        for n in nolar:
            f.write(f"{n:08x}\n")
        for _ in range(N_SEKTOR - len(nolar)):
            f.write("ffffffff\n")
    print(f"SD görüntüsü ({mod}): {len(nolar)} sektör -> {CIKTI}")


if __name__ == "__main__":
    main()
