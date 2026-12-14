# Diagnose why this PC cannot reach the Jira server. Writes reports\schedule\jira_network_diag.txt
$ErrorActionPreference = "Continue"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$Out = Join-Path $RepoRoot "reports\schedule\jira_network_diag.txt"
New-Item -ItemType Directory -Force -Path (Split-Path $Out) | Out-Null
$jiraUrl = (Get-Content (Join-Path $RepoRoot ".env") | Where-Object { $_ -match '^JIRA_URL=' } | Select-Object -First 1) -replace '^JIRA_URL=', ''
$uri = [Uri]$jiraUrl.Trim()
$h = $uri.Host
$lines = @("time: $(Get-Date -Format s)", "jira: $($uri.Scheme)://$h port $($uri.Port)")
try {
    $dns = Resolve-DnsName $h -ErrorAction Stop | Where-Object { $_.IPAddress } | ForEach-Object { $_.IPAddress }
    $lines += "dns: $($dns -join ', ')"
} catch { $lines += "dns: FAILED $($_.Exception.Message)" }
foreach ($port in @($uri.Port, 443, 80, 8080, 8443, 5000, 5001)) {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $ok = $client.ConnectAsync($h, $port).Wait(3000) -and $client.Connected
        $lines += "tcp ${port}: " + ($(if ($ok) { "open" } else { "closed/timeout" }))
    } catch { $lines += "tcp ${port}: error $($_.Exception.InnerException.Message)" } finally { $client.Close() }
}
$lines += "winhttp proxy: " + ((netsh winhttp show proxy) -join ' ').Trim()
$ie = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings' -ErrorAction SilentlyContinue
$lines += "user proxy: enabled=$($ie.ProxyEnable) server=$($ie.ProxyServer) pac=$($ie.AutoConfigURL)"
$lines += "env proxy: HTTPS_PROXY=$env:HTTPS_PROXY HTTP_PROXY=$env:HTTP_PROXY"
$vpn = Get-NetAdapter -ErrorAction SilentlyContinue | Where-Object { $_.Status -eq 'Up' } | ForEach-Object { "$($_.Name) [$($_.InterfaceDescription)]" }
$lines += "adapters up: $($vpn -join '; ')"
try {
    $r = Invoke-WebRequest -UseBasicParsing -Uri ($jiraUrl.TrimEnd('/') + '/status') -TimeoutSec 8
    $lines += "https /status: $($r.StatusCode)"
} catch { $lines += "https /status: $($_.Exception.Message)" }
$lines | Set-Content -Path $Out -Encoding UTF8
