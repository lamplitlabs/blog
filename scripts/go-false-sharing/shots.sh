#!/usr/bin/env bash
# Screenshot the pprof web UI for the "Go false sharing" post.
#
#   BROWSER_PATH=<chrome-headless-shell> bash scripts/go-false-sharing/shots.sh <work-dir>
#
# Run after measure.sh. Serves the two CPU profiles it saved (8 workers, hash
# workload, packed vs pad128 counters) with `go tool pprof -http` (no browser
# is opened) and saves 1440-wide PNG screenshots into <work-dir>/shots:
#   top-packed.png      the top table at line granularity, packed counters
#   top-pad128.png      the same table for the padded layout of the same loop
#   top-lines-*.txt, list-*.txt   the same reports as text (pprof -top -lines, -list)
set -euo pipefail
work="$(cd "$1" && pwd)"
browser="${BROWSER_PATH:?set BROWSER_PATH to a headless Chromium (chrome-headless-shell)}"
src="$(cd "$(dirname "$0")" && pwd)/fsharing"
mkdir -p "$work/shots"
port_a=${PORT_A:-18741}
port_b=${PORT_B:-18742}

go tool pprof -no_browser -http="127.0.0.1:$port_a" -source_path="$src" -trim_path=example.com/fsharing \
  "$work/bin/fsharing" "$work/profiles/hash-packed.pprof" >/dev/null 2>&1 &
p1=$!
go tool pprof -no_browser -http="127.0.0.1:$port_b" -source_path="$src" -trim_path=example.com/fsharing \
  "$work/bin/fsharing" "$work/profiles/hash-pad128.pprof" >/dev/null 2>&1 &
p2=$!
trap 'kill $p1 $p2 2>/dev/null || true; rm -rf "$work/shots/.chrome"' EXIT
for port in $port_a $port_b; do
  for _ in $(seq 1 50); do
    curl -fs "http://127.0.0.1:$port/ui/" >/dev/null && break
    sleep 0.2
  done
done

shot() { # shot <url> <png> <height>
  rm -rf "$work/shots/.chrome"
  "$browser" --headless=new --user-data-dir="$work/shots/.chrome" --hide-scrollbars \
    --window-size="1440,$3" --virtual-time-budget=4000 --screenshot="$2" "$1" >/dev/null 2>&1
}
shot "http://127.0.0.1:$port_a/ui/top?g=lines" "$work/shots/top-packed.png" 700
shot "http://127.0.0.1:$port_b/ui/top?g=lines" "$work/shots/top-pad128.png" 700
# The same reports as text, for the post and for OCR-free checking.
go tool pprof -top -lines -nodecount=12 "$work/bin/fsharing" "$work/profiles/hash-packed.pprof" >"$work/shots/top-lines-packed.txt" 2>/dev/null
go tool pprof -top -lines -nodecount=12 "$work/bin/fsharing" "$work/profiles/hash-pad128.pprof" >"$work/shots/top-lines-pad128.txt" 2>/dev/null
for l in packed pad128; do
  go tool pprof -source_path="$src" -trim_path=example.com/fsharing -list 'main.runCounters.func1' \
    "$work/bin/fsharing" "$work/profiles/hash-$l.pprof" >"$work/shots/list-$l.txt" 2>/dev/null
done
ls -l "$work/shots"
