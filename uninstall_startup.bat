@echo off
setlocal enableextensions

set "VBS_PATH=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\PhonePad-Autostart.vbs"
if exist "%VBS_PATH%" (
    del /f /q "%VBS_PATH%"
    echo [PhonePad] Auto-start removed: "%VBS_PATH%"
) else (
    echo [PhonePad] Auto-start was not enabled.
)

exit /b 0
