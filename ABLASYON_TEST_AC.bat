@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PY=C:\Users\Lenovo\AppData\Local\Programs\Python\Python314\python.exe

:ANA_MENU
cls
echo ==================================================================
echo   ABLASYON DENEY MENUSU  (Tang Nano 9K Gercek FPGA Canli Test)
echo ==================================================================
echo   [0] Test / Ayar (Referans - mevcut tam sistem, duz test)
echo   [1] Deney 1 - Modul Ablasyonu       (M0 / M1 / M2 / M3)
echo   [2] Deney 2 - Bit Genisligi         (16-bit / 12-bit / 8-bit)
echo   [3] Deney 3 - Arama Sekli           (Dikdortgen / Kare / Baklava / Yuvarlak)
echo   [4] Deney 4 - Parametre Optimizasy. (Bagil Koyuluk X / Kose Kafesi W)
echo   [Q] Cikis
echo ==================================================================
set /p ana="Secimin (0/1/2/3/4/Q): "

if "%ana%"=="0" goto TEST_0
if "%ana%"=="1" goto DENEY_1
if "%ana%"=="2" goto DENEY_2
if "%ana%"=="3" goto DENEY_3
if "%ana%"=="4" goto DENEY_4
if /i "%ana%"=="Q" goto BITIR
goto ANA_MENU

:TEST_0
%PY% tools\ablasyon_test.py 0_test 10
pause
goto ANA_MENU

:DENEY_1
cls
echo ============================================================
echo   DENEY 1 - MODUL ABLASYONU
echo ============================================================
echo   [1] M0 : Temel Ag (ek filtresiz)
echo   [2] M1 : + Simetri Korumasi
echo   [3] M2 : + Bagil Koyuluk (X=8)
echo   [4] M3 : + Kose Kafesi (Tam Sistem)
echo   [0] Geri
echo ============================================================
set /p s1="Secim (1/2/3/4/0): "
if "%s1%"=="0" goto ANA_MENU
if "%s1%"=="1" %PY% tools\ablasyon_test.py d1_m0_temel 10
if "%s1%"=="2" %PY% tools\ablasyon_test.py d1_m1_simetri 10
if "%s1%"=="3" %PY% tools\ablasyon_test.py d1_m2_koyuluk 10
if "%s1%"=="4" %PY% tools\ablasyon_test.py d1_m3_tam 10
pause
goto DENEY_1

:DENEY_2
cls
echo ============================================================
echo   DENEY 2 - BIT GENISLIGI (KUANTIZASYON) ABLASYONU
echo ============================================================
echo   [1] 16-bit (Mevcut)
echo   [2] 12-bit
echo   [3]  8-bit
echo   [0] Geri
echo ============================================================
set /p s2="Secim (1/2/3/0): "
if "%s2%"=="0" goto ANA_MENU
if "%s2%"=="1" %PY% tools\ablasyon_test.py d2_b16 10
if "%s2%"=="2" %PY% tools\ablasyon_test.py d2_b12 10
if "%s2%"=="3" %PY% tools\ablasyon_test.py d2_b8 10
pause
goto DENEY_2

:DENEY_3
cls
echo ============================================================
echo   DENEY 3 - ARAMA BOLGESI (ROI) SEKLI ABLASYONU
echo ============================================================
echo   [1] Dikdortgen (140x80 - Mevcut)
echo   [2] Kare       (100x100)
echo   [3] Baklava    (140x80 Elmas)
echo   [4] Daire      (Cap 104 Yuvarlak)
echo   [0] Geri
echo ============================================================
set /p s3="Secim (1/2/3/4/0): "
if "%s3%"=="0" goto ANA_MENU
if "%s3%"=="1" %PY% tools\ablasyon_test.py d3_dikdortgen 10
if "%s3%"=="2" %PY% tools\ablasyon_test.py d3_kare 10
if "%s3%"=="3" %PY% tools\ablasyon_test.py d3_baklava 10
if "%s3%"=="4" %PY% tools\ablasyon_test.py d3_yuvarlak 10
pause
goto DENEY_3

:DENEY_4
cls
echo ============================================================
echo   DENEY 4 - PARAMETRE OPTIMIZASYONU
echo ============================================================
echo   --- Bagil Koyuluk Araligi (min_c + X, W=44 sabit) ---
echo   [1] X = 4
echo   [2] X = 6
echo   [3] X = 8  (Mevcut)
echo   [4] X = 12
echo   [5] X = 16
echo   --- Kose Kafesi Genisligi (W px, X=8 sabit) ---
echo   [6]  W = 32 px
echo   [7]  W = 40 px
echo   [8]  W = 44 px (Mevcut)
echo   [9]  W = 52 px
echo   [10] W = 60 px
echo   [0]  Geri
echo ============================================================
set /p s4="Secim (1-10 / 0): "
if "%s4%"=="0" goto ANA_MENU
if "%s4%"=="1"  %PY% tools\ablasyon_test.py d4_x4 10
if "%s4%"=="2"  %PY% tools\ablasyon_test.py d4_x6 10
if "%s4%"=="3"  %PY% tools\ablasyon_test.py d4_x8 10
if "%s4%"=="4"  %PY% tools\ablasyon_test.py d4_x12 10
if "%s4%"=="5"  %PY% tools\ablasyon_test.py d4_x16 10
if "%s4%"=="6"  %PY% tools\ablasyon_test.py d4_w32 10
if "%s4%"=="7"  %PY% tools\ablasyon_test.py d4_w40 10
if "%s4%"=="8"  %PY% tools\ablasyon_test.py d4_w44 10
if "%s4%"=="9"  %PY% tools\ablasyon_test.py d4_w52 10
if "%s4%"=="10" %PY% tools\ablasyon_test.py d4_w60 10
pause
goto DENEY_4

:BITIR
