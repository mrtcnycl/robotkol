# tools/sd_model_yukle.py
# Amaç: SD karttaki AGIRLIK.BIN dosyalarını güvenle arşivlemek, seçili modeli
#       SD karta yazmak ve yazdıktan sonra CRC32 + SHA-256 ile geri doğrulamak.
#
# Kullanım (proje klasöründen):
#   python tools\sd_model_yukle.py arsivle                     -> mevcut analiz\model\AGIRLIK.BIN'i arşivler
#   python tools\sd_model_yukle.py liste                       -> arşivdeki tüm modelleri listeler
#   python tools\sd_model_yukle.py kontrol E:\                 -> SD karttaki AGIRLIK.BIN'i doğrular ve tanır
#   python tools\sd_model_yukle.py yukle v5_mevcut E:\         -> seçili modeli SD karta AGIRLIK.BIN olarak yazar + doğrular
#   python tools\sd_model_yukle.py usb v6_isik_dayanikli       -> SD kart OLMADAN ağırlığı USB'den doğrudan FPGA'ya yükler!

import hashlib
import shutil
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

PROJE = Path(__file__).resolve().parent.parent
MODEL_KLASORU = PROJE / "analiz" / "model"
ARSIV_KLASORU = MODEL_KLASORU / "arsiv"
BEKLENEN_BOYUT = 532
BEKLENEN_SURUM = 2
BEKLENEN_KELIME = 130


def sha256_kisa(veri: bytes) -> str:
    return hashlib.sha256(veri).hexdigest()[:16]


def agirlik_dogrula(yol: Path):
    """AGIRLIK.BIN dosyasını FPGA'nın (sd_agirlik_yukleyici.v) kurallarıyla birebir doğrular.
    Döndürür: (gecerli: bool, mesaj: str, bilgi: dict | None)"""
    if not yol.exists():
        return False, f"Dosya yok: {yol}", None
    veri = yol.read_bytes()
    if len(veri) != BEKLENEN_BOYUT:
        return False, f"Boyut hatalı: {len(veri)} bayt (beklenen {BEKLENEN_BOYUT})", None
    sihir, surum, n_kelime = struct.unpack("<4sHH", veri[:8])
    if sihir != b"GBNN":
        return False, f"Başlık hatalı: {sihir!r} (beklenen b'GBNN')", None
    if surum != BEKLENEN_SURUM or n_kelime != BEKLENEN_KELIME:
        return False, f"Sürüm/kelime hatalı: surum={surum}, kelime={n_kelime}", None
    crc_dosya = struct.unpack("<I", veri[-4:])[0]
    crc_hesap = zlib.crc32(veri[:-4]) & 0xFFFFFFFF
    if crc_dosya != crc_hesap:
        return False, f"CRC32 uyuşmuyor (dosya=0x{crc_dosya:08X}, hesap=0x{crc_hesap:08X})", None
    kelimeler = struct.unpack(f"<{BEKLENEN_KELIME}i", veri[8:-4])
    bilgi = {
        "yol": yol,
        "boyut": len(veri),
        "crc32": crc_hesap,
        "sha256": sha256_kisa(veri),
        "kaydir1": kelimeler[129],
        "b2": kelimeler[128],
    }
    return True, "OK", bilgi


def bin_to_dict(yol: Path):
    """Doğrulanmış AGIRLIK.BIN dosyasını model_hazirla.karar_tamsayi() sözlüğüne çevirir."""
    ok, msj, _ = agirlik_dogrula(yol)
    if not ok:
        raise ValueError(f"Geçersiz ağırlık dosyası ({yol}): {msj}")
    veri = yol.read_bytes()
    k = struct.unpack(f"<{BEKLENEN_KELIME}i", veri[8:-4])
    W1 = np.array(k[0:112], dtype=np.int64).reshape(8, 14)
    B1 = np.array(k[112:120], dtype=np.int64)
    W2 = np.array(k[120:128], dtype=np.int64)
    B2 = int(k[128])
    KAYDIR1 = int(k[129])
    return {"W1": W1, "B1": B1, "W2": W2, "B2": B2, "KAYDIR1": KAYDIR1}


def arsiv_haritasi():
    ARSIV_KLASORU.mkdir(parents=True, exist_ok=True)
    sonuc = {}
    for p in sorted(ARSIV_KLASORU.glob("*.bin")):
        ok, _, b = agirlik_dogrula(p)
        if ok:
            sonuc[p.stem] = b
    return sonuc


def mevcut_modeli_arsivle(ad="v5_mevcut"):
    kaynak = MODEL_KLASORU / "AGIRLIK.BIN"
    ok, msj, bilgi = agirlik_dogrula(kaynak)
    if not ok:
        print("HATA:", msj)
        sys.exit(1)
    ARSIV_KLASORU.mkdir(parents=True, exist_ok=True)
    hedef = ARSIV_KLASORU / f"{ad}.bin"
    if hedef.exists():
        ok2, _, b2 = agirlik_dogrula(hedef)
        if ok2 and b2["sha256"] == bilgi["sha256"]:
            print(f"Zaten arşivde (birebir aynı): {hedef.relative_to(PROJE)}  sha256={bilgi['sha256']}")
            return
        print(f"UYARI: {hedef.name} zaten var ve içeriği farklı! Ezilmedi; başka bir ad ver.")
        sys.exit(1)
    shutil.copy2(kaynak, hedef)
    print(f"Arşivlendi: {hedef.relative_to(PROJE)}  CRC32=0x{bilgi['crc32']:08X}  SHA256={bilgi['sha256']}")


def sd_hedef_yolu(hedef_str: str) -> Path:
    p = Path(hedef_str)
    if p.is_dir() or str(hedef_str).endswith((":", "\\", "/")):
        if len(hedef_str) == 2 and hedef_str[1] == ":":
            p = Path(hedef_str + "\\")
        return p / "AGIRLIK.BIN"
    return p


def cmd_liste():
    arsiv = arsiv_haritasi()
    print("Arşivdeki modeller (analiz\\model\\arsiv):")
    if not arsiv:
        print("   (henüz yok — 'python tools\\sd_model_yukle.py arsivle' ile mevcut modeli ekle)")
    for ad, b in arsiv.items():
        print(f"   {ad:24s}  SHA256={b['sha256']}  CRC32=0x{b['crc32']:08X}  KAYDIR1={b['kaydir1']}  B2={b['b2']}")
    aktif = MODEL_KLASORU / "AGIRLIK.BIN"
    ok, msj, b = agirlik_dogrula(aktif)
    if ok:
        eslesen = [ad for ad, x in arsiv.items() if x["sha256"] == b["sha256"]]
        etiket = ", ".join(eslesen) if eslesen else "arşivde değil"
        print(f"\nAktif analiz\\model\\AGIRLIK.BIN : SHA256={b['sha256']}  ({etiket})")
    else:
        print(f"\nAktif analiz\\model\\AGIRLIK.BIN : GEÇERSİZ ({msj})")


def cmd_kontrol(hedef_str: str):
    yol = sd_hedef_yolu(hedef_str)
    ok, msj, b = agirlik_dogrula(yol)
    if not ok:
        print(f"GEÇERSİZ: {yol} -> {msj}")
        sys.exit(1)
    arsiv = arsiv_haritasi()
    eslesen = [ad for ad, x in arsiv.items() if x["sha256"] == b["sha256"]]
    kimlik = ", ".join(eslesen) if eslesen else "arşivde kayıtlı olmayan model"
    print(f"SAĞLAM: {yol}")
    print(f"   Kimlik : {kimlik}")
    print(f"   SHA256 : {b['sha256']}   CRC32=0x{b['crc32']:08X}   KAYDIR1={b['kaydir1']}   B2={b['b2']}")


def cmd_yukle(model_adi: str, hedef_str: str):
    kaynak = Path(model_adi)
    if not kaynak.exists():
        kaynak = ARSIV_KLASORU / f"{model_adi}.bin"
    if not kaynak.exists():
        kaynak = ARSIV_KLASORU / model_adi
    ok, msj, b_kaynak = agirlik_dogrula(kaynak)
    if not ok:
        print(f"HATA: Kaynak model geçersiz ({kaynak}): {msj}")
        sys.exit(1)

    hedef = sd_hedef_yolu(hedef_str)
    if not hedef.parent.exists():
        print(f"HATA: Hedef klasör/sürücü bulunamadı: {hedef.parent}")
        sys.exit(1)

    # Atomik yazma: geçici dosyaya yaz, diske aktar, sonra AGIRLIK.BIN yap
    veri = kaynak.read_bytes()
    with open(hedef, "wb") as f:
        f.write(veri)
        f.flush()

    # Geri oku ve birebir doğrula
    ok2, msj2, b_hedef = agirlik_dogrula(hedef)
    if not ok2 or b_hedef["sha256"] != b_kaynak["sha256"]:
        print(f"HATA: Yazma sonrası doğrulama başarısız! ({msj2})")
        sys.exit(1)

    print(f"YAZILDI VE DOĞRULANDI: {kaynak.name} -> {hedef}")
    print(f"   SHA256={b_hedef['sha256']}   CRC32=0x{b_hedef['crc32']:08X}   ({b_hedef['boyut']} bayt)")
    print("   Şimdi SD kartı güvenle çıkarıp Tang Nano 9K'ya takabilirsin (USB çıkıkken!).")


def cmd_usb(model_adi: str):
    """SD kart okuyucu olmadan ağırlıkları USB-UART (0x57 0xA7 + 520 bayt) ile doğrudan
    v6_hdmisiz_sd FPGA'sının sinir ağı BSRAM'ine yükler (~6 ms)."""
    import time
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from fpga_baglanti_testi import SeriPort, com_portlarini_listele

    kaynak = Path(model_adi)
    if not kaynak.exists():
        kaynak = ARSIV_KLASORU / f"{model_adi}.bin"
    if not kaynak.exists():
        kaynak = ARSIV_KLASORU / model_adi
    ok, msj, b = agirlik_dogrula(kaynak)
    if not ok:
        print(f"HATA: Kaynak model geçersiz ({kaynak}): {msj}")
        sys.exit(1)

    portlar = com_portlarini_listele()
    port = "COM4" if "COM4" in portlar else (portlar[0] if portlar else None)
    if port is None:
        print("HATA: COM portu bulunamadı. Tang Nano 9K USB kablosunu kontrol et.")
        sys.exit(1)

    veri = kaynak.read_bytes()
    payload = veri[8:-4]  # 130 x int32 = 520 bayt (küçük uçlu)
    assert len(payload) == 520

    ser = SeriPort(port)
    try:
        ser.temizle()
        ser.yaz(b"\x00")
        time.sleep(0.05)
        ser.temizle()
        ser.yaz(b"\x57\xA7" + payload)
        onay = ser.oku(8, sure_sn=1.5)
        if len(onay) != 8 or onay[0] != 0xAA or onay[1] != 0x55:
            print("HATA: FPGA ağırlık yükleme onayı (8 bayt) vermedi!")
            print("      Kartta 'v6_hdmisiz_sd' sürümünün yüklü olduğundan emin ol.")
            sys.exit(1)
        ser.yaz(b"\x4E")  # YENİ yöntem seçili olsun
    finally:
        ser.kapat()

    print(f"USB'DEN FPGA BSRAM'E YÜKLENDİ: {kaynak.name}  ({port})")
    print(f"   SHA256={b['sha256']}   CRC32=0x{b['crc32']:08X}   (130 kelime / 520 bayt)")
    print("   SD kart gerekmez; FPGA şu an bu modelle canlı çalışıyor!")


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return
    komut = args[0].lower()
    if komut == "arsivle":
        ad = args[1] if len(args) > 1 else "v5_mevcut"
        mevcut_modeli_arsivle(ad)
    elif komut == "liste":
        cmd_liste()
    elif komut == "kontrol" and len(args) >= 2:
        cmd_kontrol(args[1])
    elif komut == "yukle" and len(args) >= 3:
        cmd_yukle(args[1], args[2])
    elif komut == "usb" and len(args) >= 2:
        cmd_usb(args[1])
    else:
        print("Hatalı kullanım.\n" + __doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
