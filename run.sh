#!/usr/bin/env bash
# ---------------------------------------------------------------------------
# Lance pareto_prix_performance.py dans l'environnement du projet.
#
# Sans argument :  ./run.sh          ->  modeles.csv -o pareto.svg (+ pareto.png haute résolution)
# Avec arguments : ./run.sh <args>   ->  passes tels quels au script Python.
#
# Variables d'environnement :
#   PY=/chemin/vers/python   interpreteur a utiliser (sinon .venv, sinon python3)
#   VENV=.venv               repertoire de l'environnement virtuel
#
# Exemples :
#   ./run.sh
#   ./run.sh modeles.csv -o pareto.svg --figsize 20 12
#   ./run.sh --statuts classé
# ---------------------------------------------------------------------------
set -euo pipefail

cd "$(dirname "$0")"

VENV="${VENV:-.venv}"
SCRIPT="pareto_prix_performance.py"

if [ ! -f "$SCRIPT" ]; then
    echo "Fichier manquant : $SCRIPT" >&2
    exit 1
fi

# --- Choix de l'interpreteur ------------------------------------------------
if [ -n "${PY:-}" ]; then
    PYTHON_BIN="$PY"
elif [ -x "$VENV/bin/python" ]; then
    PYTHON_BIN="$VENV/bin/python"
elif command -v uv >/dev/null 2>&1; then
    echo "==> Pas de $VENV : uv run (faites ./install.sh pour un venv persistant)" >&2
    PYTHON_BIN="uv run --with-requirements requirements.txt python"
else
    echo "==> Pas de $VENV ni de uv : utilisation de python3" >&2
    PYTHON_BIN="python3"
fi

# --- Arguments par défaut ---------------------------------------------------
if [ $# -eq 0 ]; then
    set -- "modeles.csv" "-o" "pareto.svg"
fi

echo "==> $PYTHON_BIN $SCRIPT $*"
exec $PYTHON_BIN "$SCRIPT" "$@"
