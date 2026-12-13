@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv || python -m venv .venv
)
".venv\Scripts\python.exe" -m pip install -q -r requirements-desktop.txt || goto :hata
".venv\Scripts\python.exe" build_exe.py %* || goto :hata
echo.
echo Former.exe hazir: dist\Former.exe
pause
exit /b 0
:hata
echo.
echo Derleme basarisiz oldu.
pause
exit /b 1
