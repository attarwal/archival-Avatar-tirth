$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectRoot

$PythonCommand = $null
if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3.11 -c "import sys; raise SystemExit(sys.version_info[:2] != (3, 11))"
    if ($LASTEXITCODE -eq 0) {
        $PythonCommand = @("py", "-3.11")
    }
}
if (-not $PythonCommand -and (Get-Command python -ErrorAction SilentlyContinue)) {
    & python -c "import sys; raise SystemExit(sys.version_info[:2] != (3, 11))"
    if ($LASTEXITCODE -eq 0) {
        $PythonCommand = @("python")
    }
}
if (-not $PythonCommand) {
    Write-Error "Python 3.11 is required. Install it and rerun setup.ps1."
    exit 1
}
if (-not (Test-Path "pyproject.toml")) {
    Write-Error "pyproject.toml is missing. Add the project metadata before running setup."
    exit 1
}

if (-not (Test-Path ".venv")) {
    if ($PythonCommand.Count -eq 2) {
        & $PythonCommand[0] $PythonCommand[1] -m venv .venv
    } else {
        & $PythonCommand[0] -m venv .venv
    }
}

$VenvPython = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
& $VenvPython -m pip install --upgrade pip
& $VenvPython -m pip install -e ".[desktop,meeting]"

if (-not (Test-Path ".env")) {
    if (Test-Path ".env.example") {
        Copy-Item ".env.example" ".env"
        Write-Host "Created .env from .env.example."
    } else {
        Write-Warning ".env.example is missing; no .env file was created."
    }
} else {
    Write-Host "Keeping existing .env."
}

& $VenvPython -m src.cli doctor
exit $LASTEXITCODE
