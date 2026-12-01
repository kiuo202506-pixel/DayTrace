# DayTrace · 昼迹 本地服务启动脚本 (自动探测 Python 环境，按需启动不做开机自启)
$ErrorActionPreference = 'Stop'
$env:PYTHONUTF8 = "1"
Set-Location $PSScriptRoot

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

& $PyExe cli.py serve --host 127.0.0.1 --port 8320