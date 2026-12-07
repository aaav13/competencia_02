#!/usr/bin/env bash
set -euo pipefail

BUCKET_BASE="gs://alternativealbertv_buckito2026"
FECHA="$(date +%Y%m%d_%H%M%S)"
DEST="${BUCKET_BASE}/respaldos/${FECHA}"

echo "Subiendo respaldo a ${DEST} ..."

gcloud storage rsync -r . "${DEST}" \
  --exclude="\.venv/.*" \
  --exclude="\.git/.*" \
  --exclude="__pycache__/.*" \
  --exclude="\.pytest_cache/.*" \
  --exclude="\.ruff_cache/.*" \
  --exclude="datos/entrada/.*" \
  --exclude="\.DS_Store$"

echo "Respaldo completado. Verificando contenido en ${DEST}:"
gcloud storage ls -r "${DEST}" | head -n 40
