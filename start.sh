#!/usr/bin/env sh
set -eu

DATA_DIR="${TWIGGY_DATA_DIR:-twiggy_genie_v1}"
if [ ! -f "${DATA_DIR}/restaurants.json" ] || [ ! -f "${DATA_DIR}/dishes.json" ]; then
  echo "Dataset missing at ${DATA_DIR}; fetching official archive..."
  python -c "
import os, urllib.request, zipfile, io
url = os.environ['TWIGGY_DATASET_URL']
req = urllib.request.Request(url, headers={'User-Agent': 'TwiggyGenie/1.0'})
with urllib.request.urlopen(req, timeout=30) as resp:
    data = resp.read()
with zipfile.ZipFile(io.BytesIO(data)) as zf:
    zf.extractall('.')
print('Dataset extracted successfully.')
"
fi

echo "Running Alembic migrations..."
alembic upgrade head

echo "Starting Twiggy Genie on port ${PORT:-8000}..."
exec uvicorn main:app --host 0.0.0.0 --port "${PORT:-8000}"
