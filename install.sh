#!/usr/bin/env bash
# Install Python dependencies into .venv (uv when available, else venv + pip).
set -euo pipefail

cd "$(dirname "$0")"

echo "==> Dependencies: $(tr '\n' ' ' < requirements.txt)"

if command -v uv >/dev/null 2>&1; then
    echo "==> Installing with uv"
    [ -d .venv ] || uv venv .venv
    VIRTUAL_ENV="$PWD/.venv" uv pip install -r requirements.txt
else
    echo "==> uv not found: venv + pip"
    [ -d .venv ] || python3 -m venv .venv
    .venv/bin/python -m pip install --upgrade pip >/dev/null
    .venv/bin/python -m pip install -r requirements.txt
fi

.venv/bin/python -c "import sys, numpy, pandas, matplotlib; print('==> OK: python', sys.version.split()[0], '| pandas', pandas.__version__, '| matplotlib', matplotlib.__version__, '| numpy', numpy.__version__)"

echo
echo "Environment ready in: .venv"
echo "Generate the charts: ./run.sh"