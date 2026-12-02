@echo off
setlocal enableextensions enabledelayedexpansion
pushd "%~dp0"

set "REINSTALL=0"
set "FORCE_XBOX=0"
set "FOREGROUND=0"
set "RESTART=0"
set "NO_PAUSE=0"
set "PASSTHROUGH="

:parse_args
if "%~1"=="" goto :args_done
if /i "%~1"=="--reinstall" (
    set "REINSTALL=1"
    shift
    goto :parse_args
)
if /i "%~1"=="--with-xbox" (
    set "FORCE_XBOX=1"
    shift
    goto :parse_args
)
if /i "%~1"=="--fg" (
    set "FOREGROUND=1"
    shift
    goto :parse_args
)
if /i "%~1"=="--foreground" (
    set "FOREGROUND=1"
    shift
    goto :parse_args
)
if /i "%~1"=="--restart" (
    set "RESTART=1"
    shift
    goto :parse_args
)
if /i "%~1"=="--no-pause" (
    set "NO_PAUSE=1"
    shift
    goto :parse_args
)
if /i "%~1"=="--help" (
    set "FOREGROUND=1"
)
if /i "%~1"=="-h" (
    set "FOREGROUND=1"
)
set "PASSTHROUGH=!PASSTHROUGH! %1"
shift
goto :parse_args

:args_done

if not exist ".venv\Scripts\python.exe" (
    echo [PhonePad] Creating virtual environment in .venv ...
    where python >nul 2>&1
    if %errorlevel%==0 (
        python -m venv .venv
    ) else (
        py -3 -m venv .venv
    )
    if errorlevel 1 (
        echo [PhonePad] ERROR: Could not create Python virtual environment.
        echo Please install Python 3.10+ from https://www.python.org/downloads/
        pause
        popd
        exit /b 1
    )
)

call ".venv\Scripts\activate.bat"

if "%REINSTALL%"=="0" (
    python -c "import aiohttp, cryptography, qrcode" >nul 2>&1
    if %errorlevel%==0 goto :check_xbox
)

echo [PhonePad] Installing core dependencies...
python -m pip install --upgrade pip >nul 2>&1
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo [PhonePad] ERROR: Failed to install core dependencies.
    pause
    popd
    exit /b 1
)

:check_xbox
python -c "import vgamepad" >nul 2>&1
if %errorlevel%==0 goto :launch_mode

if exist "%SystemRoot%\System32\drivers\ViGEmBus.sys" goto :install_vgamepad
if "%FORCE_XBOX%"=="1" goto :install_vgamepad

echo [PhonePad] ViGEmBus driver not detected - skipping vgamepad install (KB+M mode works out of the box).
goto :launch_mode

:install_vgamepad
echo [PhonePad] Installing optional Xbox 360 backend (vgamepad)...
python -m pip install -r requirements-xbox.txt
if errorlevel 1 (
    echo.
    echo [PhonePad] Notice: vgamepad could not be installed. KB+M mode still works out of the box!
    echo.
)

:launch_mode
if "%FOREGROUND%"=="1" (
    python server.py %PASSTHROUGH%
    set "EXIT_CODE=%errorlevel%"
    if not "%EXIT_CODE%"=="0" pause
    popd
    exit /b %EXIT_CODE%
)

if "%RESTART%"=="1" (
    call "%~dp0stop.bat" --quiet
)

powershell -NoProfile -Command "try { $null = Invoke-RestMethod -Uri 'http://127.0.0.1:8765/api/status' -TimeoutSec 1; exit 0 } catch { exit 1 }" >nul 2>&1
if %errorlevel%==0 (
    echo [PhonePad] Already running in the background!
    python server.py --banner-only %PASSTHROUGH%
    goto :bg_footer
)

echo [PhonePad] Starting background server...
powershell -NoProfile -Command "Start-Process -FilePath '.venv\Scripts\pythonw.exe' -ArgumentList 'server.py --log-file phonepad.log %PASSTHROUGH%' -WorkingDirectory '%CD%' -WindowStyle Hidden"
powershell -NoProfile -Command "for ($i=0; $i -lt 30; $i++) { try { $null = Invoke-RestMethod -Uri 'http://127.0.0.1:8765/api/status' -TimeoutSec 1; exit 0 } catch { Start-Sleep -Milliseconds 250 } }; exit 1" >nul 2>&1
if errorlevel 1 (
    echo [PhonePad] ERROR: Background server did not respond in time. Check phonepad.log:
    if exist "phonepad.log" type "phonepad.log"
    pause
    popd
    exit /b 1
)

python server.py --banner-only %PASSTHROUGH%

:bg_footer
echo   PhonePad is running in the background!
echo   You can safely close this terminal window - PhonePad stays active.
echo   To exit PhonePad: open Settings on your phone -^> "Exit PhonePad Server",
echo   or run stop.bat on your PC.
echo.
if "%NO_PAUSE%"=="0" (
    echo   Press any key to close this window...
    pause >nul
)

popd
exit /b 0
