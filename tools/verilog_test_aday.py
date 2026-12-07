# tools/verilog_test_aday.py
# Amaç: Yeni Verilog modüllerini (pupil_detector_v2.v + aday_secici.v) bilgisayarda
# simüle edip, Python modeliyle (eski_yontem_sim.py + yeni_yontem.py) BİREBİR aynı
# sonucu verdiklerini kontrol etmek. FPGA'ya hiçbir şey yüklemez.
#
# Kontrol edilenler (her kare için):
#   1) Eski yöntemin çıkışları (pupil_valid, pupil_x/y, core_x/y, eşik) değişmedi mi?
#   2) Yeni aday seçicinin 4 adayı (puan, x, y ve 7 ham değer) Python ile aynı mı?
#
# Gerekenler: Icarus Verilog (iverilog, vvp)
# Kullanım (proje klasöründen):
#   py -3.9 tools\verilog_test_aday.py

import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eski_yontem_sim as sim   # noqa: E402
import yeni_yontem as yeni      # noqa: E402
import model_hazirla as model   # noqa: E402

PROJE = Path(__file__).resolve().parent.parent
SIM_KLASORU = PROJE / "fpga" / "sim"
CALISMA = SIM_KLASORU / "calisma"
VERILOG = [
    SIM_KLASORU / "tb_aday_secici.v",
    PROJE / "fpga" / "src" / "vision" / "pupil_detector_v2.v",
    PROJE / "fpga" / "src" / "vision" / "aday_secici.v",
    PROJE / "fpga" / "src" / "vision" / "sinir_agi.v",
]
AGIRLIK_HEX = PROJE / "analiz" / "model" / "agirlik.hex"


def arac_bul(ad):
    yol = shutil.which(ad)
    if yol:
        return yol
    yedek = Path(r"C:\iverilog\bin") / f"{ad}.exe"
    if yedek.exists():
        return str(yedek)
    print(f"HATA: {ad} bulunamadı. Icarus Verilog kurulu mu? (iverilog -V ile kontrol et)")
    sys.exit(1)


def test_karelerini_sec():
    """Farklı kişilerden ve durumlardan 12 kare: açık renk göz (FPGA kamerası),
    senin kaydın (kaşlı/saçlı kareler dahil) ve arkadaşının telefon videosu."""
    secim = [
        ("kisi2_acik_20261130_075655", [0, 63, 81, 132, 210]),
        ("ali_koyu_20261130_073109", [78, 141, 228, 252]),
        ("vid4_closeup_eye", [0, 111, 200]),
        ("kisi3_acik_20261201_062513", [12, 45, 78, 111]),   # küçük disk adayları için
    ]
    kareler, adlar = [], []
    for ad, numaralar in secim:
        try:
            tum = yeni.kareleri_oku(ad)
        except FileNotFoundError:
            continue
        for n in numaralar:
            if n < len(tum):
                kareler.append(tum[n])
                adlar.append(f"{ad}[{n}]")
    return kareler, adlar


def python_beklenen(kareler, q):
    d = sim.yeni_durum()
    beklenen = []
    for kare in kareler:
        v, x, y, _ = sim.kare_isle(kare, d)
        eski = (v, x, y, d["core_x"], d["core_y"], d["active_thresh"])
        adaylar = yeni.adaylari_sec(d["S"])
        yuvalar = [(puan, ax, ay, model.ham_oz(oz) + (int(oz[9]),)) for puan, ax, ay, oz in adaylar]
        b, nx, ny, z = model.karar_tamsayi_z(q, adaylar)
        beklenen.append((eski, yuvalar, (b, nx, ny, z)))
    return beklenen


def verilog_cikisini_oku(yol):
    sonuc = []
    for satir in open(yol, encoding="utf-8"):
        satir, ag_kismi = satir.strip().split(" # ")
        b, nx, ny, z, vurus = [int(t) for t in ag_kismi.split()]
        parcalar = satir.split(" | ")
        ilk = [int(v) for v in parcalar[0].split()]
        eski = tuple(ilk[1:7])
        yuvalar = []
        for i, p in enumerate(parcalar[1:]):
            v = [int(t) for t in p.split()]
            if v[0] == 1:
                yuvalar.append((v[1], v[2], v[3], tuple(v[4:16]), i))   # 11 ham + büyük disk puanı
        # Python listesi puana göre (eşitlikte yuva sırasıyla) sıralı; aynısını yap
        yuvalar.sort(key=lambda t: (-t[0], t[4]))
        sonuc.append((eski, [t[:4] for t in yuvalar], (b, nx, ny, z), vurus))
    return sonuc


def ag_ayni(py, v, aday_var):
    """Sinir ağı kararı aynı mı? Aday yoksa sadece 'bulunamadı' olması yeter."""
    if not aday_var:
        return v[0] == 0
    return py == v


def main():
    iverilog = arac_bul("iverilog")
    vvp = arac_bul("vvp")

    kareler, adlar = test_karelerini_sec()
    if not kareler:
        print("HATA: test karesi bulunamadı.")
        sys.exit(1)
    n = len(kareler)
    print(f"{n} test karesi hazırlanıyor...")

    CALISMA.mkdir(parents=True, exist_ok=True)
    with open(CALISMA / "sim_kareler.hex", "w") as f:
        for kare in kareler:
            for bayt in sim.hil_akisi(kare):
                f.write(f"{int(bayt):02x}\n")

    if not AGIRLIK_HEX.exists():
        print("HATA: analiz\\model\\agirlik.hex yok. Önce: py -3.9 tools\\model_hazirla.py")
        sys.exit(1)
    shutil.copy(AGIRLIK_HEX, CALISMA / "agirlik.hex")
    q = model.modeli_yukle()

    print("Python modeli hesaplıyor...")
    beklenen = python_beklenen(kareler, q)

    print("Verilog derleniyor (iverilog)...")
    r = subprocess.run([iverilog, "-g2005", "-o", str(CALISMA / "tb.vvp"), "-s", "tb_aday_secici",
                        f"-Ptb_aday_secici.KARE_SAYISI={n}"] + [str(v) for v in VERILOG],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print("DERLEME HATASI:\n" + r.stdout + r.stderr)
        sys.exit(1)

    print(f"Simülasyon çalışıyor (vvp) - kare başına birkaç saniye sürebilir...")
    r = subprocess.run([vvp, "-n", "tb.vvp"], cwd=str(CALISMA), capture_output=True, text=True)
    if r.returncode != 0 or not (CALISMA / "sim_cikis.txt").exists():
        print("SİMÜLASYON HATASI:\n" + r.stdout + r.stderr)
        sys.exit(1)

    verilog = verilog_cikisini_oku(CALISMA / "sim_cikis.txt")
    eski_ayni = aday_ayni = ag_ayni_say = 0
    for i, ((e_py, y_py, n_py), (e_v, y_v, n_v, vurus)) in enumerate(zip(beklenen, verilog)):
        ok_e = e_py == e_v
        ok_y = y_py == y_v
        ok_n = ag_ayni(n_py, n_v, len(y_py) > 0)
        eski_ayni += ok_e
        aday_ayni += ok_y
        ag_ayni_say += ok_n
        karar = f"bulundu ({n_v[1]},{n_v[2]})" if n_v[0] else "yok"
        print(f"   kare {i:2d} {adlar[i]:34s} eski: {'aynı' if ok_e else 'FARKLI'}  "
              f"4 aday: {'aynı' if ok_y else 'FARKLI'}  sinir ağı: {'aynı' if ok_n else 'FARKLI'}"
              f"  [{karar}, {vurus} vuruş]")
        if not ok_e:
            print(f"        Python eski: {e_py}\n        Verilog eski: {e_v}")
        if not ok_y:
            print(f"        Python adaylar : {[(a[0], a[1], a[2]) for a in y_py]}")
            print(f"        Verilog adaylar: {[(a[0], a[1], a[2]) for a in y_v]}")
        if not ok_n:
            print(f"        Python ağ : {n_py}\n        Verilog ağ: {n_v}")
    print()
    print(f"SONUÇ: eski yöntem {eski_ayni}/{n}, aday seçici {aday_ayni}/{n}, sinir ağı {ag_ayni_say}/{n} karede aynı.")
    if eski_ayni == n and aday_ayni == n and ag_ayni_say == n:
        print("BAŞARILI: Verilog modülleri Python modeliyle birebir aynı çalışıyor.")


if __name__ == "__main__":
    main()
