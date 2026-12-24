@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PY="C:\Users\Lenovo\AppData\Local\Programs\Python\Python314\python.exe"

:MENU
cls
echo ============================================================
echo   ABLASYON - TEK 20 SN KAYIT + 17 FIZIKSEL FPGA TESTI
echo ============================================================
echo   [1] 20 Saniyelik Tek Kayit Al (Canli Kamera + Tang Nano 9K)
echo   [2] 17 Fiziksel FPGA Tasarimini Bu Kayitta Otomatik Kostur
echo   [0] Cikis
echo ============================================================
set /p sec="Secim (1/2/0): "
if "%sec%"=="0" exit /b 0
if "%sec%"=="1" goto KAYDET
if "%sec%"=="2" goto KOSTUR
goto MENU

:KAYDET
%PY% tools\ablasyon_tek_kayit.py kaydet 20
pause
goto MENU

:KOSTUR
%PY% tools\ablasyon_tek_kayit.py kostur 40
pause
goto MENU
