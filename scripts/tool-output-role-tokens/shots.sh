#!/usr/bin/env bash
# Screenshot the report.html that bench.py writes into <work-dir>.
#
#   BROWSER_PATH=<chrome-headless-shell> bash scripts/tool-output-role-tokens/shots.sh <work-dir>
#
# Serves <work-dir> on 127.0.0.1 and saves <work-dir>/shots/report.png.
# gen_images.py turns it into webp.
set -euo pipefail
work="$(cd "$1" && pwd)"
browser="${BROWSER_PATH:?set BROWSER_PATH to a headless Chromium (chrome-headless-shell)}"
port=${PORT:-18977}
mkdir -p "$work/shots"
python3 -m http.server "$port" --bind 127.0.0.1 --directory "$work" >/dev/null 2>&1 &
srv=$!
trap 'kill $srv 2>/dev/null || true; rm -rf "$work/shots/.chrome"' EXIT
for _ in $(seq 1 50); do curl -fs "http://127.0.0.1:$port/report.html" >/dev/null && break; sleep 0.2; done
rm -rf "$work/shots/.chrome"
"$browser" --headless=new --user-data-dir="$work/shots/.chrome" --hide-scrollbars \
  --window-size="${REPORT_WIDTH:-1440},${REPORT_HEIGHT:-900}" --virtual-time-budget=3000 \
  --screenshot="$work/shots/report.png" "http://127.0.0.1:$port/report.html" >/dev/null 2>&1
ls -l "$work/shots"
