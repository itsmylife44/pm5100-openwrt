@echo off
setlocal
cd /d "%~dp0"
if not exist "install_openwrt.py" goto zip
set "PY="
py -3 -c "import sys; sys.exit(sys.version_info[1] not in range(8, 99))" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(sys.version_info[0] != 3 or sys.version_info[1] not in range(8, 99))" >nul 2>nul && set "PY=python"
if not defined PY goto nopy
%PY% install_openwrt.py check
if errorlevel 10 exit /b 0
goto end
:zip
echo Some files are missing. If you opened the ZIP without extracting it: close this,
echo right-click the ZIP, choose "Extract all" and try again from the new folder.
echo If you downloaded the source code, get the ZIP from the Releases page instead.
goto end
:nopy
echo Python is not installed, or it is too old.
echo Download it from https://www.python.org/downloads/ and install it,
echo then double-click this file again.
:end
echo.
pause
