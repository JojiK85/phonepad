@echo off
setlocal enableextensions
pushd "%~dp0"

set "QUIET=0"
if /i "%~1"=="--quiet" set "QUIET=1"

powershell -NoProfile -Command "try { $null = Invoke-RestMethod -Method Post -Uri 'http://127.0.0.1:8765/api/shutdown' -TimeoutSec 2; exit 0 } catch { exit 1 }" >nul 2>&1
if %errorlevel%==0 (
    if "%QUIET%"=="0" echo [PhonePad] Server stopped cleanly.
    popd
    exit /b 0
)

if exist "phonepad.pid" (
    set /p PAD_PID=<"phonepad.pid"
    if not "!PAD_PID!"=="" (
        taskkill /PID %PAD_PID% /F >nul 2>&1
    )
    del /f /q "phonepad.pid" >nul 2>&1
    if "%QUIET%"=="0" echo [PhonePad] Stopped background process.
) else (
    if "%QUIET%"=="0" echo [PhonePad] No running PhonePad server found.
)

popd
exit /b 0
