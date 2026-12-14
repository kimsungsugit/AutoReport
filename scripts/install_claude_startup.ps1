$ErrorActionPreference = "Stop"
$candidates = @(
  (Join-Path $env:LOCALAPPDATA "AnthropicClaude\claude.exe"),
  (Join-Path $env:LOCALAPPDATA "Programs\Claude\Claude.exe"),
  (Join-Path $env:LOCALAPPDATA "Programs\claude-desktop\Claude.exe"),
  (Join-Path $env:ProgramFiles "Claude\Claude.exe")
)
$exe = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
$startup = [Environment]::GetFolderPath("Startup")
$link = Join-Path $startup "Claude.lnk"
$shell = New-Object -ComObject WScript.Shell
if ($exe) {
  $shortcut = $shell.CreateShortcut($link)
  $shortcut.TargetPath = $exe
  $shortcut.WorkingDirectory = Split-Path $exe
  $shortcut.WindowStyle = 7
  $shortcut.Description = "Claude desktop (AutoReport Claude job queue)"
  $shortcut.Save()
  Write-Host "OK: startup shortcut -> $exe"
} else {
  $pkg = Get-AppxPackage -Name "*Claude*" -ErrorAction SilentlyContinue | Select-Object -First 1
  if (-not $pkg) { Write-Host "Claude desktop app not found. Install it first."; exit 1 }
  $appId = (Get-AppxPackageManifest $pkg).Package.Applications.Application.Id | Select-Object -First 1
  $shortcut = $shell.CreateShortcut($link)
  $shortcut.TargetPath = "explorer.exe"
  $shortcut.Arguments = "shell:AppsFolder\$($pkg.PackageFamilyName)!$appId"
  $shortcut.Description = "Claude desktop (AutoReport Claude job queue)"
  $shortcut.Save()
  Write-Host "OK: startup shortcut -> Store app $($pkg.PackageFamilyName)"
}
Add-Content -Path (Join-Path (Split-Path -Parent $PSScriptRoot) "reports\schedule\install_hub.log") -Value ("[{0}] claude startup shortcut: {1}" -f (Get-Date -Format s), $link) -Encoding UTF8
