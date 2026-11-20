@echo off
cd /d "%~dp0"
echo === EMMA Deck 1.2 - instalare ===
echo.
call START_install.bat quiet
if errorlevel 1 exit /b 1
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\EMMA Deck.lnk'); $s.TargetPath='%~dp0START_EMMA_Deck.bat'; $s.WorkingDirectory='%~dp0'; $s.IconLocation='%~dp0emma_deck.ico'; $s.WindowStyle=7; $s.Description='EMMA Deck - Loupedeck+'; $s.Save()"
echo.
echo Iconita "EMMA Deck" a fost pusa pe Desktop.
echo.
choice /c DN /n /m "Instalez si pluginul in Lightroom Classic? (D = da, N = nu, il ai deja) "
if errorlevel 2 goto gata
set "DEST=%APPDATA%\Adobe\Lightroom\Modules"
if not exist "%DEST%" mkdir "%DEST%"
xcopy /e /i /y "%~dp0lightroom\EMMADeck.lrdevplugin" "%DEST%\EMMADeck.lrdevplugin" >nul
echo Plugin copiat in: %DEST%
echo Inchide si deschide Lightroom, apoi: File - Plug-in Extras - "EMMA Deck - porneste conexiunea".
:gata
echo.
echo GATA. Pornesti de pe iconita "EMMA Deck" de pe Desktop (inchide mai intai programul Loupedeck).
pause
