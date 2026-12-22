#!/usr/bin/env bash
# Build the AWS Lambda package for the public demo: build/lambda/claimable-lambda.zip
# Linux wheels are downloaded for Python 3.12 / x86_64, so this works from Windows or macOS without Docker.
# The demo reads descriptions with the rule reader only (no model, no key), so it needs no secrets.
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PY:-python}
case "$PY" in */*) PY="$(cd "$(dirname "$PY")" && pwd)/$(basename "$PY")";; esac  # absolute: the zip step runs in another directory
OUT=build/lambda
rm -rf "$OUT" && mkdir -p "$OUT/package"

echo "1/3 Linux wheels"
"$PY" -m pip install --quiet --target "$OUT/package" --platform manylinux2014_x86_64 --implementation cp \
  --python-version 3.12 --only-binary=:all: \
  fastapi mangum "pydantic>=2.7" langgraph langchain-core

# optional extras the demo never uses: compression for LangSmith tracing, and numpy if a dependency pulled it in
rm -rf "$OUT"/package/zstandard* "$OUT"/package/numpy*

echo "2/3 app"
cp -r src/claimable "$OUT/package/claimable"
find "$OUT/package" -name "__pycache__" -type d -prune -exec rm -rf {} +

echo "3/3 zip"
(cd "$OUT/package" && "$PY" -c "
import os, zipfile
with zipfile.ZipFile('../claimable-lambda.zip', 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for root, _, files in os.walk('.'):
        for f in files:
            p = os.path.join(root, f)
            z.write(p, os.path.relpath(p, '.'))
")
SIZE=$(stat -c %s "$OUT/claimable-lambda.zip")
UNZ=$(du -sb "$OUT/package" | cut -f1)
echo "zip: $((SIZE / 1024 / 1024)) MB, unzipped: $((UNZ / 1024 / 1024)) MB"
[ "$SIZE" -lt 52428800 ] || { echo "too big for direct upload (50 MB)"; exit 1; }
[ "$UNZ" -lt 262144000 ] || { echo "too big for Lambda (250 MB unzipped)"; exit 1; }
