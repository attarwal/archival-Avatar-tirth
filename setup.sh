#!/usr/bin/env sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$SCRIPT_DIR"

if command -v python3.11 >/dev/null 2>&1; then
    PYTHON=python3.11
elif command -v python3 >/dev/null 2>&1 && python3 -c 'import sys; raise SystemExit(sys.version_info[:2] != (3, 11))'; then
    PYTHON=python3
else
    echo "Python 3.11 is required. Install it and rerun setup.sh." >&2
    exit 1
fi

"$PYTHON" -c 'import sys; raise SystemExit(sys.version_info[:2] != (3, 11))' || {
    echo "Python 3.11 is required; the selected interpreter is a different version." >&2
    exit 1
}

if [ ! -f "pyproject.toml" ]; then
    echo "pyproject.toml is missing. Add the project metadata before running setup." >&2
    exit 1
fi

if [ ! -d ".venv" ]; then
    "$PYTHON" -m venv .venv
fi

.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e ".[desktop,meeting]"

if [ ! -f ".env" ]; then
    if [ -f ".env.example" ]; then
        cp ".env.example" ".env"
        echo "Created .env from .env.example."
    else
        echo ".env.example is missing; no .env file was created." >&2
    fi
else
    echo "Keeping existing .env."
fi

.venv/bin/python -m src.cli doctor
