#!/usr/bin/env bash
# CPU profiles for the "Rust stdout is line-buffered" post: where println! and
# BufWriter spend their time when stdout is a pipe.
#
#   bash scripts/rust-buffered-io/profile.sh <work-dir>
#
# Run after measure.sh (it reuses <work-dir>/iobench). Uses /usr/bin/sample
# (macOS, no root) and the folding/SVG scripts of the Rust profiling guide in
# scripts/rust-profiling-logstat. Writes <variant>.sample.txt, .folded, .svg.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
prof="$here/../rust-profiling-logstat"
work="$(cd "$1" && pwd)"
bin="$work/iobench"

# Enough lines that each run outlives a 4 s sample at 1 ms (the pipe reader
# is cat into /dev/null, so nothing touches the disk).
for spec in println:20000000 bufwriter:80000000; do
  v=${spec%%:*}; n=${spec##*:}
  rm -f "$work/prof.fifo"; mkfifo "$work/prof.fifo"
  cat "$work/prof.fifo" >/dev/null &
  reader=$!
  "$bin" write "$v" "$n" >"$work/prof.fifo" &
  pid=$!
  sleep 0.5
  /usr/bin/sample "$pid" 4 1 -mayDie -file "$work/$v.sample.txt" >/dev/null 2>&1
  wait "$pid" "$reader"
  rm -f "$work/prof.fifo"
  python3 "$prof/fold_sample.py" "$work/$v.sample.txt" >"$work/$v.folded"
  FLAMEGRAPH_ROOT="iobench::main" python3 "$prof/flamegraph_svg.py" "$work/$v.folded" "$work/$v.svg" \
    "iobench write $v | cat: CPU flame graph, /usr/bin/sample 4 s at 1 ms" 1400
done
echo "profiles: $work/*.svg"
