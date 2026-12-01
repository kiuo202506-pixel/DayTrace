# DayTrace · 昼迹 Windows 桌面毛玻璃小组件启动器 (按需手动运行，不做开机自启)
$ErrorActionPreference = 'Stop'
$Port = 8320
$Url = "http://127.0.0.1:$Port/?widget=1"
$HealthUrl = "http://127.0.0.1:$Port/api/widget/summary"

$ServerUp = $false
try {
    $null = Invoke-RestMethod -Uri $HealthUrl -TimeoutSec 2
    $ServerUp = $true
} catch {
    $ServerUp = $false
}

if (-not $ServerUp) {
    Write-Host "[DayTrace] 正在后台启动本地服务 (127.0.0.1:$Port)..." -ForegroundColor Cyan
    $env:PYTHONUTF8 = "1"
    $PyExe = ""
    $CfgFile = Join-Path $PSScriptRoot "config.local.json"
    if (Test-Path $CfgFile) {
        try {
            $cfg = Get-Content $CfgFile -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($cfg.python_bin -and (Test-Path $cfg.python_bin)) { $PyExe = $cfg.python_bin }
        } catch {}
    }
    if (-not $PyExe) {
        $VenvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
        if (Test-Path $VenvPy) { $PyExe = $VenvPy } else { $PyExe = "python" }
    }
    Start-Process -FilePath $PyExe `
        -ArgumentList "cli.py", "serve", "--host", "127.0.0.1", "--port", "$Port" `
        -WorkingDirectory $PSScriptRoot `
        -WindowStyle Hidden
    for ($i = 0; $i -lt 15; $i++) {
        Start-Sleep -Milliseconds 600
        try {
            $null = Invoke-RestMethod -Uri $HealthUrl -TimeoutSec 2
            break
        } catch {}
    }
}

$EdgePaths = @(
    "${env:ProgramFiles(x86)}\Microsoft\Edge\Application\msedge.exe",
    "${env:ProgramFiles}\Microsoft\Edge\Application\msedge.exe"
)
$EdgeExe = $EdgePaths | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $EdgeExe) {
    Start-Process $Url
    exit 0
}

$ProfileDir = Join-Path $PSScriptRoot ".runtime\widget-edge-profile"
New-Item -ItemType Directory -Force -Path $ProfileDir | Out-Null

Start-Process -FilePath $EdgeExe -ArgumentList @(
    "--app=$Url",
    "--window-size=360,560",
    "--user-data-dir=$ProfileDir"
)
Write-Host "[DayTrace] 已启动桌面小组件：$Url" -ForegroundColor Green