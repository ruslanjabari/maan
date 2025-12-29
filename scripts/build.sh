#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST="$ROOT/dist"

mkdir -p "$DIST"
python -m zipapp "$ROOT/src" -m "maan.cli:main" -p "/usr/bin/env python3" -o "$DIST/maan"
chmod +x "$DIST/maan"
echo "Built $DIST/maan"
