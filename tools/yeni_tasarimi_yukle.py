# tools/yeni_tasarimi_yukle.py
# Amaç: İstenen tasarım/model sürümünü tek komutla kartın GEÇİCİ belleğine (SRAM) yüklemek.
#   Kalıcı belleğe (flash) dokunmaz; kart kapanıp açılınca arkadaşın tasarımı geri gelir.
#
# Sürümler fpga\v2\surumler\ klasöründedir:
#   v0_arkadas_orijinal  : arkadaşın orijinal tasarımı (sadece eski yöntem)
#   v2_kucuk_disk        : yeni yöntem, küçük diskli model (ışık çoğaltmasız)
#   v3_isik_cogaltmali   : yeni yöntem, ışık değişimleriyle eğitilmiş model (önerilen)
#
# Kullanım (proje klasöründen):
#   py -3.9 tools\yeni_tasarimi_yukle.py                      -> son derlenen tasarım, YENİ yöntem
#   py -3.9 tools\yeni_tasarimi_yukle.py eski                 -> son derlenen tasarım, ESKİ yöntem
#   py -3.9 tools\yeni_tasarimi_yukle.py --surum v2_kucuk_disk
#   py -3.9 tools\yeni_tasarimi_yukle.py --liste              -> mevcut sürümleri listeler

import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fpga_baglanti_testi import SeriPort, com_portlarini_listele  # noqa: E402

PROJE = Path(__file__).resolve().parent.parent
def _programci_bul():
    varsayilan = Path(r"C:\Gowin\Gowin_V1.9.11.03_Education_x64\Programmer\bin\programmer_cli.exe")
    if varsayilan.exists():
        return varsayilan
    gowin_kok = Path(r"C:\Gowin")
    if gowin_kok.exists():
        bulunan = sorted(gowin_kok.rglob("programmer_cli.exe"))
        if bulunan:
            return bulunan[-1]
    return varsayilan

PROGRAMCI = _programci_bul()
SON_FS = PROJE / "fpga" / "v2" / "impl" / "pnr" / "eye_tracker_9k_v2.fs"
SURUMLER = PROJE / "fpga" / "v2" / "surumler"


def main():
    args = sys.argv[1:]
    if "--liste" in args:
        print("Mevcut sürümler (fpga\\v2\\surumler):")
        for p in sorted(SURUMLER.glob("*.fs")):
            print("   ", p.stem)
        return
    surum = None
    if "--surum" in args:
        i = args.index("--surum")
        surum = args[i + 1] if i + 1 < len(args) else None
        args = args[:i] + args[i + 2:]
    yontem = args[0].lower() if args else "yeni"

    fs = SURUMLER / f"{surum}.fs" if surum else SON_FS
    if not fs.exists():
        print("HATA: tasarım dosyası yok:", fs)
        print("Sürümleri görmek için: py -3.9 tools\\yeni_tasarimi_yukle.py --liste")
        sys.exit(1)
    if not com_portlarini_listele():
        print("HATA: Kart bilgisayara bağlı değil. USB kablosunu tak ve tekrar dene.")
        sys.exit(1)

    print(f"Yükleniyor: {fs.name} -> kartın geçici belleği...")
    ortam = {k: v for k, v in os.environ.items() if not k.startswith("PYTHON")}  # programcının kendi Python'u
    r = subprocess.run([str(PROGRAMCI), "--device", "GW1NR-9C", "--run", "2", "--fsFile", str(fs)],
                       capture_output=True, text=True, env=ortam)
    cikti = r.stdout + r.stderr
    if "Finished" not in cikti:
        print("YÜKLEME BAŞARISIZ. Programcının çıktısı:\n" + cikti[-1500:])
        sys.exit(1)
    print("Yükleme tamam (Finished).")

    if surum == "v0_arkadas_orijinal":
        print("Kartta arkadaşın orijinal tasarımı çalışıyor (sadece eski yöntem).")
        return

    time.sleep(1.0)
    portlar = com_portlarini_listele()
    port = "COM4" if "COM4" in portlar else (portlar[0] if portlar else None)
    if port is None:
        print("Uyarı: yüklemeden sonra COM portu görünmüyor; kablo kopmuş olabilir.")
        sys.exit(1)
    ser = SeriPort(port)
    try:
        ser.temizle()
        ser.yaz(b"\x00")
        time.sleep(0.05)
        ser.yaz(b"\x4E" if yontem == "yeni" else b"\x45")
        time.sleep(0.05)
        ser.temizle()
        ser.yaz(b"\x54")
        p = ser.oku(8, sure_sn=1.0)
    finally:
        ser.kapat()
    if len(p) != 8 or p[0] != 0xAA:
        print("Uyarı: karttan cevap gelmedi.")
        sys.exit(1)
    secili = "YENİ" if (p[2] >> 3) & 1 else "ESKİ"
    print(f"Kartta yeni tasarım çalışıyor. Seçili yöntem: {secili}")


if __name__ == "__main__":
    main()
