@echo off
setlocal
cd /d "%~dp0"
if /i "%~1"=="--no-pause" set "GEOAIR_NO_PAUSE=1"

if not exist ".venv\Scripts\python.exe" (
    echo GeoAir Studio kurulumu ^(.venv^) bulunamadi. Once setup.bat dosyasini calistir.
    if not defined GEOAIR_NO_PAUSE pause
    exit /b 1
)

set "PYTHONPATH=%CD%\src"
".venv\Scripts\python.exe" -m geoair.main
set "EXIT_CODE=%errorlevel%"
if not "%EXIT_CODE%"=="0" (
    echo.
    echo GeoAir Studio hata ile kapandi ^(kod: %EXIT_CODE%^).
    if not defined GEOAIR_NO_PAUSE pause
)
exit /b %EXIT_CODE%
