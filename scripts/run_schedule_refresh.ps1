$ErrorActionPreference = "Continue"
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$LogDir = Join-Path $RepoRoot "reports\schedule"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$LogFile = Join-Path $LogDir "refresh.log"

function Write-Log([string]$Message) {
    $line = "[{0}] {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $Message
    Add-Content -Path $LogFile -Value $line -Encoding UTF8
}

$PythonExe = "C:\msys64\mingw64\bin\python.exe"
if (-not (Test-Path $PythonExe)) {
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { $PythonExe = $cmd.Source } else { Write-Log "python not found"; exit 1 }
}

$proxyAlive = $false
try {
    Invoke-WebRequest -Uri "http://localhost:18923/api/regenerate/status" -UseBasicParsing -TimeoutSec 5 | Out-Null
    $proxyAlive = $true
} catch {
    $proxyAlive = $false
}
if (-not $proxyAlive) {
    Write-Log "jira_proxy not running - starting"
    Start-Process -FilePath $PythonExe -ArgumentList "`"$(Join-Path $RepoRoot 'scripts\jira_proxy.py')`"" -WorkingDirectory $RepoRoot -WindowStyle Hidden
    Start-Sleep -Seconds 3
}

Push-Location $RepoRoot
try {
    $output = & $PythonExe (Join-Path $RepoRoot "scripts\refresh_schedule.py") 2>&1 | Out-String
    Write-Log ("refresh exit={0} {1}" -f $LASTEXITCODE, $output.Trim())
    $weekly = & $PythonExe (Join-Path $RepoRoot "scripts\weekly_digest.py") --auto 2>&1 | Out-String
    if ($weekly.Trim()) { Write-Log ("weekly exit={0} {1}" -f $LASTEXITCODE, $weekly.Trim()) }
    $brief = & $PythonExe (Join-Path $RepoRoot "scripts\daily_brief.py") --auto 2>&1 | Out-String
    if ($brief.Trim()) { Write-Log ("brief exit={0} {1}" -f $LASTEXITCODE, $brief.Trim()) }
    & $PythonExe (Join-Path $RepoRoot "scripts\task_progress.py") 2>&1 | Out-Null
    $risk = & $PythonExe (Join-Path $RepoRoot "scripts\deadline_risk.py") --auto 2>&1 | Out-String
    if ($risk.Trim()) { Write-Log ("deadline risk {0}" -f $risk.Trim()) }
    $drafts = & $PythonExe (Join-Path $RepoRoot "scripts\doc_drafts.py") --auto 2>&1 | Out-String
    if ($drafts.Trim()) { Write-Log ("drafts exit={0} {1}" -f $LASTEXITCODE, $drafts.Trim()) }
    & $PythonExe (Join-Path $RepoRoot "scripts\doc_registry.py") 2>&1 | Out-Null
    $replies = & $PythonExe (Join-Path $RepoRoot "scripts\mail_requests.py") replies 2>&1 | Out-String
    if ($replies -match '"replies": \[".+') { Write-Log ("replies {0}" -f $replies.Trim()) }
    $prep = & $PythonExe (Join-Path $RepoRoot "scripts\prep_work.py") scan 2>&1 | Out-String
    if ($prep -match '\[\s*"[0-9a-f]{12}"') { Write-Log ("prep {0}" -f ($prep -replace '\s+', ' ').Trim()) }
    $fallback = & $PythonExe (Join-Path $RepoRoot "scripts\claude_jobs.py") fallback 2>&1 | Out-String
    if ($fallback -match '"fallback": \[".+') { Write-Log ("claude fallback {0}" -f $fallback.Trim()) }
    # Meeting recordings (plan F1): transcribe in the background with the Windows Python that has faster-whisper.
    $winPy = if ($env:WIN_PYTHON) { $env:WIN_PYTHON } else { "C:\Users\kss11\AppData\Local\Programs\Python\Python312\python.exe" }
    $inbox = Join-Path $RepoRoot "reports\meetings\inbox"
    $audioExt = @(".m4a", ".mp3", ".wav", ".ogg", ".opus", ".webm", ".mp4", ".aac", ".flac", ".amr", ".3gp")
    if ((Test-Path $winPy) -and (Test-Path (Join-Path $RepoRoot "reports\meetings\setup.json")) -and (Test-Path $inbox) -and
        (Get-ChildItem -Path $inbox -File | Where-Object { $audioExt -contains $_.Extension.ToLower() })) {
        $meetingLog = Join-Path $RepoRoot "reports\schedule\meeting_auto.log"
        $env:PYTHONUTF8 = "1"
        Start-Process -FilePath $winPy -ArgumentList "`"$(Join-Path $RepoRoot 'scripts\meeting_notes.py')`" run" -WorkingDirectory $RepoRoot `
            -WindowStyle Hidden -RedirectStandardOutput $meetingLog
        Write-Log "meeting transcription started"
    }
} finally {
    Pop-Location
}
