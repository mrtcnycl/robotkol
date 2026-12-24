"""
tools/ablasyon_goruntule.py
analiz/ablasyon/kayitlar/ icindeki bir veya birden fazla .npz kaydindan
esit aralikli 20 karelik gorsel denetim izgarasi (4x5 PNG) uretir ve
gercek canli FPGA kararlarini (fpga_bul, fpga_x, fpga_y) uzerine cizer.
Ayrica ortalama parlaklik (ROI Y) ve ham tespit ozetini basar.

Kullanim:
  python tools/ablasyon_goruntule.py              -> en son kaydi ciz
  python tools/ablasyon_goruntule.py --hepsi      -> tum kayitlari ciz
  python tools/ablasyon_goruntule.py <dosya.npz>  -> belirli kaydi ciz
"""
import sys
from pathlib import Path

import cv2
import numpy as np

PROJE = Path(__file__).resolve().parent.parent
KAYIT_DIR = PROJE / "analiz" / "ablasyon" / "kayitlar"
GORSEL_DIR = PROJE / "analiz" / "ablasyon" / "denetim_gorselleri"
GORSEL_DIR.mkdir(parents=True, exist_ok=True)
ROI = (90, 104, 230, 184)


def izgara_ciz(npz_yol: Path) -> Path:
    d = np.load(npz_yol, allow_pickle=True)
    kareler = d["kareler"]
    bul = d["fpga_bul"]
    fx = d["fpga_x"]
    fy = d["fpga_y"]
    n = len(kareler)
    idx = np.linspace(0, n - 1, min(20, n), dtype=int)

    # ROI parlaklik ortalamasi (kareler 160x120)
    roi_y = [float(kareler[i][ROI[1] // 2:ROI[3] // 2, ROI[0] // 2:ROI[2] // 2].mean()) for i in idx]
    ort_y = float(np.mean(roi_y))

    cols, rows = 5, 4
    w, h = 200, 150
    tuval = np.full((rows * (h + 22) + 34, cols * (w + 4) + 4, 3), 20, dtype=np.uint8)
    ad = npz_yol.stem
    bul_20 = int(sum(int(bul[i]) for i in idx))
    cv2.putText(
        tuval,
        f"{ad} | N={n} kare | 20 karede ham sinyal={bul_20}/20 | ROI Y={ort_y:.1f}",
        (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.52, (235, 235, 235), 1, cv2.LINE_AA
    )

    for k, fi in enumerate(idx):
        r_i, c_i = divmod(k, cols)
        y0 = 34 + r_i * (h + 22)
        x0 = 4 + c_i * (w + 4)
        im = kareler[fi]
        bgr = cv2.cvtColor(cv2.resize(im, (w, h), interpolation=cv2.INTER_LINEAR), cv2.COLOR_GRAY2BGR)
        # Gercek ROI sekli (sari)
        fs_kod = str(d["fs_kod"]) if "fs_kod" in d else "tam_sistem"
        if fs_kod == "s_kare":
            cv2.rectangle(bgr, (int(110 * w / 320), int(94 * h / 240)), (int(210 * w / 320), int(194 * h / 240)), (0, 210, 255), 1)
        elif fs_kod == "s_baklava":
            pts = np.array([
                [int(160 * w / 320), int(104 * h / 240)],
                [int(230 * w / 320), int(144 * h / 240)],
                [int(160 * w / 320), int(184 * h / 240)],
                [int(90 * w / 320), int(144 * h / 240)],
            ], dtype=np.int32)
            cv2.polylines(bgr, [pts], True, (0, 210, 255), 1)
        elif fs_kod == "s_yuvarlak":
            cv2.circle(bgr, (int(160 * w / 320), int(144 * h / 240)), int(52 * w / 320), (0, 210, 255), 1)
        else:
            rx1, ry1 = int(ROI[0] * w / 320), int(ROI[1] * h / 240)
            rx2, ry2 = int(ROI[2] * w / 320), int(ROI[3] * h / 240)
            cv2.rectangle(bgr, (rx1, ry1), (rx2, ry2), (0, 210, 255), 1)
        b = int(bul[fi])
        px, py = int(fx[fi]), int(fy[fi])
        if b:
            cx = int(round(px * w / 320.0))
            cy = int(round(py * h / 240.0))
            cv2.circle(bgr, (cx, cy), 6, (255, 0, 255), 2)
            cv2.drawMarker(bgr, (cx, cy), (0, 255, 200), cv2.MARKER_CROSS, 9, 1)
            etiket = f"#{k+1:02d} ({px},{py})"
            renk = (0, 255, 200)
        else:
            etiket = f"#{k+1:02d} YOK"
            renk = (80, 90, 255)
        cv2.putText(tuval, etiket, (x0 + 4, y0 + 15), cv2.FONT_HERSHEY_SIMPLEX, 0.44, renk, 1, cv2.LINE_AA)
        tuval[y0 + 20:y0 + 20 + h, x0:x0 + w] = bgr

    out = GORSEL_DIR / f"{ad}_20.png"
    cv2.imwrite(str(out), tuval)
    print(f"OK: {npz_yol.name} | N={n} | ROI_Y={ort_y:.1f} | ham_sinyal={bul_20}/20 | png={out}")
    return out


def main():
    dosyalar = sorted(KAYIT_DIR.glob("*.npz"), key=lambda p: p.stat().st_mtime)
    if not dosyalar:
        print("HATA: analiz/ablasyon/kayitlar icinde .npz yok.")
        sys.exit(1)
    if len(sys.argv) > 1 and sys.argv[1] == "--hepsi":
        hedefler = dosyalar
    elif len(sys.argv) > 1:
        hedefler = [Path(a) for a in sys.argv[1:]]
    else:
        hedefler = [dosyalar[-1]]
    for p in hedefler:
        izgara_ciz(p)


if __name__ == "__main__":
    main()
