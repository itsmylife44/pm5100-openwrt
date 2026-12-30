@echo off
setlocal
cd /d "%~dp0"
if not exist "installa_openwrt.py" goto zip
set "PY="
py -3 -c "import sys; sys.exit(sys.version_info[1] not in range(8, 99))" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(sys.version_info[0] != 3 or sys.version_info[1] not in range(8, 99))" >nul 2>nul && set "PY=python"
if not defined PY goto nopy
%PY% installa_openwrt.py controlla
if errorlevel 10 exit /b 0
goto fine
:zip
echo Mancano dei file. Se hai aperto lo ZIP senza estrarlo: chiudi, fai clic destro
echo sullo ZIP, scegli "Estrai tutto" e riprova dalla cartella estratta.
goto fine
:nopy
echo Python non e' installato, oppure e' troppo vecchio.
echo Scaricalo da https://www.python.org/downloads/ e installalo,
echo poi fai di nuovo doppio clic su questo file.
:fine
echo.
pause
