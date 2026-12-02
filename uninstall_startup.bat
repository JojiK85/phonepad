@echo off
setlocal enableextensions

set "VBS_PATH=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\PhonePad-Autostart.vbs"
reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "PhonePad" /f >nul 2>&1
if exist "%VBS_PATH%" (
    del /f /q "%VBS_PATH%"
    echo [PhonePad] Auto-start removed: "%VBS_PATH%" and HKCU Run
) else (
    echo [PhonePad] Auto-start registry entry removed.
)

exit /b 0
