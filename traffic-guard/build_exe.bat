@echo off
cd /d "%~dp0"
python -m pip install pyinstaller || goto fail
python -m PyInstaller --noconfirm --onefile --windowed --uac-admin --name TrafficGuard main.py || goto fail
echo Done: dist\TrafficGuard.exe
pause
exit /b 0
:fail
echo Build failed.
pause
exit /b 1
