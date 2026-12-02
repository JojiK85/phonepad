@echo off
setlocal enableextensions
pushd "%~dp0"

set "STARTUP_DIR=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "VBS_PATH=%STARTUP_DIR%\PhonePad-Autostart.vbs"
set "PYW_EXE=%CD%\.venv\Scripts\pythonw.exe"
set "SERVER_PY=%CD%\server.py"
set "LOG_FILE=%CD%\phonepad.log"

if not exist "%PYW_EXE%" (
    echo [PhonePad] .venv not found yet - running initial setup first...
    call "%~dp0start.bat" --no-pause
)

> "%VBS_PATH%" (
    echo Set fso = CreateObject^("Scripting.FileSystemObject"^)
    echo Set shell = CreateObject^("WScript.Shell"^)
    echo shell.CurrentDirectory = "%CD%"
    echo shell.Run """%PYW_EXE%"" ""%SERVER_PY%"" --log-file ""%LOG_FILE%""", 0, False
)

if exist "%VBS_PATH%" (
    echo [PhonePad] Auto-start enabled!
    echo Startup launcher created: "%VBS_PATH%"
    echo PhonePad will now start silently every time Windows logs in.
) else (
    echo [PhonePad] ERROR: Could not write to "%VBS_PATH%".
    popd
    exit /b 1
)

popd
exit /b 0
