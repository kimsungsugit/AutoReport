@echo off
rem Start the work hub proxy if needed, refresh the schedule, and open the hub.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_schedule_refresh.ps1"
start "" http://localhost:18923/hub
