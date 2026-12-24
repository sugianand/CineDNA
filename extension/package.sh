#!/usr/bin/env bash
# Build dist/cinedna-extension.zip for the Chrome Web Store (manifest.json at the zip root).
# The store build drops the http://localhost/* host permission, which only
# matters for local development and would need extra justification in review.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
mkdir -p dist
rm -rf dist/build dist/cinedna-extension.zip
mkdir -p dist/build
cp -R background.js popup.html popup.css popup.js \
  sidepanel.html sidepanel.css sidepanel.js options.html options.js \
  lib icons content dist/build/
python3 - <<'PY'
import json
with open("manifest.json") as f:
    manifest = json.load(f)
manifest["host_permissions"] = [p for p in manifest.get("host_permissions", []) if not p.startswith("http://localhost")]
with open("dist/build/manifest.json", "w") as f:
    json.dump(manifest, f, indent=2)
    f.write("\n")
PY
(cd dist/build && zip -r -X -q ../cinedna-extension.zip . -x '*.DS_Store')
rm -rf dist/build
echo "Wrote $(pwd)/dist/cinedna-extension.zip"
