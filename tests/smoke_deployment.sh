#!/usr/bin/env bash
# Check the API and compiled frontend through the same HTTP origin.
set -euo pipefail
base=${1%/}
revision=$2

# Docker's forwarded socket can reset connections before Uvicorn starts.
health_json=$(curl -fsS --retry 8 --retry-all-errors --retry-delay 1 --max-time 3 "$base/api/health")
python3 -c '
import json
import sys

health = json.load(sys.stdin)
if health.get("status") != "ok" or health.get("revision") != sys.argv[1] or not health.get("movies"):
    raise SystemExit(f"Unexpected deployment health: {health}")
print("API health, catalog and revision verified")
' "$revision" <<< "$health_json"

page=$(curl -fsS --max-time 5 "$base/")
bundle_pattern='src="(/assets/[^"]+\.js)"'
if [[ ! $page =~ $bundle_pattern ]]; then
  echo "The homepage did not include a built JavaScript bundle" >&2
  exit 1
fi
bundle=${BASH_REMATCH[1]}
content_type=$(curl -fsS --max-time 5 -o /dev/null -w '%{content_type}' "$base$bundle")
case "$content_type" in
  *javascript*|*ecmascript*) echo "Homepage and JavaScript bundle verified" ;;
  *) echo "Unexpected JavaScript bundle media type: $content_type" >&2; exit 1 ;;
esac
