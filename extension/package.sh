#!/usr/bin/env bash
# Build dist/cinedna-extension.zip for the Chrome Web Store (manifest.json at the zip root).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
mkdir -p dist
rm -f dist/cinedna-extension.zip
zip -r -X -q dist/cinedna-extension.zip \
  manifest.json background.js \
  popup.html popup.css popup.js \
  sidepanel.html sidepanel.css sidepanel.js \
  options.html options.js \
  lib icons content \
  -x '*.DS_Store'
echo "Wrote $(pwd)/dist/cinedna-extension.zip"
