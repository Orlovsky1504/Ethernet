@echo off
cd /d "%~dp0"
where pythonw >nul 2>nul || (echo Install Python 3 from python.org and enable "Add to PATH". & pause & exit /b 1)
start "" pythonw main.py
