@echo off
rem Put the ntfy topic into the phone portal Worker as a secret (used by the PC heartbeat alert).
rem Values come from .env (NTFY_TOPIC, NTFY_SERVER). Log: reports\schedule\portal_deploy.log
set LOG=%~dp0..\reports\schedule\portal_secret.log
set NTFY_TOPIC=
set NTFY_SERVER=
set OWNTRACKS_USER=
set OWNTRACKS_PASS=
set KAKAO_REST_KEY=
for /f "usebackq eol=# tokens=1,* delims==" %%a in ("%~dp0..\.env") do (
  if "%%a"=="NTFY_TOPIC" set "NTFY_TOPIC=%%b"
  if "%%a"=="NTFY_SERVER" set "NTFY_SERVER=%%b"
  if "%%a"=="OWNTRACKS_USER" set "OWNTRACKS_USER=%%b"
  if "%%a"=="OWNTRACKS_PASS" set "OWNTRACKS_PASS=%%b"
  if "%%a"=="KAKAO_REST_KEY" set "KAKAO_REST_KEY=%%b"
)
if "%NTFY_TOPIC%"=="" (
  echo [%date% %time%] NTFY_TOPIC missing in .env >> "%LOG%"
  echo NTFY_TOPIC missing in .env
  timeout /t 6
  exit /b 1
)
cd /d "%~dp0..\cloudflare\portal"
echo [%date% %time%] secret NTFY_TOPIC start >> "%LOG%"
echo %NTFY_TOPIC%| call npx wrangler secret put NTFY_TOPIC >> "%LOG%" 2>&1
if not "%NTFY_SERVER%"=="" echo %NTFY_SERVER%| call npx wrangler secret put NTFY_SERVER >> "%LOG%" 2>&1
if not "%OWNTRACKS_USER%"=="" echo %OWNTRACKS_USER%| call npx wrangler secret put OWNTRACKS_USER >> "%LOG%" 2>&1
if not "%OWNTRACKS_PASS%"=="" echo %OWNTRACKS_PASS%| call npx wrangler secret put OWNTRACKS_PASS >> "%LOG%" 2>&1
if not "%KAKAO_REST_KEY%"=="" echo %KAKAO_REST_KEY%| call npx wrangler secret put KAKAO_REST_KEY >> "%LOG%" 2>&1
echo [%date% %time%] secret exit %errorlevel% >> "%LOG%"
timeout /t 4
