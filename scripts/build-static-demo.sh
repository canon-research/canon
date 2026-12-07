#!/usr/bin/env bash
# Fully static read-only demo (no server): output in frontend/dist, deployable to Cloudflare Pages / any static host.
set -euo pipefail
cd "$(dirname "$0")/.."
python backend/scripts/build_static_demo.py
cd frontend
[ -d node_modules ] || npm ci
npm run build:static
echo "static demo ready in frontend/dist ($(du -sh dist | cut -f1))"
