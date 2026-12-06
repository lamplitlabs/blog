#!/usr/bin/env bash
# Screenshot the two HTML pages bench.py writes (the per-URL matrix and one agent run).
#
#   BROWSER_PATH=<chrome-headless-shell> bash scripts/ai-security-ssrf/shots.sh <work-dir>
#
# Serves <work-dir> on 127.0.0.1 and saves <work-dir>/shots/report.png (1440 wide,
# whole table) and agent.png / agent-pinned.png. gen_images.py turns them into webp.
set -euo pipefail
work="$(cd "$1" && pwd)"
browser="${BROWSER_PATH:?set BROWSER_PATH to a headless Chromium (chrome-headless-shell)}"
port=${PORT:-18962}
mkdir -p "$work/shots"
python3 -m http.server "$port" --bind 127.0.0.1 --directory "$work" >/dev/null 2>&1 &
srv=$!
trap 'kill $srv 2>/dev/null || true; rm -rf "$work/shots/.chrome"' EXIT
for _ in $(seq 1 50); do curl -fs "http://127.0.0.1:$port/report.html" >/dev/null && break; sleep 0.2; done
shot() { # shot <png> <page> <width> <height>
  rm -rf "$work/shots/.chrome"
  "$browser" --headless=new --user-data-dir="$work/shots/.chrome" --hide-scrollbars \
    --window-size="$3,$4" --virtual-time-budget=3000 --screenshot="$1" "http://127.0.0.1:$port/$2" >/dev/null 2>&1
}
shot "$work/shots/report.png" report.html 1440 1500
for p in agent agent-pinned; do
  [ -f "$work/$p.html" ] && shot "$work/shots/$p.png" "$p.html" 1440 700
done
ls -l "$work/shots"
