@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PY=C:\Users\Lenovo\AppData\Local\Programs\Python\Python314\python.exe

:MENU
cls
echo ==================================================================
echo   TERS KARE YASASI (E = I / d^2) ISIK TESTI - ESKI(v5.1) vs YENI(v6.1)
echo ==================================================================
echo   [1] Kademe KAYDET  (50 / 71 / 100 / 141 / 200 cm  +  0 / +45 / -45)
echo   [2] Kayitlari KOR ETIKETLE (model gizli, hilesiz)
echo   [3] ESKI vs YENI KIYASLA (fiziksel Tang Nano 9K FPGA ile!)
echo   [4] ESKI vs YENI KIYASLA (hizli bit-birebir simulasyon)
echo   [Q] Cikis
echo ==================================================================
set /p sec="Secimin (1/2/3/4/Q): "

if /i "%sec%"=="1" goto SEC_MESAFE
if /i "%sec%"=="2" goto ETIKET
if /i "%sec%"=="3" goto OLC_FPGA
if /i "%sec%"=="4" goto OLC_SIM
if /i "%sec%"=="Q" goto BITIR
goto MENU

:SEC_MESAFE
set cm=
set pct=
set aci=
echo.
echo   Mesafe sec (Ters Kare Yasasi: E = I / d^2):
echo     [1]  50 cm  =  %%100   (referans E0)
echo     [2]  71 cm  =  %%50    (E0 / 2)
echo     [3] 100 cm  =  %%25    (E0 / 4)
echo     [4] 141 cm  =  %%12.5  (E0 / 8)
echo     [5] 200 cm  =  %%6.25  (E0 / 16)
echo     [6] Isiksiz =  %%0     (ampul kapali)
set /p msec="Mesafe (1/2/3/4/5/6): "
if "%msec%"=="1" (set cm=50cm&  set pct=yuzde100)
if "%msec%"=="2" (set cm=71cm&  set pct=yuzde50)
if "%msec%"=="3" (set cm=100cm& set pct=yuzde25)
if "%msec%"=="4" (set cm=141cm& set pct=yuzde12)
if "%msec%"=="5" (set cm=200cm& set pct=yuzde6)
if "%msec%"=="6" goto ISIKSIZ
if "%cm%"=="" (
    echo Gecersiz secim!
    pause
    goto MENU
)

echo.
echo   Isik acisi sec:
echo     [1] Orta (0 deg  - tam duz on)
echo     [2] Sag  (+45 deg)
echo     [3] Sol  (-45 deg)
set /p asec="Aci (1/2/3): "
if "%asec%"=="1" set aci=orta0
if "%asec%"=="2" set aci=sag45
if "%asec%"=="3" set aci=sol45
if "%aci%"=="" (
    echo Gecersiz secim!
    pause
    goto MENU
)

set kad=%cm%_%pct%_%aci%
echo.
echo   Secilen kademe: %kad% - 10 sn - once HAZIR MISIN penceresi acilacak
%PY% tools\isik_testi.py kaydet %kad% 10
pause
goto MENU

:ISIKSIZ
echo.
echo   Secilen kademe: isiksiz_yuzde0 - 10 sn - once HAZIR MISIN penceresi acilacak
%PY% tools\isik_testi.py kaydet isiksiz_yuzde0 10
pause
goto MENU

:ETIKET
%PY% tools\isik_testi.py etiketle
pause
goto MENU

:OLC_FPGA
%PY% tools\isik_testi.py olc --fpga
pause
goto MENU

:OLC_SIM
%PY% tools\isik_testi.py olc
pause
goto MENU

:BITIR
