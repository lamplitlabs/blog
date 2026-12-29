#!/usr/bin/env bash
# Reproduce the measurements of the post rust-parking-lot-vs-std-rwlock.
#
#   bash scripts/rust-parking-lot-rwlock/measure.sh [work-dir]      (about half an hour)
#
# Needs macOS, a Rust toolchain (the post used rustc 1.95.0 on an Apple M2 Pro)
# and parking_lot 0.12.5 with its dependencies in the local cargo registry: the
# build uses --offline. Without a work dir it uses a new temporary one and
# prints its name. Writes into the work dir:
#   env.txt       host, rustc, crate versions, nice value, load average
#   clock.txt     what the clock can resolve, five times, and the lock sizes
#   runs.txt      one key=value line per run, REPS rounds; load= is the
#                 one-minute load average just before the run
#   samples.txt   top of `sample` for four runs with 8 readers
# summarise.py turns them into scripts/data/rust-parking-lot-rwlock/.
#
# A round is written only when it is complete. Running the script again on the
# same work dir after an interruption goes on with the next round; env.txt then
# gets a "resumed" line.
#
# For a quick look: REPS=3 SECS=0.2 WRITE_SECS=0.3 bash .../measure.sh /tmp/w
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
if [ $# -ge 1 ]; then work="$(mkdir -p "$1" && cd "$1" && pwd)"; else work="$(mktemp -d)"; fi
export CARGO_TARGET_DIR="$work/target"
REPS=${REPS:-21}
SECS=${SECS:-0.5}
WRITE_SECS=${WRITE_SECS:-1}

cargo build --release --offline --manifest-path "$here/Cargo.toml" 2>&1 | tail -1
crates="$(awk -F'"' '/^name = "(parking_lot|parking_lot_core|lock_api)"/ {n=$2} /^version/ && n {printf "%s%s %s", s, n, $2; s=", "; n=""}' "$here/Cargo.lock")"
rm -f "$here/Cargo.lock"
bin="$CARGO_TARGET_DIR/release/rwlockbench"

if [ -s "$work/runs.txt" ]; then
  first=$(($(tail -1 "$work/runs.txt" | sed 's/^rep=\([0-9]*\) .*/\1/') + 1))
  echo "resumed	at round $first, $(date -u +%Y-%m-%dT%H:%M:%SZ)" >>"$work/env.txt"
else
  first=1
  {
    echo "date	$(date -u +%Y-%m-%dT%H:%M:%SZ)"
    echo "cpu	$(sysctl -n machdep.cpu.brand_string), $(sysctl -n hw.perflevel0.physicalcpu) performance + $(sysctl -n hw.perflevel1.physicalcpu) efficiency cores"
    echo "os	macOS $(sw_vers -productVersion)"
    echo "rustc	$(rustc --version)"
    echo "target	$(rustc -vV | awk '/^host/ {print $2}')"
    echo "crates	$crates"
    echo "nice	$(ps -o nice= -p $$ | tr -d ' ')"
    echo "seconds	$SECS per phase of a read run, $WRITE_SECS per phase of a write run"
    echo "load_start	$(sysctl -n vm.loadavg)"
  } >"$work/env.txt"

  for _ in 1 2 3 4 5; do "$bin" clock; done >"$work/clock.txt"
fi

for ((rep = first; rep <= REPS; rep++)); do
  : >"$work/round.tmp"
  echo "round $rep/$REPS" >&2
  # Every condition runs its locks back to back, so a ratio within one round
  # compares neighbours in time; the order rotates by one each round.
  each() {
    local cmd=$1 k n impls
    read -r -a impls <<<"$2"
    shift 2
    n=${#impls[@]}
    for ((k = 0; k < n; k++)); do
      echo "rep=$rep load=$(sysctl -n vm.loadavg | awk '{print $2}') $("$bin" "$cmd" "${impls[(k + rep) % n]}" "$@")" >>"$work/round.tmp"
    done
  }
  # 1. Readers only, flat out: an empty critical section, then one flag lookup.
  for w in bare flag; do
    for t in 1 2 4 8 16; do each read "none std parking_lot" "$t" "$w" 0 "$SECS"; done
  done
  # 2. Why they differ: the same loop on three ways to count readers.
  for t in 1 2 8; do each read "std parking_lot toy-cas-cas toy-cas-sub toy-backoff-sub" "$t" bare 0 "$SECS"; done
  # 3. Other work between two lookups: 1, 10 and 100 microseconds.
  for think in 1000 10000 100000; do each read "none std parking_lot" 8 flag "$think" "$SECS"; done
  # 4. A writer once a millisecond; 0 readers is the floor for its wait.
  for t in 0 1 2 4 8 16; do each write "std parking_lot" "$t" flag 1000 "$WRITE_SECS"; done
  cat "$work/round.tmp" >>"$work/runs.txt"
done
rm -f "$work/round.tmp"

# 5. Where the threads are: top of stack of every thread, 8 readers, with and
# without the writer. A thread asleep in the kernel shows up as a wait call.
: >"$work/samples.txt"
for c in "read %s 8 flag 0 2" "write %s 8 flag 1000 2"; do
  for i in std parking_lot; do
    # shellcheck disable=SC2059,SC2086
    "$bin" $(printf "$c" "$i") >/dev/null &
    pid=$!
    sleep 0.5
    sample "$pid" 1 -mayDie -file "$work/sample.tmp" >/dev/null 2>&1 || true
    wait "$pid"
    echo "== cmd=${c%% *} impl=$i threads=8" >>"$work/samples.txt"
    sed -n '/Sort by top of stack/,/Binary Images/p' "$work/sample.tmp" | sed -n '2,9p' >>"$work/samples.txt"
  done
done
rm -f "$work/sample.tmp"
echo "load_end	$(sysctl -n vm.loadavg)" >>"$work/env.txt"
echo "done: $work" >&2
