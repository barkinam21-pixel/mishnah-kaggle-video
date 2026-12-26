@echo off
setlocal
cd /d "%~dp0"
if exist "%~dp0runtime\pythonw.exe" (
    set "RPG=%~dp0runtime"
    goto launch
)
set "RPG=%LOCALAPPDATA%\HermesRPG\venv\Scripts"
if not exist "%RPG%\python.exe" (
    py -3.11 -I -m venv "%LOCALAPPDATA%\HermesRPG\venv" || goto error
)
"%RPG%\python.exe" -I -c "from playwright.sync_api import sync_playwright" 2>nul || (
    "%RPG%\python.exe" -I -m pip install --only-binary=:all: --disable-pip-version-check playwright==1.55.0 || goto error
)
:launch
if /i "%~1"=="choose" (
    start "" "%RPG%\pythonw.exe" -I -B -X utf8 "%~dp0player.py"
) else (
    start "" "%RPG%\pythonw.exe" -I -B -X utf8 "%~dp0player.py" --resume
)
exit /b
:error
echo Hermes RPG needs Python 3.11, Chrome and Playwright.
pause
exit /b 1
