$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path

$Candidates = @(
    (Join-Path $ProjectRoot ".venv\Scripts\python.exe"),
    (Join-Path $ProjectRoot "venv\Scripts\python.exe")
)
$Python = $Candidates | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $Python) {
    Write-Error "No project virtual environment found. Run .\setup.ps1, then retry this command."
    exit 1
}

Set-Location $ProjectRoot
& $Python -m src.cli @args
exit $LASTEXITCODE
