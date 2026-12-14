@echo off
chcp 65001 >nul
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
cd /d "%~dp0.."
set PY=C:\msys64\mingw64\bin\python.exe
if not exist "%PY%" set PY=python
"%PY%" scripts\setup_portal.py
echo.
echo You can close this window.
pause
