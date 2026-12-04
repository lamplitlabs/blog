#!/usr/bin/env bash
# Reproduce the measurements of the "Rust HashMap hashers vs HashDoS" post.
#
#   bash scripts/rust-hashdos/measure.sh <work-dir>
#
# Needs a Rust toolchain (the post used rustc 1.95.0 on an Apple M2 Pro) and
# the four crates pinned in Cargo.toml in the local cargo cache: cargo runs
# with --offline, nothing is downloaded. Writes into <work-dir>:
#   env.txt       host, rustc, load average at start and end
#   runs.txt      one key=value line per run (benign, attack, json), REPS
#                 interleaved rounds: every cell runs once per round
#   keys.txt      the first 8 crafted keys: FxHash, its low 16 bits and 7-bit tag
#   *.sample.txt  /usr/bin/sample call graphs of `spin` (profile step)
# Then: python3 scripts/rust-hashdos/summarise.py <work-dir>
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
work="$(mkdir -p "$1" && cd "$1" && pwd)"
export CARGO_TARGET_DIR="$work/target"
REPS=${REPS:-5}
HASHERS="sip fx fxseed foldhash ahash"
ATTACK_N="1000 2000 5000 10000 20000 50000"
JSON_N="10000 50000 100000"

cargo build --release --offline --manifest-path "$here/Cargo.toml" 2>&1 | tail -1
bin="$work/hashdos"
cp "$CARGO_TARGET_DIR/release/hashdos" "$bin"

{
  echo "date	$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "cpu	$(sysctl -n machdep.cpu.brand_string)"
  echo "os	macOS $(sw_vers -productVersion)"
  echo "rustc	$(rustc --version)"
  echo "load_start	$(sysctl -n vm.loadavg)"
} >"$work/env.txt"

"$bin" keys 8 >"$work/keys.txt"
: >"$work/runs.txt"
for rep in $(seq 1 "$REPS"); do
  echo "round $rep/$REPS" >&2
  for h in $HASHERS; do
    for kind in u64 str; do
      echo "rep=$rep $("$bin" benign "$h" "$kind" 1000000)" >>"$work/runs.txt"
    done
    for n in $ATTACK_N; do
      for kind in random crafted; do
        echo "rep=$rep $("$bin" attack "$h" "$kind" "$n")" >>"$work/runs.txt"
      done
    done
    # fxseed has no Default BuildHasher, so serde cannot build it: skip json.
    if [[ $h != fxseed ]]; then
      for n in $JSON_N; do
        for kind in random crafted; do
          echo "rep=$rep $("$bin" json "$h" "$kind" "$n")" >>"$work/runs.txt"
        done
      done
    fi
  done
done
echo "load_end	$(sysctl -n vm.loadavg)" >>"$work/env.txt"

# Profile step: where does the time go when FxHash meets the crafted keys?
# /usr/bin/sample needs no root. fold_sample.py and flamegraph_svg.py come
# from the Rust profiling post (scripts/rust-profiling-logstat).
prof="$here/../rust-profiling-logstat"
for h in fx foldhash; do
  "$bin" spin "$h" 20000 6 >/dev/null &
  pid=$!
  sleep 0.5
  /usr/bin/sample "$pid" 4 1 -mayDie -file "$work/$h.sample.txt" >/dev/null 2>&1
  wait "$pid"
  python3 "$prof/fold_sample.py" "$work/$h.sample.txt" >"$work/$h.folded"
  FLAMEGRAPH_ROOT="hashdos::main" python3 "$prof/flamegraph_svg.py" "$work/$h.folded" "$work/$h.svg" \
    "hashdos spin $h: 20,000 crafted keys into a HashSet, /usr/bin/sample 4 s at 1 ms" 1400
done
echo "done: $work"
