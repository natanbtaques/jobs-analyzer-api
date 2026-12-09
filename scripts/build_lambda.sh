#!/usr/bin/env bash
# Stages only what the Lambda needs (app/ + locked runtime deps) in build/lambda, the template's CodeUri.
set -euo pipefail
cd "$(dirname "$0")/.."

rm -rf build/lambda
mkdir -p build/lambda
cp -r app build/lambda/
find build/lambda -type d -name __pycache__ -prune -exec rm -rf {} +
uv export --frozen --no-dev --no-hashes --no-header --no-emit-project -o build/lambda/requirements.txt >/dev/null

echo "Staged build/lambda. Next: sam build"
