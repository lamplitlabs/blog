#!/usr/bin/env bash
# Screenshot the pprof web UI for the "Go generics and GC shapes" post.
#
#   BROWSER_PATH=<chrome-headless-shell> bash scripts/go-generics-shapes/shots.sh <work-dir>
#
# Run after measure.sh. Serves the CPU profiles it saved with
# `go tool pprof -http` (no browser is opened) and saves 1440-wide PNG
# screenshots into <work-dir>/shots:
#   flame-gen-method.png   flame graph of the scan through MaxBy[Rec] (method)
#   flame-gen-func.png     the same scan through MaxFunc[Rec] (func value)
#   flame-sort-slice.png   sort.Slice on 100,000 records
#   top-*.txt              the same profiles as text (pprof -top)
set -euo pipefail
work="$(cd "$1" && pwd)"
here="$(cd "$(dirname "$0")" && pwd)"
browser="${BROWSER_PATH:?set BROWSER_PATH to a headless Chromium (chrome-headless-shell)}"
mkdir -p "$work/shots"
port_m=${PORT_M:-18741}
port_f=${PORT_F:-18742}
port_s=${PORT_S:-18743}
bin="$work/bin/gshape"

for p in scan-gen-method scan-gen-func sort-slice sort-slices-func; do
  go tool pprof -top -nodecount=15 "$bin" "$work/profiles/$p.pprof" >"$work/shots/top-$p.txt" 2>&1
done

srv() { # srv <port> <profile>
  go tool pprof -no_browser -http="127.0.0.1:$1" -source_path="$here/gshape" -trim_path=example.com/gshape \
    "$bin" "$work/profiles/$2.pprof" >/dev/null 2>&1 &
}
srv "$port_m" scan-gen-method
p1=$!
srv "$port_f" scan-gen-func
p2=$!
srv "$port_s" sort-slice
p3=$!
trap 'kill $p1 $p2 $p3 2>/dev/null || true; rm -rf "$work/shots/.chrome"' EXIT
for port in $port_m $port_f $port_s; do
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
shot "http://127.0.0.1:$port_m/ui/flamegraph" "$work/shots/flame-gen-method.png" 900
shot "http://127.0.0.1:$port_f/ui/flamegraph" "$work/shots/flame-gen-func.png" 900
shot "http://127.0.0.1:$port_s/ui/flamegraph" "$work/shots/flame-sort-slice.png" 900
ls -l "$work/shots"
