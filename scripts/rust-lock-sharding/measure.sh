#!/usr/bin/env bash
# Reproduce the measurements of the post rust-rwlock-vs-sharded-cache-p99.
#
#   bash scripts/rust-lock-sharding/measure.sh <work-dir>      (about half an hour)
#
# Needs a Rust toolchain (the post used rustc 1.95.0 on an Apple M2 Pro); the
# crate has no dependencies and builds with --offline. Writes into <work-dir>:
#   env.txt       host, rustc, nice value, load average at start and end
#   runs.txt      one key=value line per run, REPS interleaved rounds: every
#                 cell runs once per round, so host load hits all locks alike;
#                 load= is the one-minute load average just before the run
#   samples.txt   top of `sample` for three closed-loop runs (macOS only)
# Then: python3 scripts/rust-lock-sharding/summarise.py <work-dir>
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
work="$(mkdir -p "$1" && cd "$1" && pwd)"
export CARGO_TARGET_DIR="$work/target"
REPS=${REPS:-21}
SECS=${SECS:-0.5}
PACED_SECS=${PACED_SECS:-5}
IMPLS="nolock rwlock mutex sharded-mutex sharded-rwlock"

cargo build --release --offline --manifest-path "$here/Cargo.toml" 2>&1 | tail -1
rm -f "$here/Cargo.lock"
bin="$CARGO_TARGET_DIR/release/locksharding"

{
  echo "date	$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "cpu	$(sysctl -n machdep.cpu.brand_string), $(sysctl -n hw.perflevel0.physicalcpu) performance + $(sysctl -n hw.perflevel1.physicalcpu) efficiency cores"
  echo "os	macOS $(sw_vers -productVersion)"
  echo "rustc	$(rustc --version)"
  echo "nice	$(ps -o nice= -p $$ | tr -d ' ')"
  echo "load_start	$(sysctl -n vm.loadavg)"
} >"$work/env.txt"

: >"$work/runs.txt"
read -r -a impls <<<"$IMPLS"
n=${#impls[@]}
for rep in $(seq 1 "$REPS"); do
  echo "round $rep/$REPS" >&2
  # Every condition runs all implementations back to back, so a ratio within one
  # round compares neighbours in time; the order rotates by one each round.
  each() {
    local cmd=$1 k
    shift
    for ((k = 0; k < n; k++)); do
      echo "rep=$rep load=$(sysctl -n vm.loadavg | awk '{print $2}') $("$bin" "$cmd" "${impls[(k + rep) % n]}" "$@")" >>"$work/runs.txt"
    done
  }
  # 1. The post's mix (1.8% upserts), every thread flat out.
  for t in 1 2 4 8 12 16; do each closed "$t" 0 uniform 18 "$SECS"; done
  # 2. The same at 12 threads without any upsert.
  each closed 12 0 uniform 0 "$SECS"
  # 3. Half of all operations on one tenant.
  each closed 12 0 hot 18 "$SECS"
  # 4. Other work between two lookups: 1, 10 and 100 microseconds.
  for think in 1000 10000 100000; do each closed 12 "$think" uniform 18 "$SECS"; done
  # 5. The load the post first described: 500 lookups and 9 upserts a second.
  each paced 12 500 9 "$PACED_SECS"
done

: >"$work/samples.txt"
for i in rwlock sharded-mutex sharded-rwlock; do
  for w in 0 18; do
    "$bin" closed "$i" 12 0 uniform "$w" 3 >/dev/null &
    pid=$!
    sleep 1
    sample "$pid" 2 -mayDie -file "$work/sample.tmp" >/dev/null 2>&1 || true
    wait "$pid"
    echo "== impl=$i threads=12 writes_per_1000=$w" >>"$work/samples.txt"
    sed -n '/Sort by top of stack/,/Binary Images/p' "$work/sample.tmp" | sed -n '2,8p' >>"$work/samples.txt"
  done
done
rm -f "$work/sample.tmp"
echo "load_end	$(sysctl -n vm.loadavg)" >>"$work/env.txt"
echo "done: $work" >&2
