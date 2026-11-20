@echo off
cd /d "%~dp0"
if exist .venv\Scripts\python.exe goto deps
echo [1/2] Creez mediul Python...
where py >nul 2>nul
if %errorlevel%==0 (py -3 -m venv .venv) else (python -m venv .venv)
if exist .venv\Scripts\python.exe goto deps
echo.
echo NU gasesc Python. Instaleaza Python 3.12 de pe python.org
echo si bifeaza "Add python.exe to PATH", apoi ruleaza din nou.
pause
exit /b 1
:deps
echo [2/2] Instalez bibliotecile...
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Instalarea a esuat. Fa poza la mesajul de mai sus si trimite-mi-o.
  pause
  exit /b 1
)
echo.
echo ok> .venv\.ready
echo Instalare reusita.
if /i not "%1"=="quiet" pause
