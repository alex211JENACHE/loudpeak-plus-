@echo off
cd /d "%~dp0"
if not exist .venv\.ready call START_install.bat quiet
if not exist .venv\.ready exit /b 1
.venv\Scripts\python.exe -m emmadeck ports

.venv\Scripts\python.exe -m emmadeck monitor
pause
