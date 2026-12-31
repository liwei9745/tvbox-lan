#!/usr/bin/env bash
# Phase 16 gate: parse every workbench script (classic and ES modules).
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd)
cd "$root"

# Classic scripts (global qrcode / hls globals, no import/export).
mapfile -t classic < <(find admin -maxdepth 1 -name "*.js" -type f | sort)
for f in "${classic[@]}"; do
  node --check "$f"
done

# Workbench ES modules are served directly to the WebView; parse them as modules.
mapfile -t files < <(find admin/assets -name "*.js" -type f | sort)
for f in "${files[@]}"; do
  node --input-type=module --check < "$f"
done
echo "workbench syntax OK: ${#classic[@]} classic + ${#files[@]} modules"
