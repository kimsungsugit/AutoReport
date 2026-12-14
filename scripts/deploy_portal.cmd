@echo off
chcp 65001 >nul
set LOG=%~dp0..\reports\schedule\portal_deploy.log
echo [%date% %time%] deploy start > "%LOG%"
cd /d "%~dp0..\cloudflare\portal"
call npx wrangler deploy >> "%LOG%" 2>&1
echo [%date% %time%] deploy exit %errorlevel% >> "%LOG%"
timeout /t 4
