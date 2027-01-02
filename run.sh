#!/usr/bin/env bash
# Update modeles.csv and edition.json from QuelleIA, then generate:
#   pareto.*                   QuelleIA score vs AA cost per task (reference, max effort)
#   pareto.router.*            QuelleIA score vs OpenRouter estimated cost, every reasoning effort
#   pareto.aa.*                QuelleIA score vs AA index with average line
#   index.html                 static interactive page
set -euo pipefail

cd "$(dirname "$0")"

CSV_URL="https://quelleia.com/donnees/modeles.csv"
EDITION_URL="https://quelleia.com/donnees/edition.json"

# --- modeles.csv -----------------------------------------------------------
echo "==> Updating modeles.csv"
TMP_CSV="$(mktemp ./.modeles.csv.XXXXXX)"
if ! command -v curl >/dev/null 2>&1; then
    rm -f "$TMP_CSV"
    echo "! curl not found: modeles.csv left untouched." >&2
elif curl -fsSL --retry 2 --connect-timeout 10 --max-time 90 \
        -o "$TMP_CSV" "$CSV_URL"; then
    HEADER="$(head -n 1 "$TMP_CSV" || true)"
    if printf '%s' "$HEADER" | grep -q 'identifiant' \
            && printf '%s' "$HEADER" | grep -q 'score_ia' \
            && printf '%s' "$HEADER" | grep -q 'prix_entree_eur_par_million_de_jetons'; then
        mv -f "$TMP_CSV" modeles.csv
        echo "==> modeles.csv updated ($(wc -l < modeles.csv | tr -d ' ') lines)"
    else
        rm -f "$TMP_CSV"
        echo "! Unexpected header: existing modeles.csv kept." >&2
    fi
else
    rm -f "$TMP_CSV"
    echo "! Download failed: existing modeles.csv kept." >&2
fi

if [ ! -f modeles.csv ]; then
    echo "! No modeles.csv available locally." >&2
    exit 1
fi

# --- edition.json (edition date + EUR/USD rate) ---------------------------
mkdir -p .cache
TMP_ED="$(mktemp ./.cache/.edition.json.XXXXXX)"
if command -v curl >/dev/null 2>&1 \
        && curl -fsSL --retry 1 --connect-timeout 10 --max-time 90 \
            -o "$TMP_ED" "$EDITION_URL" && grep -q '"edition"' "$TMP_ED"; then
    mv -f "$TMP_ED" .cache/quelleia_edition.json
else
    rm -f "$TMP_ED"
    if [ -f .cache/quelleia_edition.json ]; then
        echo "! edition.json not downloaded: local cache kept." >&2
    else
        echo "! edition.json not downloaded and no local cache." >&2
    fi
fi

# --- Charts ---------------------------------------------------------------
if [ -x .venv/bin/python ]; then
    PYTHON=".venv/bin/python"
else
    echo "! .venv not found: using python3 (run ./install.sh)." >&2
    PYTHON="python3"
fi

echo "==> $PYTHON -m pareto.cli"
exec "$PYTHON" -m pareto.cli