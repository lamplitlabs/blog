#!/usr/bin/env bash
# Reproduce the measurements of the "Rust dyn Trait vs enum vs generics" post.
#
#   bash scripts/rust-dyn-dispatch/measure.sh <work-dir>
#
# Needs a Rust toolchain (the post used rustc 1.95.0 on an Apple M2 Pro); the
# crate has no dependencies and builds with --offline. Writes into <work-dir>:
#   env.txt    host, rustc, load average at start and end
#   runs.txt   one key=value line per run, REPS interleaved rounds: every
#              cell runs once per round, so host load hits all cells alike
#   sizes.txt  bytes of machine code per hot function (from nm -n addresses)
#   asm/*.s    otool disassembly of sum_dyn, sum_enum, run_dyn_element and
#              run_generic_element
# Then: python3 scripts/rust-dyn-dispatch/summarise.py <work-dir>
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
work="$(mkdir -p "$1" && cd "$1" && pwd)"
export CARGO_TARGET_DIR="$work/target"
REPS=${REPS:-5}
MIXED_IMPL="dyn dyn_scattered enum split"
MIXED_ORDER="single sorted random"
MIXED_N="1024 16384 1000000"
SAMPLER_IMPL="dyn enum generic"
SAMPLER_GRAN="element slice"
VOCAB="32000 152064"

cargo build --release --offline --manifest-path "$here/Cargo.toml" 2>&1 | tail -1
bin="$work/dyndispatch"
cp "$CARGO_TARGET_DIR/release/dyndispatch" "$bin"

{
  echo "date	$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "cpu	$(sysctl -n machdep.cpu.brand_string)"
  echo "os	macOS $(sw_vers -productVersion)"
  echo "rustc	$(rustc --version)"
  echo "load_start	$(sysctl -n vm.loadavg)"
} >"$work/env.txt"

: >"$work/runs.txt"
for rep in $(seq 1 "$REPS"); do
  echo "round $rep/$REPS" >&2
  for n in $MIXED_N; do
    for o in $MIXED_ORDER; do
      for i in $MIXED_IMPL; do
        echo "rep=$rep $("$bin" mixed "$i" "$o" "$n")" >>"$work/runs.txt"
      done
    done
  done
  for v in $VOCAB; do
    for i in $SAMPLER_IMPL; do
      for g in $SAMPLER_GRAN; do
        echo "rep=$rep $("$bin" sampler "$i" "$g" "$v")" >>"$work/runs.txt"
      done
    done
  done
done
echo "load_end	$(sysctl -n vm.loadavg)" >>"$work/env.txt"

# Code size of each hot function: the distance from its symbol to the next
# one in address order. Generic functions appear once per instantiation.
nm -n "$bin" | python3 -c '
import sys
rows = [l.split() for l in sys.stdin]
rows = [r for r in rows if len(r) == 3 and r[1] in "tT"]
for (a, _, n), (b, _, _) in zip(rows, rows[1:]):
    if "dyndispatch" in n and any(k in n for k in ("sum_", "run_", "apply_slice")):
        print(int(b, 16) - int(a, 16), n)
' >"$work/sizes.txt"

mkdir -p "$work/asm"
otool -tvV "$bin" >"$work/asm/all.s"
for f in sum_dyn sum_enum run_dyn_element run_generic_element; do
  awk -v f="$f" '
    $0 ~ ("^_.*dyndispatch[0-9]+" f "17h.*:$") { p = 1; print; next }
    p && /^_/ { exit }
    p { print }
  ' "$work/asm/all.s" >"$work/asm/$f.s"
done
echo "done: $work" >&2
