#!/usr/bin/env bash
# Writes services/api/requirements.txt and services/ai/requirements.txt from each uv.lock.
# SAM installs them with pip when it builds the functions (infra.md section 7). Run before `sam build`.
# The generated files are gitignored.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

for service in api ai; do
  (cd "$root/services/$service" && uv export --frozen --no-dev --no-emit-project -o requirements.txt)
  echo "wrote services/$service/requirements.txt"
done
