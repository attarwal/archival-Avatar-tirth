#!/usr/bin/env sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)

if [ -x "$SCRIPT_DIR/.venv/bin/python" ]; then
    PYTHON="$SCRIPT_DIR/.venv/bin/python"
elif [ -x "$SCRIPT_DIR/venv/bin/python" ]; then
    PYTHON="$SCRIPT_DIR/venv/bin/python"
else
    echo "No project virtual environment found." >&2
    echo "Run ./setup.sh, then retry this command." >&2
    exit 1
fi

cd "$SCRIPT_DIR"
exec "$PYTHON" -m src.cli "$@"
