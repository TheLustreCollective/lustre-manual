#!/bin/bash
# Build the Lustre manual site with change indicators.
#
# This script handles the full build pipeline:
#   1. Convert DocBook XML to Markdown (regenerates content/)
#   2. Detect upstream changes vs ~6 months ago and inject status indicators
#   3. Build the static site with Zola
#   4. Revert the status indicators so they are never committed
#
# Usage:
#   ./tools/build.sh              # full rebuild with change detection
#   ./tools/build.sh --no-convert # skip conversion, just detect + build
#   ./tools/build.sh --serve      # build and serve locally

set -euo pipefail
cd "$(dirname "$0")/.."

NO_CONVERT=false
SERVE=false

for arg in "$@"; do
    case "$arg" in
        --no-convert) NO_CONVERT=true ;;
        --serve) SERVE=true ;;
    esac
done

# Step 1: Convert DocBook to Markdown
if [ "$NO_CONVERT" = false ]; then
    echo "==> Converting DocBook to Markdown..."
    python3 tools/convert_docbook.py
fi

# Step 2: Detect changes and inject status indicators
echo "==> Detecting upstream changes..."
python3 tools/update_status.py

# Step 3: Build the site
echo "==> Building site..."
if [ "$SERVE" = true ]; then
    echo "    (status indicators are in working tree — do not commit)"
    echo "    (press Ctrl+C to stop, indicators will be reverted)"
    trap 'echo "==> Reverting status indicators..."; python3 tools/update_status.py --clear; echo "==> Done."' EXIT
    zola serve
else
    zola build
    # Step 4: Revert status indicators from content files
    echo "==> Reverting status indicators from content files..."
    python3 tools/update_status.py --clear
    echo "==> Done."
fi
