$ErrorActionPreference = 'Stop'
$source = Split-Path -Parent $MyInvocation.MyCommand.Path
$env:CODEX_RC_HEADLESS = '1'
$env:CODEX_RC_SKIP_DESKTOP = '1'
& (Join-Path $source 'start-windows.ps1') @args
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
Write-Output 'CODEX_RC_BRIDGE_READY'
