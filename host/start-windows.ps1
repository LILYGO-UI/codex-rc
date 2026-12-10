$ErrorActionPreference = 'Stop'
$source = Split-Path -Parent $MyInvocation.MyCommand.Path
$localAppData = [Environment]::GetFolderPath('LocalApplicationData')
if ([string]::IsNullOrWhiteSpace($localAppData)) {
    $localAppData = Join-Path $env:USERPROFILE 'AppData\Local'
}
$root = Join-Path $localAppData 'LilyGo\CodexRC'
$python = Join-Path $root 'venv\Scripts\python.exe'
$rc = Join-Path $root 'bin\codex-rc.cmd'

if (!(Test-Path $python) -or !(Test-Path $rc)) {
    & (Join-Path $source 'install.ps1')
    if ($LASTEXITCODE -ne 0) {
        exit $LASTEXITCODE
    }
}

function Get-RcSetting([string]$Name) {
    $value = [Environment]::GetEnvironmentVariable("CODEX_RC_$Name")
    if ([string]::IsNullOrEmpty($value)) {
        $value = [Environment]::GetEnvironmentVariable("AGENT_RC_$Name")
    }
    return $value
}

$codex = Get-RcSetting 'CODEX_CLI'
if ([string]::IsNullOrWhiteSpace($codex)) {
    $codexHome = if ($env:CODEX_HOME) { $env:CODEX_HOME } else { Join-Path $HOME '.codex' }
    $candidates = @(
        (Join-Path $codexHome 'packages\standalone\current\bin\codex.exe'),
        (Join-Path $codexHome 'packages\standalone\current\codex.exe')
    )
    foreach ($candidate in $candidates) {
        if (Test-Path $candidate) {
            $codex = $candidate
            break
        }
    }
}
if ([string]::IsNullOrWhiteSpace($codex)) {
    $command = Get-Command codex.exe -ErrorAction SilentlyContinue
    if ($null -eq $command) {
        $command = Get-Command codex -ErrorAction SilentlyContinue
    }
    if ($null -ne $command) {
        $codex = $command.Source
    }
}
if ([string]::IsNullOrWhiteSpace($codex)) {
    throw 'Codex CLI was not found. Install Codex or set CODEX_RC_CODEX_CLI.'
}

& $codex app-server daemon start
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

& $rc bridge --check
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

$pairBind = Get-RcSetting 'PAIR_BIND'
if ([string]::IsNullOrWhiteSpace($pairBind)) {
    & $rc pair start
} else {
    & $rc pair start --bind $pairBind
}
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

if ((Get-RcSetting 'HEADLESS') -eq '1' -or (Get-RcSetting 'SKIP_DESKTOP') -eq '1') {
    Write-Host 'Codex RC services started.'
    exit 0
}

& $codex app
