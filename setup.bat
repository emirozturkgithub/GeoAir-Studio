@echo off
setlocal
cd /d "%~dp0"
set "WITH_OCR="
:parse_args
if "%~1"=="" goto args_done
if /i "%~1"=="--no-pause" set "GEOAIR_NO_PAUSE=1"
if /i "%~1"=="--with-ocr" set "WITH_OCR=1"
shift
goto parse_args
:args_done
set "VENV_PY=.venv\Scripts\python.exe"

echo GeoAir Studio v0.4.1 kurulumu baslatiliyor...
echo.

if exist "%VENV_PY%" goto install
if defined GEOAIR_PYTHON goto chosen_python

call :detect_python312
if defined GEOAIR_PYTHON goto chosen_python

echo Sistemde Python 3.12 x64 bulunamadi.
python --version 2>nul
echo MediaPipe ve PySide6 6.8.3 paketleri icin Python 3.12 x64 gereklidir.
echo.

where winget >nul 2>&1
if errorlevel 1 goto need_python
if defined GEOAIR_NO_PAUSE goto need_python

choice /c EH /n /m "Python 3.12 x64 simdi winget ile otomatik kurulsun mu? [E=Evet / H=Hayir]: "
if errorlevel 2 goto need_python

echo.
echo Python 3.12 x64 indiriliyor ve kuruluyor...
winget install -e --id Python.Python.3.12 --architecture x64 --accept-package-agreements --accept-source-agreements
if errorlevel 1 (
    echo winget ile Python 3.12 kurulumu basarisiz oldu.
    goto need_python
)

call :detect_python312
if defined GEOAIR_PYTHON goto chosen_python
echo Python 3.12 kuruldu ancak bu pencerede gorunmedi. Pencereyi kapatip setup.bat dosyasini yeniden ac.
goto failed

:need_python
echo Python 3.12 x64 gerekli: https://www.python.org/downloads/release/python-31210/
echo Alternatif olarak GEOAIR_PYTHON degiskenine Python 3.12 python.exe yolunu ver.
goto failed

:chosen_python
"%GEOAIR_PYTHON%" -c "import platform,struct,sys; sys.exit(sys.version_info[:2] != (3, 12) or struct.calcsize('P') != 8 or platform.machine().lower() not in ('amd64', 'x86_64'))" >nul 2>&1
if errorlevel 1 goto need_python
echo Secilen Python: "%GEOAIR_PYTHON%"
"%GEOAIR_PYTHON%" -m venv .venv
if errorlevel 1 goto failed

:install
"%VENV_PY%" -c "import platform,struct,sys; sys.exit(sys.version_info[:2] != (3, 12) or struct.calcsize('P') != 8 or platform.machine().lower() not in ('amd64', 'x86_64'))"
if errorlevel 1 (
    echo Bu .venv Python 3.12 x64 kullanmiyor. .venv klasorunu silip tekrar calistir.
    goto failed
)
echo Paketler kuruluyor...
"%VENV_PY%" -m pip install --disable-pip-version-check --only-binary=:all: -r requirements.txt
if errorlevel 1 goto failed
call :check_env
if errorlevel 1 goto failed
echo El takip modeli indiriliyor ve dogrulaniyor...
setlocal
set "PYTHONIOENCODING=utf-8"
"%VENV_PY%" tools\install_model.py
if errorlevel 1 (
    endlocal
    goto failed
)
endlocal

if defined WITH_OCR (
    echo Opsiyonel yerel OCR paketleri kuruluyor...
    "%VENV_PY%" -m pip install --disable-pip-version-check --only-binary=:all: -r requirements-ocr.txt
    if errorlevel 1 goto failed
    "%VENV_PY%" -m pip install --disable-pip-version-check --no-deps --only-binary=:all: rapid-latex-ocr==0.0.9
    if errorlevel 1 goto failed
    call :check_env
    if errorlevel 1 goto failed
    "%VENV_PY%" -c "import cv2, onnxruntime, rapid_latex_ocr"
    if errorlevel 1 goto failed
    echo Yerel LaTeX OCR agirliklari indiriliyor...
    "%VENV_PY%" tools\install_ocr_model.py
    if errorlevel 1 goto failed
)

echo.
echo Kurulum bitti. GeoAir Studio icin run.bat dosyasini ac.
if not defined GEOAIR_NO_PAUSE pause
exit /b 0

:failed
echo.
echo Kurulum tamamlanamadi. Yukaridaki hata ayrintilarini kontrol et.
if not defined GEOAIR_NO_PAUSE pause
exit /b 1

:check_env
rem opencv-contrib-python provides cv2 for the pinned OCR package.
"%VENV_PY%" -c "import cv2, subprocess, sys; p = subprocess.run([sys.executable, '-m', 'pip', 'check'], capture_output=True, text=True); lines = [line.strip() for stream in (p.stdout, p.stderr) for line in stream.splitlines() if line.strip()]; known_ocr_error = 'rapid-latex-ocr 0.0.9 requires opencv-python, which is not installed.'; sys.exit(0) if p.returncode == 0 or (p.returncode == 1 and lines == [known_ocr_error]) else None; print('\n'.join(lines) or f'pip check failed (exit code {p.returncode}).', file=sys.stderr); sys.exit(1)"
exit /b %errorlevel%

:detect_python312
set "GEOAIR_PYTHON="
py -3.12-64 -c "import platform,struct,sys; sys.exit(sys.version_info[:2] != (3, 12) or struct.calcsize('P') != 8 or platform.machine().lower() not in ('amd64', 'x86_64'))" >nul 2>&1
if not errorlevel 1 (
    for /f "delims=" %%I in ('py -3.12-64 -c "import sys; print(sys.executable)" 2^>nul') do set "GEOAIR_PYTHON=%%I"
    if defined GEOAIR_PYTHON exit /b 0
)
py -3.12 -c "import platform,struct,sys; sys.exit(sys.version_info[:2] != (3, 12) or struct.calcsize('P') != 8 or platform.machine().lower() not in ('amd64', 'x86_64'))" >nul 2>&1
if not errorlevel 1 (
    for /f "delims=" %%I in ('py -3.12 -c "import sys; print(sys.executable)" 2^>nul') do set "GEOAIR_PYTHON=%%I"
    if defined GEOAIR_PYTHON exit /b 0
)
for %%P in (
    "%LocalAppData%\Programs\Python\Python312\python.exe"
    "%ProgramFiles%\Python312\python.exe"
    "python3.12"
    "python"
) do (
    if not defined GEOAIR_PYTHON (
        %%P -c "import platform,struct,sys; sys.exit(sys.version_info[:2] != (3, 12) or struct.calcsize('P') != 8 or platform.machine().lower() not in ('amd64', 'x86_64'))" >nul 2>&1
        if not errorlevel 1 (
            for /f "delims=" %%I in ('%%P -c "import sys; print(sys.executable)" 2^>nul') do set "GEOAIR_PYTHON=%%I"
        )
    )
)
exit /b 0
