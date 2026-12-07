# tools/yeni_yontem.py
# Amaç: YENİ yöntemin bilgisayardaki ilk denemesi (FPGA'ya geçmeden önce).
#
# Yeni yöntem 3 parçadan oluşur; hepsi FPGA'da yapılabilecek şekilde seçildi:
#   1) ADAY ÜRETME: Eski yöntemin taradığı aynı 16 satırlık tampondan, gevşetilmiş
#      şartlarla en iyi K=4 aday tutulur. Birbirine çok yakın adaylar tek aday sayılır
#      (akış sırasında, donanımda kolay yapılacak şekilde).
#   2) ÖZELLİKLER (şekil + kontrast): Her aday için donanımda zaten hesaplanan
#      değerler: disk koyuluğu, disk içi homojenlik, sağ/sol/alt kontrast, kaş testi, konum...
#   3) KÜÇÜK SİNİR AĞI: 14 özellik -> 8 gizli nöron -> 1 puan. 4 adaydan puanı en yüksek
#      olan seçilir; hiçbirinin puanı eşiği geçmezse "göz bebeği yok" denir.
#
# Eğitim ve test FARKLI KİŞİLERLE yapılır:
#   - arkadaşın (vid1, vid4) ile eğit -> senin kaydında test et
#   - senin kaydınla eğit             -> arkadaşının videolarında test et
#
# Sonuçlar analiz\yeni_yontem\<kayıt>_yeni.csv dosyalarına yazılır ve
#   py -3.9 tools\olc.py --yeni
# ile eski yöntemle aynı ölçütlerle puanlanır.
#
# Kullanım (proje klasöründen):
#   py -3.9 tools\yeni_yontem.py

import csv
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eski_yontem_sim as sim  # noqa: E402

PROJE = Path(__file__).resolve().parent.parent
KARE_KLASORU = PROJE / "analiz" / "kareler"
KAYIT_KLASORU = PROJE / "analiz" / "kayitlar"
ETIKET_KLASORU = PROJE / "analiz" / "etiketler"
CIKTI_KLASORU = PROJE / "analiz" / "yeni_yontem"

K = 4                 # tutulan aday sayısı
BASTIRMA_PX = 12      # bu kadar yakın iki aday tek aday sayılır (320x240 pikseli)
POZITIF_PX = 10       # etikete bu kadar yakın aday "doğru aday" sayılır
GIZLI = 8             # sinir ağının gizli katmanındaki nöron sayısı

def kisileri_bul():
    """Etiketi olan kayıtları kişiye göre gruplar (eğitim/test ayrımı kişiye göre yapılır).
    Telefon videoları (analiz\\kareler) arkadaşına, FPGA kamera kayıtları (analiz\\kayitlar)
    sana aittir. Yeni bir kişi eklenince buraya kendi grubu eklenecek."""
    kisiler = {}
    for etiket in sorted(ETIKET_KLASORU.glob("*.csv")):
        ad = etiket.stem
        if ad.startswith("yapay_"):
            continue    # yapay zekâyla üretilmiş test görüntüleri: SADECE test, eğitime girmez
        if (KARE_KLASORU / f"{ad}.npz").exists():
            kisi = "arkadas"
        elif (KAYIT_KLASORU / f"{ad}.npz").exists():
            # Kamera kaydında kişi adı kaydın içinde saklı ("deneme" kayıtları da sensin)
            kisi = str(np.load(str(KAYIT_KLASORU / f"{ad}.npz"))["kisi"])
            kisi = "ali" if kisi == "deneme" else kisi
        else:
            continue
        kisiler.setdefault(kisi, []).append(ad)
    return kisiler


KISILER = kisileri_bul()

OZELLIK_ADLARI = ["c_disc", "max2", "p0", "yayilma", "yan_min", "yan_max", "alt",
                  "kas_alti", "kas_farki", "eski_puan",
                  "k_disc", "k_yayilma", "k_yan_min", "k_yan_max"]


# ---------------------------------------------------------------------------
# 1) Aday üretme + özellikler
# ---------------------------------------------------------------------------
def ozellik_haritalari(S):
    """Her aday merkezi (gc, cc) için özellik haritaları.
    İki disk kullanılır (1 alt-hücre = 2 piksel):
      - BÜYÜK disk (eski yöntemle aynı, 16x12 piksel): koyu gözde irisi yakalar.
      - KÜÇÜK disk (yaklaşık 8 piksel): açık renk gözde sadece göz bebeği koyu olduğu
        için gerekir. Merkez, (0,±2), (±2,0), (±2,±2); çevre aynı satırda ±5/±6.
    Aday = büyük disk şartı VEYA küçük disk şartı. Sıralama puanı, şartı sağlayan
    diskin puanı (ikisi de sağlıyorsa büyüğü). Sinir ağına 14 özellik verilir.
    (tools/aday_deneyi.py'deki C seçeneği; donanımda pupil_detector_v2 + aday_secici)"""
    g = sim.GC[:, None]
    c = sim.CC[None, :]

    def A(dg, dc):
        return S[g + dg, c + dc]

    # --- büyük disk ---
    p = np.stack([A(0, 0), A(-3, 0), A(3, 0), A(0, -4), A(0, 4),
                  A(-3, -3), A(-3, 3), A(3, -3), A(3, 3)])
    sirali = np.sort(p, axis=0)
    max1, max2, p0 = sirali[8], sirali[7], p[0]
    c_disc = (p.sum(axis=0) - max1) >> 3
    yan_a = np.maximum(A(0, -11), A(0, -14))
    yan_b = np.maximum(A(0, 11), A(0, 14))
    yan_min, yan_max = np.minimum(yan_a, yan_b), np.maximum(yan_a, yan_b)
    alt = A(10, 0)
    kas_alti = A(13, 0)
    py = np.broadcast_to(2 * g + 2, c_disc.shape)
    px = np.broadcast_to(2 * c + 36, c_disc.shape)
    kas_farki = np.maximum(c_disc + 16 - kas_alti, 0)
    ust_ceza = 3 * np.maximum(118 - py, 0)

    puan = (4 * (128 - c_disc) + 2 * (128 - max2) + 2 * np.clip(yan_min - c_disc, 0, 32)
            + np.clip(yan_max - c_disc, 0, 48) + np.clip(alt - c_disc, 0, 36)
            - 4 * kas_farki - ust_ceza)

    # --- küçük disk ---
    q = np.stack([A(0, 0), A(-2, 0), A(2, 0), A(0, -2), A(0, 2),
                  A(-2, -2), A(-2, 2), A(2, -2), A(2, 2)])
    qs = np.sort(q, axis=0)
    kmax1, kmax2 = qs[8], qs[7]
    k_disc = (q.sum(axis=0) - kmax1) >> 3
    k_a = np.maximum(A(0, -5), A(0, -6))
    k_b = np.maximum(A(0, 5), A(0, 6))
    k_min, k_max = np.minimum(k_a, k_b), np.maximum(k_a, k_b)
    k_alt = A(3, 0)
    k_puan = (4 * (128 - k_disc) + 2 * (128 - kmax2) + 2 * np.clip(k_min - k_disc, 0, 32)
              + np.clip(k_max - k_disc, 0, 48) + np.clip(alt - k_disc, 0, 36)
              - 4 * np.maximum(k_disc + 16 - kas_alti, 0) - ust_ceza)

    buyuk_ok = (c_disc < 104) & (max2 < 124) & (max2 - p0 <= 48) & (yan_max - c_disc >= 8)
    kucuk_ok = (k_disc < 104) & (kmax2 < 124) & (kmax2 - p0 <= 48) & (k_max - k_disc >= 12) & (k_alt - k_disc >= 0)
    aday = buyuk_ok | kucuk_ok
    sira_puani = np.maximum(np.where(buyuk_ok, puan, -9999), np.where(kucuk_ok, k_puan, -9999))

    # Not: x,y konumu özellik olarak KULLANILMIYOR; ilk denemede ağ kameranın tutuluş
    # yerini ezberledi ve başka kişide/kamerada çok kötüleşti.
    oz = np.stack([c_disc, max2, p0, max2 - p0, yan_min - c_disc, yan_max - c_disc,
                   alt - c_disc, kas_alti - c_disc, kas_farki, puan,
                   k_disc, kmax2 - p0, k_min - k_disc, k_max - k_disc], axis=-1)
    return aday, sira_puani, px, py, oz


def adaylari_sec(S):
    """Akış sırasıyla (satır artan, sütun azalan) en iyi K adayı tutar - donanım mantığı."""
    aday, puan, px, py, oz = ozellik_haritalari(S)
    gi, ci = np.nonzero(aday)
    sira = np.lexsort((-px[gi, ci], py[gi, ci]))       # tarama sırası
    yuvalar = []                                       # [puan, x, y, özellikler]
    for k in sira:
        g_, c_ = gi[k], ci[k]
        s, x, y = int(puan[g_, c_]), int(px[g_, c_]), int(py[g_, c_])
        yakin = next((i for i, v in enumerate(yuvalar)
                      if abs(v[1] - x) <= BASTIRMA_PX and abs(v[2] - y) <= BASTIRMA_PX), None)
        if yakin is not None:
            if s > yuvalar[yakin][0]:
                yuvalar[yakin] = [s, x, y, oz[g_, c_]]
        elif len(yuvalar) < K:
            yuvalar.append([s, x, y, oz[g_, c_]])
        else:
            en_kotu = min(range(K), key=lambda i: yuvalar[i][0])
            if s > yuvalar[en_kotu][0]:
                yuvalar[en_kotu] = [s, x, y, oz[g_, c_]]
    yuvalar.sort(key=lambda v: -v[0])
    return yuvalar


def kareleri_oku(ad):
    """Kayıttaki kareleri 320x240'a getirir (kamera kayıtları 160x120 -> 2 kat büyütülür)."""
    yol = KARE_KLASORU / f"{ad}.npz"
    if not yol.exists():
        yol = KAYIT_KLASORU / f"{ad}.npz"
    k = np.load(str(yol))["kareler"]
    if k.shape[1] == 120:
        k = np.repeat(np.repeat(k, 2, axis=1), 2, axis=2)
    return k


def etiketleri_oku(ad):
    with open(ETIKET_KLASORU / f"{ad}.csv", encoding="utf-8") as f:
        return {int(s["kare_no"]): (int(s["durum"]), int(s["x"]), int(s["y"])) for s in csv.DictReader(f)}


ROI_KUTU = (90, 104, 230, 184)
ROI_MERKEZ = (160.0, 144.0)


def _etiket_olcekle(et, s):
    """Kutu merkezi etrafında s kat ölçeklenen karede etiketin yeni yeri."""
    durum, x, y = et
    if durum != 1 or s == 1.0:
        return et
    nx = int(round(ROI_MERKEZ[0] + s * (x - ROI_MERKEZ[0])))
    ny = int(round(ROI_MERKEZ[1] + s * (y - ROI_MERKEZ[1])))
    if not (ROI_KUTU[0] <= nx < ROI_KUTU[2] and ROI_KUTU[1] <= ny < ROI_KUTU[3]):
        return (0, -1, -1)
    return (1, nx, ny)


def veri_hazirla(ad, bozma=None, olcek=1.0):
    """bozma: kareye uygulanacak yapay değişim (veri çoğaltma için), yoksa None.
    olcek: kare kutu merkezi etrafında bu kat büyütülür/küçültülür (etiketler de)."""
    import cv2  # sadece çoğaltmada gerekir
    kareler = kareleri_oku(ad)
    etiketler = etiketleri_oku(ad)
    d = sim.yeni_durum()
    ornekler = []   # her kare: (kare_no, adaylar, etiket)
    if olcek != 1.0:
        M = np.float32([[olcek, 0, ROI_MERKEZ[0] * (1 - olcek)], [0, olcek, ROI_MERKEZ[1] * (1 - olcek)]])
    for i, kare in enumerate(kareler):
        if olcek != 1.0:
            kare = cv2.warpAffine(kare, M, (320, 240), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        sim.kare_isle(kare if bozma is None else bozma(kare), d)      # aynı tamponu (S) üretir
        if i in etiketler:
            ornekler.append((i, adaylari_sec(d["S"]), _etiket_olcekle(etiketler[i], olcek)))
    return ornekler


# Veri çoğaltma: eğitimde görüntüler yapay olarak karartılıp aydınlatılır, kontrastı
# değiştirilir. Böylece model farklı ışık koşullarına dayanıklı olur
# (tools/parlaklik_deneyi.py ile ölçüldü). Etiketler değişmez.
def _parlaklik(k, fark):
    return np.clip(k.astype(np.int32) + fark, 0, 255).astype(np.uint8)


def _kontrast(k, kat, merkez):
    return np.clip((k.astype(np.float64) - 128) * kat + merkez, 0, 255).astype(np.uint8)


COGALTMA = [
    lambda k: _parlaklik(k, -25),
    lambda k: _parlaklik(k, -60),
    lambda k: _parlaklik(k, +25),
    lambda k: _kontrast(k, 0.75, 128),
    lambda k: _kontrast(k, 0.5, 100),
    lambda k: _kontrast(k, 1.25, 128),
]


# Ek çoğaltma (v4): çok yüksek kontrast (bembeyaz göz akı, simsiyah göz bebeği) ve
# farklı kamera uzaklıkları (ölçek). (bozma, ölçek) çiftleri.
COGALTMA_EK = [
    (lambda k: _kontrast(k, 1.7, 128), 1.0),
    (lambda k: _kontrast(k, 2.2, 140), 1.0),
    (None, 1.25),
    (None, 0.8),
]


def veri_hazirla_cogaltilmis(ad, ek=False):
    """Temiz kareler + 6 yapay ışık değişimi (+ ek=True ise güçlü kontrast ve ölçek).
    Sadece EĞİTİM için kullanılır."""
    tum = veri_hazirla(ad)
    for f in COGALTMA:
        tum += veri_hazirla(ad, f)
    if ek:
        for f, s in COGALTMA_EK:
            tum += veri_hazirla(ad, f, s)
    return tum


# ---------------------------------------------------------------------------
# 2) Küçük sinir ağı (numpy ile)
# ---------------------------------------------------------------------------
def ozellik_matrisi(ornekler):
    X, Y, kare_ix = [], [], []
    for n, (_, adaylar, (durum, ex, ey)) in enumerate(ornekler):
        for a in adaylar:
            X.append(a[3])
            dogru = durum == 1 and np.hypot(a[1] - ex, a[2] - ey) <= POZITIF_PX
            Y.append(1.0 if dogru else 0.0)
            kare_ix.append(n)
    return np.array(X, dtype=np.float64), np.array(Y), np.array(kare_ix)


class KucukAg:
    def __init__(self, n_giris, tohum=0):
        r = np.random.default_rng(tohum)
        self.W1 = r.normal(0, 0.5, (n_giris, GIZLI))
        self.b1 = np.zeros(GIZLI)
        self.W2 = r.normal(0, 0.5, GIZLI)
        self.b2 = 0.0

    def ileri(self, Xn):
        h = np.maximum(Xn @ self.W1 + self.b1, 0)
        return h @ self.W2 + self.b2, h

    def egit(self, Xn, Y, tur=3000, ogrenme=0.01, l2=1e-3):
        poz_agirlik = max(1.0, (len(Y) - Y.sum()) / max(Y.sum(), 1))  # dengesiz veri
        w = np.where(Y == 1, poz_agirlik, 1.0)
        params = [self.W1, self.b1, self.W2]
        m = [np.zeros_like(p) for p in params] + [0.0]
        v = [np.zeros_like(p) for p in params] + [0.0]
        for t in range(1, tur + 1):
            z, h = self.ileri(Xn)
            p = 1 / (1 + np.exp(-z))
            dz = (p - Y) * w / w.sum()
            gW2 = h.T @ dz + l2 * self.W2
            gb2 = dz.sum()
            dh = np.outer(dz, self.W2) * (h > 0)
            gW1 = Xn.T @ dh + l2 * self.W1
            gb1 = dh.sum(axis=0)
            grads = [gW1, gb1, gW2, gb2]
            for i, g in enumerate(grads):
                m[i] = 0.9 * m[i] + 0.1 * g
                v[i] = 0.999 * v[i] + 0.001 * g * g
                adim = ogrenme * (m[i] / (1 - 0.9 ** t)) / (np.sqrt(v[i] / (1 - 0.999 ** t)) + 1e-8)
                if i == 0:
                    self.W1 -= adim
                elif i == 1:
                    self.b1 -= adim
                elif i == 2:
                    self.W2 -= adim
                else:
                    self.b2 -= adim


# ---------------------------------------------------------------------------
# 3) Karar ve sonuç yazma
# ---------------------------------------------------------------------------
def karar_ver(ag, ort, std, adaylar, esik):
    if not adaylar:
        return 0, -1, -1
    X = (np.array([a[3] for a in adaylar], dtype=np.float64) - ort) / std
    z, _ = ag.ileri(X)
    en_iyi = int(np.argmax(z))
    if z[en_iyi] < esik:
        return 0, -1, -1
    return 1, adaylar[en_iyi][1], adaylar[en_iyi][2]


def esik_sec(ag, ort, std, egitim):
    """'Yok' eşiğini EĞİTİM verisinde seçer. Puanlama: doğru yer (<=15 px) +1,
    yanlış yer (>15 px) -1, yanlış alarm -1, kaçırma 0. Yani 'emin değilsen yok de'
    yanlış yer göstermekten iyidir; ama her şeye 'yok' demek de puan kazandırmaz."""
    en_iyi_esik, en_iyi_puan = 0.0, -1e9
    for esik in np.linspace(-4, 4, 33):
        puan = 0
        for _, adaylar, (durum, ex, ey) in egitim:
            b, x, y = karar_ver(ag, ort, std, adaylar, esik)
            if not b:
                continue
            if durum == 1 and np.hypot(x - ex, y - ey) <= 15:
                puan += 1
            else:
                puan -= 1
        if puan > en_iyi_puan:
            en_iyi_esik, en_iyi_puan = float(esik), puan
    return en_iyi_esik


def egit(egitim):
    X, Y, _ = ozellik_matrisi(egitim)
    ort, std = X.mean(axis=0), X.std(axis=0) + 1e-6
    ag = KucukAg(X.shape[1])
    ag.egit((X - ort) / std, Y)
    return ag, ort, std, esik_sec(ag, ort, std, egitim), int(Y.sum())


def sonuclari_yaz(ad, ornekler, ag, ort, std, esik, ek="_yeni"):
    CIKTI_KLASORU.mkdir(parents=True, exist_ok=True)
    with open(CIKTI_KLASORU / f"{ad}{ek}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["kare_no", "bulundu", "x", "y", "aday_sayisi", "dogru_aday_listede"])
        for i, adaylar, (durum, ex, ey) in ornekler:
            b, x, y = karar_ver(ag, ort, std, adaylar, esik)
            listede = int(durum == 1 and any(np.hypot(a[1] - ex, a[2] - ey) <= POZITIF_PX for a in adaylar))
            w.writerow([i, b, x, y, len(adaylar), listede])


def main():
    print("Adaylar ve özellikler hesaplanıyor...")
    veri = {kisi: {ad: veri_hazirla(ad) for ad in adlar} for kisi, adlar in KISILER.items()}

    # Aday listesinin kalitesi: gerçek göz bebeği ilk K adayın içinde mi?
    for kisi, kayitlar in veri.items():
        for ad, orn in kayitlar.items():
            var = [o for o in orn if o[2][0] == 1]
            listede = sum(any(np.hypot(a[1] - o[2][1], a[2] - o[2][2]) <= POZITIF_PX for a in o[1]) for o in var)
            print(f"   {ad}: göz bebeği görünen {len(var)} karenin {listede} tanesinde doğru aday ilk {K} içinde "
                  f"(%{100 * listede / max(len(var), 1):.1f})")

    # A) KİŞİYE GÖRE AYRIM (asıl test): test kişisinin hiçbir karesi eğitimde yok
    for test_kisi in KISILER:
        egitim = [o for kisi, kay in veri.items() if kisi != test_kisi for orn in kay.values() for o in orn]
        ag, ort, std, esik, n_poz = egit(egitim)
        print(f"\n[Kişi ayrımı] Eğitim: {test_kisi} HARİÇ ({len(egitim)} kare, {n_poz} doğru aday,"
              f" 'yok' eşiği {esik:+.2f})  ->  test: {test_kisi}")
        for ad, orn in veri[test_kisi].items():
            sonuclari_yaz(ad, orn, ag, ort, std, esik, "_yeni")
            print(f"   yazıldı: analiz\\yeni_yontem\\{ad}_yeni.csv")
        np.savez(str(CIKTI_KLASORU / f"model_test_{test_kisi}.npz"), W1=ag.W1, b1=ag.b1, W2=ag.W2,
                 b2=ag.b2, ort=ort, std=std, esik=esik, ozellikler=np.array(OZELLIK_ADLARI))

    # B) KAYDA GÖRE AYRIM (ek test): FPGA kamerası kayıtlarının her biri, o kayıt HARİÇ
    #    bütün verilerle eğitilen modelle test edilir. Aynı kişi (sen) eğitimde de var;
    #    bu yüzden "başka kişide çalışır" kanıtı DEĞİLDİR, "aynı kamerada başka günde/
    #    başka kayıtta çalışır mı" sorusunu cevaplar.
    if "ali" in veri and len(veri["ali"]) > 1:
        print("\n[Kayıt ayrımı] (aynı kişi, farklı kayıt)")
        for test_ad, test_orn in veri["ali"].items():
            egitim = [o for kay in veri.values() for ad, orn in kay.items() if ad != test_ad for o in orn]
            ag, ort, std, esik, _ = egit(egitim)
            sonuclari_yaz(test_ad, test_orn, ag, ort, std, esik, "_yeni_kayit")
            print(f"   {test_ad}: 'yok' eşiği {esik:+.2f} -> analiz\\yeni_yontem\\{test_ad}_yeni_kayit.csv")

    print("\nKarşılaştırma için:")
    print("   py -3.9 tools\\olc.py --yeni          (kişiye göre ayrım - asıl test)")
    print("   py -3.9 tools\\olc.py --yeni-kayit    (kayda göre ayrım - ek test)")


if __name__ == "__main__":
    main()
