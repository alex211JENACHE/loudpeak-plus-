@echo off
cd /d "%~dp0"
if not exist ".venv\.ready" call START_install.bat quiet
".venv\Scripts\python.exe" -m emmadeck ui
pause
