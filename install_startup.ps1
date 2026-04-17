$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

$oneFileExe = Join-Path $PSScriptRoot "dist\DeepSeekProxy.exe"
$oneDirExe = Join-Path $PSScriptRoot "dist\DeepSeekProxy\DeepSeekProxy.exe"

if (Test-Path -LiteralPath $oneFileExe) {
    $exePath = $oneFileExe
} elseif (Test-Path -LiteralPath $oneDirExe) {
    $exePath = $oneDirExe
} else {
    throw "EXE not found. Build first: powershell -ExecutionPolicy Bypass -File .\build_exe.ps1 -OneFile"
}

$startupDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Startup"
$startupBat = Join-Path $startupDir "DeepSeekProxy_Start.bat"

$content = @(
    "@echo off"
    "cd /d `"$PSScriptRoot`""
    "start `"`" /min `"$exePath`""
)

Set-Content -LiteralPath $startupBat -Value $content -Encoding ASCII

Write-Host "Startup script created:"
Write-Host $startupBat
