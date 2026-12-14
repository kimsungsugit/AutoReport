# One-shot installer for the work hub automation (schedule refresh + proxy restart).
# Usage: powershell -ExecutionPolicy Bypass -File scripts\install_hub_automation.ps1
$ErrorActionPreference = "Stop"
$RepoRootForLog = Split-Path -Parent $PSScriptRoot
$InstallLogDir = Join-Path $RepoRootForLog "reports\schedule"
New-Item -ItemType Directory -Force -Path $InstallLogDir | Out-Null
Start-Transcript -Path (Join-Path $InstallLogDir "install_hub.log") -Force | Out-Null

$RepoRoot = Split-Path -Parent $PSScriptRoot
$PowerShellExe = Join-Path $env:WINDIR "System32\WindowsPowerShell\v1.0\powershell.exe"
$RefreshScript = Join-Path $RepoRoot "scripts\run_schedule_refresh.ps1"
$UserId = "$env:USERDOMAIN\$env:USERNAME"
$PythonExe = "C:\msys64\mingw64\bin\python.exe"
if (-not (Test-Path $PythonExe)) { $PythonExe = (Get-Command python).Source }

function Register-Task($Name, $Action, $Trigger, $Settings) {
    try {
        $principal = New-ScheduledTaskPrincipal -UserId $UserId -LogonType S4U -RunLevel Limited
        Register-ScheduledTask -TaskName $Name -Action $Action -Trigger $Trigger -Settings $Settings -Principal $principal -Force | Out-Null
        Write-Host "[ok] $Name (runs even when not logged in)"
    } catch {
        $principal = New-ScheduledTaskPrincipal -UserId $UserId -LogonType Interactive -RunLevel Limited
        Register-ScheduledTask -TaskName $Name -Action $Action -Trigger $Trigger -Settings $Settings -Principal $principal -Force | Out-Null
        Write-Host "[ok] $Name (runs while logged in)"
    }
}

$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
$refreshAction = New-ScheduledTaskAction -Execute $PowerShellExe -Argument "-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$RefreshScript`""

$weekday = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At 8:05AM
$repeat = New-ScheduledTaskTrigger -Once -At 8:05AM -RepetitionInterval (New-TimeSpan -Hours 1) -RepetitionDuration (New-TimeSpan -Hours 11)
$weekday.Repetition = $repeat.Repetition
Register-Task "AutoReport_ScheduleRefresh_Hourly" $refreshAction $weekday $settings

$logon = New-ScheduledTaskTrigger -AtLogOn -User $UserId
$logonPrincipal = New-ScheduledTaskPrincipal -UserId $UserId -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName "AutoReport_HubProxy_AtLogon" -Action $refreshAction -Trigger $logon -Settings $settings -Principal $logonPrincipal -Force | Out-Null
Write-Host "[ok] AutoReport_HubProxy_AtLogon (starts proxy + refresh at logon)"

function Test-HubRoute {
    try { (Invoke-WebRequest -UseBasicParsing -Uri "http://localhost:18923/api/hub" -TimeoutSec 5).StatusCode -eq 200 } catch { $false }
}
function Test-ProxyPort {
    $client = New-Object System.Net.Sockets.TcpClient
    try { $client.ConnectAsync("127.0.0.1", 18923).Wait(1500) } catch { $false } finally { $client.Close() }
}
function Start-Proxy {
    Start-Process -FilePath $PythonExe -ArgumentList "`"$(Join-Path $RepoRoot 'scripts\jira_proxy.py')`"" -WorkingDirectory $RepoRoot -WindowStyle Hidden
    Start-Sleep -Seconds 3
}

if (Test-HubRoute) {
    Write-Host "[ok] jira_proxy already serves the work hub"
} elseif (Test-ProxyPort) {
    Write-Host ""
    Write-Host "jira_proxy is running with the old code (no /hub route)."
    Write-Host "It has to restart once so the work hub can load."
    $answer = Read-Host "Restart the running jira_proxy now? (Y/N)"
    if ($answer -match '^[Yy]') {
        Get-CimInstance Win32_Process -Filter "Name LIKE 'python%'" |
            Where-Object { $_.CommandLine -like "*jira_proxy.py*" } |
            ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
        Start-Sleep -Seconds 1
        Start-Proxy
        Write-Host "[ok] jira_proxy restarted"
    } else {
        Write-Host "[skip] jira_proxy left running. Restart it later to open /hub."
    }
} else {
    Write-Host "Starting jira_proxy..."
    Start-Proxy
}

Write-Host "Running the first schedule refresh..."
& $PowerShellExe -NoProfile -ExecutionPolicy Bypass -File $RefreshScript
Get-Content (Join-Path $RepoRoot "reports\schedule\refresh.log") -Tail 3

Start-Process "http://localhost:18923/hub"
Write-Host "Done. Work hub: http://localhost:18923/hub"
Stop-Transcript | Out-Null
