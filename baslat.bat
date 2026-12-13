@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo.
    echo   Ilk kurulum yapiliyor, birkac dakika surebilir...
    echo.
    python -m venv .venv
    if errorlevel 1 goto :error
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto :error
    echo.
    echo   Kurulum tamamlandi.
    echo.
)

rem Yeni eklenen paketler varsa kur (hepsi kuruluysa internet gerekmez).
".venv\Scripts\python.exe" -m pip install -q --disable-pip-version-check -r requirements.txt

".venv\Scripts\python.exe" app.py
if errorlevel 1 goto :error
goto :eof

:error
echo.
echo   Bir sorun olustu. Python 3.10+ kurulu mu? Ayrintilar icin README.md.
pause
