@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

echo ========================================================
echo   GeoAir Studio - Tek Dosya (.exe) Derleyici
echo ========================================================
echo.

if not exist ".venv\Scripts\python.exe" goto :no_venv
set "PYTHON_EXE=.venv\Scripts\python.exe"

if not exist "assets\models\hand_landmarker.task" goto :no_model

echo [1/3] PyInstaller kontrol ediliyor...
"%PYTHON_EXE%" -c "import PyInstaller" >nul 2>&1
if errorlevel 1 goto :install_pyinstaller
goto :build_exe

:install_pyinstaller
echo PyInstaller kurulu degil, otomatik kuruluyor...
"%PYTHON_EXE%" -m pip install --upgrade "pyinstaller>=6.10.0"
if errorlevel 1 goto :pip_failed

:build_exe
echo.
echo [2/3] GeoAirStudio.exe tek dosya olarak derleniyor...
echo (Bu islem bilgisayar hizina gore 1-3 dakika surebilir.)
echo.
set "PYTHONPATH=%CD%\src"
"%PYTHON_EXE%" -m PyInstaller --clean --noconfirm geoair.spec
if errorlevel 1 goto :build_failed

echo.
echo [3/3] Tamamlandi!
if not exist "dist\GeoAirStudio.exe" goto :missing_exe

echo.
echo Tek dosya uygulamaniz hazir:
echo   dist\GeoAirStudio.exe
echo.
echo Bu .exe dosyasini Python kurulu olmayan baska bir Windows
echo bilgisayara kopyalayip cift tiklayarak dogrudan calistirabilirsiniz.
echo Ayarlar (geoair_settings.json) .exe'nin bulundugu klasore kaydedilir.
echo.
explorer "dist"
pause
exit /b 0

:no_venv
echo [HATA] .venv sanal ortami bulunamadi.
echo Once setup.bat dosyasini calistirip kurulumu tamamlayin.
echo.
pause
exit /b 1

:no_model
echo [HATA] assets\models\hand_landmarker.task dosyasi eksik.
echo Once setup.bat dosyasini calistirin.
echo.
pause
exit /b 1

:pip_failed
echo [HATA] PyInstaller kurulamadi. Internet baglantinizi kontrol edin.
echo.
pause
exit /b 1

:build_failed
echo.
echo [HATA] Derleme sirasinda bir sorun olustu. Yukaridaki hata mesajini inceleyin.
echo.
pause
exit /b 1

:missing_exe
echo [UYARI] dist\GeoAirStudio.exe olusturulamadi.
pause
exit /b 1
