$ErrorActionPreference = 'Stop'
$source = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Get-Command py -ErrorAction SilentlyContinue

if ($null -ne $python) {
    & $python.Source -3 (Join-Path $source 'install.py') @args
} else {
    $python = Get-Command python -ErrorAction SilentlyContinue
    if ($null -eq $python) {
        throw 'Python 3 was not found. Install Python 3.9 or later.'
    }
    & $python.Source (Join-Path $source 'install.py') @args
}

if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
