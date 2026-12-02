@echo off
setlocal enableextensions
pushd "%~dp0"

set "STARTUP_DIR=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup"
set "VBS_PATH=%STARTUP_DIR%\PhonePad-Autostart.vbs"
set "PYW_EXE=%CD%\.venv\Scripts\pythonw.exe"
set "SERVER_PY=%CD%\server.py"
set "LOG_FILE=%CD%\phonepad.log"
set "RUN_REG=HKCU\Software\Microsoft\Windows\CurrentVersion\Run"

if not exist "%PYW_EXE%" (
    echo [PhonePad] .venv not found yet - running initial setup first...
    call "%~dp0start.bat" --no-pause
)

reg add "%RUN_REG%" /v "PhonePad" /t REG_SZ /d "\"%PYW_EXE%\" \"%SERVER_PY%\" --log-file \"%LOG_FILE%\"" /f >nul
if %errorlevel%==0 (
    echo [PhonePad] Auto-start registered in HKCU Run: "PhonePad"
)

if exist "%VBS_PATH%" (
    del /f /q "%VBS_PATH%" >nul 2>&1
)

> "%VBS_PATH%" (
    echo Set fso = CreateObject^("Scripting.FileSystemObject"^)
    echo Set shell = CreateObject^("WScript.Shell"^)
    echo shell.CurrentDirectory = "%CD%"
    echo shell.Run """%PYW_EXE%"" ""%SERVER_PY%"" --log-file ""%LOG_FILE%""", 0, False
)

if exist "%VBS_PATH%" (
    echo [PhonePad] Auto-start enabled!
    echo Registry Run + Startup launcher configured.
    echo PhonePad will now start silently every time Windows logs in.
) else (
    echo [PhonePad] WARNING: Could not write to "%VBS_PATH%" - HKCU Run is still active.
)

popd
exit /b 0
