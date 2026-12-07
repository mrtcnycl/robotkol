# tools/model_hazirla.py
# Amaç: FPGA'ya gidecek SON modeli hazırlamak.
#   1) Bütün etiketli verilerle (bütün kişiler) küçük sinir ağını eğitir.
#   2) Ağırlıkları FPGA'nın kullanacağı TAMSAYI biçimine çevirir (nicemleme).
#      FPGA'da ondalıklı sayı yoktur; her şey tamsayı çarpma-toplama ve kaydırmadır.
#   3) Tamsayı ağın kararlarının ondalıklı ağla ne kadar aynı olduğunu ölçer.
#   4) Ağırlık dosyalarını yazar:
#        analiz\model\AGIRLIK.BIN  -> SD karta kopyalanacak dosya (ileride)
#        analiz\model\agirlik.hex  -> Verilog simülasyonu için aynı içerik
#        analiz\model\model.npz    -> Python için
#
# Tamsayı ağ (sinir_agi.v ile BİREBİR aynı hesap):
#   f[0..13] = 14 özellik (tamsayı; büyük disk 10 + küçük disk 4)
#   acc_j    = B1[j] + sum_i f[i] * W1[j][i]                (32 bit)
#   h_j      = min( max(acc_j, 0) >> KAYDIR1 , 32767 )
#   z        = B2 + sum_j h_j * W2[j]                       (32 bit)
#   Kazanan  = z'si en büyük aday (eşitlikte sıralama puanı yüksek olan, o da eşitse
#              önce gelen yuva).  z >= 0 ise "göz bebeği bulundu", değilse "yok".
#   ("yok" eşiği B2'nin içine katılmıştır.)
#
# Bellek düzeni (32 bit işaretli kelimeler, toplam 130 kelime, bellek 256 kelime):
#   0..111   : W1[j][i]   (adres = j*14 + i)
#   112..119 : B1[j]
#   120..127 : W2[j]
#   128      : B2
#   129      : KAYDIR1
#
# Kullanım (proje klasöründen):
#   py -3.9 tools\model_hazirla.py

import struct
import sys
import zlib
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import yeni_yontem as yeni  # noqa: E402

PROJE = Path(__file__).resolve().parent.parent
MODEL_KLASORU = PROJE / "analiz" / "model"

N_OZ = 14
N_GIZLI = yeni.GIZLI
FH = 8              # gizli katman çıkışının kesir biti
H_MAX = 32767
N_KELIME = 130
A_B1, A_W2, A_B2, A_KAYDIR = 112, 120, 128, 129


def ozellikler_ham(ham, buyuk_puan):
    """FPGA'daki gibi 11 ham değerden + büyük disk puanından 14 tamsayı özellik."""
    c, max2, p0, ymin, ymax, alt, kas, kc, kmax2, kmin, kmax = ham
    return [c, max2, p0, max2 - p0, ymin - c, ymax - c, alt - c, kas - c, max(c + 16 - kas, 0), buyuk_puan,
            kc, kmax2 - p0, kmin - kc, kmax - kc]


def ham_oz(oz):
    """yeni_yontem.py'nin özellik dizisinden 11 ham değer (donanımın sakladığı değerler)."""
    c, p0, kc = int(oz[0]), int(oz[2]), int(oz[10])
    return (c, int(oz[1]), p0, int(oz[4]) + c, int(oz[5]) + c, int(oz[6]) + c, int(oz[7]) + c,
            kc, int(oz[11]) + p0, int(oz[12]) + kc, int(oz[13]) + kc)


def nicemle(ag, ort, std, esik):
    """Ondalıklı ağı tamsayı ağa çevirir. Normalizasyon ilk katmana katılır."""
    W1 = ag.W1 / std[:, None]                       # (10, 8)
    b1 = ag.b1 - (ort / std) @ ag.W1                # (8,)
    f1 = 14
    while np.abs(W1).max() * 2 ** f1 > 32767 and f1 > 0:
        f1 -= 1
    W1q = np.round(W1 * 2 ** f1).astype(np.int64)
    B1q = np.round(b1 * 2 ** f1).astype(np.int64)
    kaydir1 = f1 - FH
    f2 = 14
    while np.abs(ag.W2).max() * 2 ** f2 > 32767 and f2 > 0:
        f2 -= 1
    W2q = np.round(ag.W2 * 2 ** f2).astype(np.int64)
    B2q = int(round((ag.b2 - esik) * 2 ** (FH + f2)))
    return {"W1": W1q.T.copy(), "B1": B1q, "W2": W2q, "B2": B2q, "KAYDIR1": kaydir1, "F1": f1, "F2": f2}


def tamsayi_z(q, f):
    """Bir adayın tamsayı ağ puanı (sinir_agi.v ile birebir)."""
    h = []
    for j in range(N_GIZLI):
        acc = int(q["B1"][j]) + sum(int(f[i]) * int(q["W1"][j][i]) for i in range(N_OZ))
        hj = (acc if acc > 0 else 0) >> q["KAYDIR1"]
        h.append(min(hj, H_MAX))
    return int(q["B2"]) + sum(h[j] * int(q["W2"][j]) for j in range(N_GIZLI))


def karar_tamsayi_z(q, adaylar):
    """adaylar: yeni_yontem.adaylari_sec() çıktısı (puana göre sıralı).
    Döndürür: (bulundu, x, y, kazananın z'si) - aday yoksa z = None."""
    en_iyi = None
    for sira, (puan, x, y, oz) in enumerate(adaylar):
        z = tamsayi_z(q, ozellikler_ham(ham_oz(oz), int(oz[9])))
        anahtar = (z, puan, -sira)         # puan = sıralama puanı (eşitlik bozucu)
        if en_iyi is None or anahtar > en_iyi[0]:
            en_iyi = (anahtar, x, y)
    if en_iyi is None:
        return 0, -1, -1, None
    z = en_iyi[0][0]
    return (1 if z >= 0 else 0), en_iyi[1], en_iyi[2], z


def karar_tamsayi(q, adaylar):
    b, x, y, _ = karar_tamsayi_z(q, adaylar)
    return (b, x, y) if b else (0, -1, -1)


def modeli_yukle():
    d = np.load(str(MODEL_KLASORU / "model.npz"))
    return {k: (d[k] if d[k].ndim else int(d[k])) for k in d.files}


def kelimeler(q):
    k = [int(q["W1"][j][i]) for j in range(N_GIZLI) for i in range(N_OZ)]
    k += [int(v) for v in q["B1"]] + [int(v) for v in q["W2"]] + [int(q["B2"]), int(q["KAYDIR1"])]
    assert len(k) == N_KELIME
    for v in k:
        assert -2 ** 31 <= v < 2 ** 31
    return k


def main():
    print("Veriler hazırlanıyor (bütün kişiler + yapay ışık değişimleri)... birkaç dakika sürer")
    tum = [o for adlar in yeni.KISILER.values() for ad in adlar for o in yeni.veri_hazirla_cogaltilmis(ad)]
    ag, ort, std, esik, n_poz = yeni.egit(tum)
    print(f"   {len(tum)} örnek (temiz + 6 ışık değişimi), {n_poz} doğru aday ile eğitildi. "
          f"'yok' eşiği: {esik:+.2f}")

    q = nicemle(ag, ort, std, esik)
    print(f"   Nicemleme: W1 x 2^{q['F1']}, W2 x 2^{q['F2']}, gizli katman kaydırma = {q['KAYDIR1']}")

    # Taşma kontrolü ve ondalıklı/tamsayı karar uyumu
    ayni = toplam = 0
    en_buyuk_acc = 0
    for _, adaylar, _ in tum:
        b_f, x_f, y_f = yeni.karar_ver(ag, ort, std, adaylar, esik)
        b_q, x_q, y_q = karar_tamsayi(q, adaylar)
        toplam += 1
        ayni += (b_f, x_f, y_f) == (b_q, x_q, y_q)
        for puan, _, _, oz in adaylar:
            f = ozellikler_ham(ham_oz(oz), int(oz[9]))
            assert f == [int(v) for v in oz], "ham değerlerden özellik hesabı tutarsız"
            for j in range(N_GIZLI):
                acc = int(q["B1"][j]) + sum(int(f[i]) * int(q["W1"][j][i]) for i in range(N_OZ))
                en_buyuk_acc = max(en_buyuk_acc, abs(acc))
    print(f"   Ondalıklı ağ ile tamsayı ağ {toplam} karenin {ayni} tanesinde aynı kararı verdi "
          f"(%{100 * ayni / toplam:.1f}).")
    print(f"   En büyük ara toplam: {en_buyuk_acc} (32 bit sınırı: {2 ** 31 - 1})")

    MODEL_KLASORU.mkdir(parents=True, exist_ok=True)
    k = kelimeler(q)
    # SD kart dosyası: "GBNN" + sürüm + kelime sayısı + kelimeler (küçük uçlu) + CRC32
    govde = struct.pack("<4sHH", b"GBNN", 2, len(k)) + struct.pack(f"<{len(k)}i", *k)  # sürüm 2: 14 özellik
    with open(MODEL_KLASORU / "AGIRLIK.BIN", "wb") as f:
        f.write(govde + struct.pack("<I", zlib.crc32(govde) & 0xFFFFFFFF))
    with open(MODEL_KLASORU / "agirlik.hex", "w") as f:
        for v in k:
            f.write(f"{v & 0xFFFFFFFF:08x}\n")
    np.savez(str(MODEL_KLASORU / "model.npz"), W1=q["W1"], B1=q["B1"], W2=q["W2"], B2=q["B2"],
             KAYDIR1=q["KAYDIR1"], F1=q["F1"], F2=q["F2"])
    boyut = (MODEL_KLASORU / "AGIRLIK.BIN").stat().st_size
    print(f"\nYazıldı: analiz\\model\\AGIRLIK.BIN ({boyut} bayt), agirlik.hex, model.npz")


if __name__ == "__main__":
    main()
