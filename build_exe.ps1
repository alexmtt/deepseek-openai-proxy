param(
    [switch]$OneFile
)

$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot

python -m pip install --upgrade pyinstaller

$bundleMode = if ($OneFile) { "--onefile" } else { "--onedir" }

python -m PyInstaller `
    --noconfirm `
    --clean `
    $bundleMode `
    --name DeepSeekProxy `
    --collect-all wasmtime `
    --add-data "dsk\\wasm;dsk\\wasm" `
    run_proxy.py

Write-Host ""
if ($OneFile) {
    Write-Host "Done. EXE: $PSScriptRoot\dist\DeepSeekProxy.exe"
} else {
    Write-Host "Done. EXE: $PSScriptRoot\dist\DeepSeekProxy\DeepSeekProxy.exe"
}
