#!/usr/bin/env bash
# Build standalone Linux bundle (Debian/Ubuntu/Mint). Must be executed natively on Linux (PyInstaller does not cross-compile).
set -euo pipefail
cd "$(dirname "$0")"

if ! python3 -c "import tkinter" 2>/dev/null; then
    echo "Missing tkinter. Install it with:  sudo apt install python3-tk python3-venv" >&2
    exit 1
fi

if [ ! -x .venv-linux/bin/python ]; then
    echo "[1/3] Creating virtual environment (.venv-linux)..."
    python3 -m venv .venv-linux
fi

echo "[2/3] Installing build requirements..."
.venv-linux/bin/python -m pip install --quiet --upgrade pip
.venv-linux/bin/python -m pip install --quiet -r requirements-build.txt

echo "[3/3] Building FinanceTracker..."
.venv-linux/bin/python -m PyInstaller --noconfirm --clean FinanceTracker.spec

echo
echo "Done: dist/FinanceTracker/FinanceTracker"