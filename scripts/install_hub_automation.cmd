@echo off
chcp 65001 >nul
echo AutoReport work hub installer
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_hub_automation.ps1"
echo.
echo Finished. You can close this window.
pause
