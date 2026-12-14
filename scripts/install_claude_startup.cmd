@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_claude_startup.ps1"
timeout /t 5
