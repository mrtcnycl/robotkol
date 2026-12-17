# tools/fpga_baglanti_testi.py
# Amaç: Tang Nano 9K'nın USB üzerinden bilgisayarla konuşabildiğini kontrol etmek.
# FPGA'ya program YÜKLEMEZ, hiçbir ayarı değiştirmez. Sadece FPGA'ya
# "durumunu söyle" (T komutu) diye sorar ve gelen 8 baytlık cevabı okur.
#
# Kullanım:
#   py -3.9 tools\fpga_baglanti_testi.py          -> bütün COM portlarını dener
#   py -3.9 tools\fpga_baglanti_testi.py COM7     -> sadece COM7'yi dener

import ctypes
import sys
import time
import winreg
from ctypes import wintypes

BAUD = 921600

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value
PURGE_HEPSI = 0x0001 | 0x0002 | 0x0004 | 0x0008


class DCB(ctypes.Structure):
    _fields_ = [
        ("DCBlength", wintypes.DWORD),
        ("BaudRate", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("wReserved", wintypes.WORD),
        ("XonLim", wintypes.WORD),
        ("XoffLim", wintypes.WORD),
        ("ByteSize", wintypes.BYTE),
        ("Parity", wintypes.BYTE),
        ("StopBits", wintypes.BYTE),
        ("XonChar", ctypes.c_char),
        ("XoffChar", ctypes.c_char),
        ("ErrorChar", ctypes.c_char),
        ("EofChar", ctypes.c_char),
        ("EvtChar", ctypes.c_char),
        ("wReserved1", wintypes.WORD),
    ]


class COMMTIMEOUTS(ctypes.Structure):
    _fields_ = [
        ("ReadIntervalTimeout", wintypes.DWORD),
        ("ReadTotalTimeoutMultiplier", wintypes.DWORD),
        ("ReadTotalTimeoutConstant", wintypes.DWORD),
        ("WriteTotalTimeoutMultiplier", wintypes.DWORD),
        ("WriteTotalTimeoutConstant", wintypes.DWORD),
    ]


class SeriPort:
    """Projedeki hil_verify_and_capture.py ile aynı Windows seri port yöntemi."""

    def __init__(self, port, baud=BAUD):
        self.k32 = ctypes.windll.kernel32
        self.k32.CreateFileW.restype = wintypes.HANDLE
        self.handle = self.k32.CreateFileW(
            "\\\\.\\" + port, GENERIC_READ | GENERIC_WRITE, 0, None, OPEN_EXISTING, 0, None
        )
        if self.handle == INVALID_HANDLE_VALUE or self.handle is None:
            hata = self.k32.GetLastError()
            if hata == 5:
                raise RuntimeError("port başka bir program tarafından kullanılıyor (Windows hata 5)")
            raise RuntimeError(f"port açılamadı (Windows hata {hata})")

        self.k32.SetupComm(self.handle, 65536, 65536)
        dcb = DCB()
        dcb.DCBlength = ctypes.sizeof(DCB)
        self.k32.GetCommState(self.handle, ctypes.byref(dcb))
        dcb.BaudRate = baud
        dcb.ByteSize = 8
        dcb.Parity = 0
        dcb.StopBits = 0
        dcb.flags = 0x00001011
        if not self.k32.SetCommState(self.handle, ctypes.byref(dcb)):
            self.kapat()
            raise RuntimeError("port hızı ayarlanamadı")

        zaman = COMMTIMEOUTS(10, 0, 50, 0, 3000)
        self.k32.SetCommTimeouts(self.handle, ctypes.byref(zaman))
        self.temizle()

    def temizle(self):
        self.k32.PurgeComm(self.handle, PURGE_HEPSI)

    def yaz(self, veri):
        yazilan = wintypes.DWORD(0)
        tampon = ctypes.create_string_buffer(veri, len(veri))
        self.k32.WriteFile(self.handle, tampon, len(veri), ctypes.byref(yazilan), None)

    def oku(self, n, sure_sn=1.0):
        sonuc = bytearray()
        baslangic = time.perf_counter()
        tampon = ctypes.create_string_buffer(8192)
        okunan = wintypes.DWORD(0)
        while len(sonuc) < n and (time.perf_counter() - baslangic) < sure_sn:
            ok = self.k32.ReadFile(self.handle, tampon, n - len(sonuc), ctypes.byref(okunan), None)
            if ok and okunan.value > 0:
                sonuc.extend(tampon.raw[:okunan.value])
        return bytes(sonuc)

    def kapat(self):
        if self.handle and self.handle != INVALID_HANDLE_VALUE:
            self.k32.CloseHandle(self.handle)
            self.handle = None


def com_portlarini_listele():
    usb_portlar, diger_portlar = [], []
    try:
        anahtar = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\SERIALCOMM")
    except OSError:
        return []
    i = 0
    while True:
        try:
            ad, deger, _ = winreg.EnumValue(anahtar, i)
        except OSError:
            break
        ad_k = str(ad).lower()
        p = str(deger)
        # Bluetooth sanal COM portlarını (BthModem) atla — Windows hata 121 verir
        if "bth" not in ad_k:
            if any(k in ad_k for k in ("vcp", "usbser", "silab", "ftdi", "ch34")):
                usb_portlar.append(p)
            else:
                diger_portlar.append(p)
        i += 1
    winreg.CloseKey(anahtar)
    sirala = lambda lst: sorted(lst, key=lambda p: int("".join(c for c in p if c.isdigit()) or 0))
    return sirala(usb_portlar) + sirala(diger_portlar)


def telemetri_coz(p):
    durum = p[2]
    return {
        "goz_bebegi_bulundu": bool(durum & 0x01),
        "goz_bebegi_x": (((durum >> 1) & 1) << 8) | p[3],
        "goz_bebegi_y": p[4],
        "kamera_ayarlandi": bool((durum >> 6) & 1),
        "goruntu_akiyor": bool((durum >> 5) & 1),
        "esik": p[7],
    }


def portu_dene(port):
    try:
        ser = SeriPort(port)
    except RuntimeError as e:
        print(f"  {port}: {e}")
        return False
    try:
        ser.temizle()
        ser.yaz(b"\x54")  # 'T' = durum sorgusu
        cevap = ser.oku(8, sure_sn=1.0)
    finally:
        ser.kapat()

    if len(cevap) == 8 and cevap[0] == 0xAA and cevap[1] == 0x55:
        t = telemetri_coz(cevap)
        print(f"  {port}: FPGA CEVAP VERDİ")
        print(f"     kamera ayarlandı : {'EVET' if t['kamera_ayarlandi'] else 'HAYIR'}")
        print(f"     görüntü akıyor   : {'EVET' if t['goruntu_akiyor'] else 'HAYIR'}")
        print(f"     göz bebeği       : {'BULUNDU' if t['goz_bebegi_bulundu'] else 'ARANIYOR'}"
              f"  (x={t['goz_bebegi_x']}, y={t['goz_bebegi_y']})")
        print(f"     eşik             : {t['esik']}")
        return True

    print(f"  {port}: açıldı ama beklenen cevap gelmedi ({len(cevap)} bayt: {cevap.hex()})")
    return False


def main():
    if len(sys.argv) > 1:
        portlar = [sys.argv[1].upper()]
    else:
        portlar = com_portlarini_listele()
        if not portlar:
            print("HİÇ COM PORTU BULUNAMADI.")
            print("USB kablosunun takılı olduğundan ve kartın LED'lerinin yandığından emin ol.")
            sys.exit(1)
        print("Bulunan COM portları:", ", ".join(portlar))

    print()
    bulunan = [p for p in portlar if portu_dene(p)]
    print()
    if bulunan:
        print("SONUÇ: FPGA bu portta ->", bulunan[0])
    else:
        print("SONUÇ: FPGA hiçbir portta cevap vermedi.")


if __name__ == "__main__":
    main()