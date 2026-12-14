#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Installe l'environnement Python de pareto_prix_performance.py.
# Utilise uv si disponible, sinon retombe sur venv + pip.
#
# Usage :
#   ./install.sh                # cree .venv et installe les dependances
#   ./install.sh --recreate     # recree l'environnement de zero
#   ./install.sh --python 3.12  # version de Python demandee (uv)
#   PYTHON=python3.12 ./install.sh
# ---------------------------------------------------------------------------
set -euo pipefail

cd "$(dirname "$0")"

VENV="${VENV:-.venv}"
RECREATE=0
PY_SPEC="${PYTHON:-}"

while [ $# -gt 0 ]; do
    case "$1" in
        -r|--recreate) RECREATE=1; shift ;;
        -p|--python)   PY_SPEC="${2:-}"; shift 2 ;;
        -h|--help)     sed -n '2,11p' "$0"; exit 0 ;;
        *) echo "Option inconnue : $1" >&2; exit 2 ;;
    esac
done

echo "==> Dependances : $(tr '\n' ' ' < requirements.txt)"

# --- Creation / recreation de l'environnement virtuel -----------------------
if [ "$RECREATE" -eq 1 ] && [ -d "$VENV" ]; then
    echo "==> Suppression de $VENV"
    rm -rf -- "$VENV"
fi

if command -v uv >/dev/null 2>&1; then
    echo "==> uv detecte : $(uv --version)"
    if [ -d "$VENV" ]; then
        echo "==> $VENV existe deja"
    elif [ -n "$PY_SPEC" ]; then
        uv venv --python "$PY_SPEC" "$VENV"
    else
        uv venv "$VENV"
    fi
    echo "==> Installation avec uv"
    VIRTUAL_ENV="$PWD/$VENV" uv pip install -r requirements.txt
else
    echo "==> uv introuvable : repli sur venv + pip"
    BASE_PY="${PY_SPEC:-python3}"
    "$BASE_PY" -m venv "$VENV"
    echo "==> Installation avec pip"
    "$VENV/bin/python" -m pip install --upgrade pip >/dev/null
    "$VENV/bin/python" -m pip install -r requirements.txt
fi

# --- Verification -----------------------------------------------------------
"$VENV/bin/python" -c "import sys, numpy, pandas, matplotlib; print('==> OK : python', sys.version.split()[0], '| pandas', pandas.__version__, '| matplotlib', matplotlib.__version__, '| numpy', numpy.__version__)"

cat <<EOT

Environnement pret dans : $VENV

Generer le graphique :
    ./run.sh                                   # modeles.csv -> pareto.svg
    ./run.sh modeles.csv -o sortie.svg --figsize 20 12
    .venv/bin/python svg_vers_png.py pareto.svg -o pareto.png --width 3600
    ./run.sh --help                            # toutes les options

EOT
