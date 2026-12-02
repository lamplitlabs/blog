#!/usr/bin/env bash
# Reproduce the measurements of the "Go false sharing on Apple silicon" post.
#
#   bash scripts/go-false-sharing/measure.sh <work-dir>
#
# Needs: macOS (/usr/bin/time -l reports instructions retired and cycles
# elapsed), a Go toolchain (the post used go1.27.4 on an M2 Pro), python3 for
# summarise.py. Nothing is downloaded: fsharing uses the standard library only.
# Writes into <work-dir>:
#   bin/fsharing        the benchmark binary (go build -trimpath)
#   layout.txt          struct sizes and field offsets the binary reports
#   machine.txt         sysctl cache line size, core counts, go version
#   runs.tsv            REPS interleaved runs of every cell: wall, counters
#   profiles/*.pprof    CPU profiles of packed vs pad128 (hash, 8 workers)
# Cells run one per process, in a shuffled order inside each rep, so slow
# periods of a loaded host spread over all cells instead of hitting one.
set -euo pipefail
work="$(mkdir -p "$1" && cd "$1" && pwd)"
here="$(cd "$(dirname "$0")" && pwd)"
REPS=${REPS:-5}
TIGHT_OPS=${TIGHT_OPS:-5000000}   # per worker
HASH_OPS=${HASH_OPS:-2000000}     # per worker
RING_ITEMS=${RING_ITEMS:-20000000}
LAYOUTS="shared packed packed-plain pad128-plain pad64 pad128 local"

mkdir -p "$work/bin" "$work/profiles"
(cd "$here/fsharing" && go build -trimpath -o "$work/bin/fsharing" .)
bin="$work/bin/fsharing"
"$bin" layout >"$work/layout.txt"
{
  echo "go=$(go version)"
  echo "os=$(sw_vers -productVersion 2>/dev/null || uname -r)"
  for k in machdep.cpu.brand_string hw.cachelinesize hw.ncpu hw.perflevel0.physicalcpu hw.perflevel1.physicalcpu \
    hw.perflevel0.l1dcachesize hw.perflevel0.l2cachesize hw.perflevel0.cpusperl2; do
    echo "$k=$(sysctl -n "$k" 2>/dev/null || echo '?')"
  done
} >"$work/machine.txt"

# Cell list: kind, layout/variant, workers, work, ops.
cells="$work/cells.tsv"
: >"$cells"
for w in 1 2 4 8; do
  for l in $LAYOUTS; do printf 'counters\t%s\t%s\ttight\t%s\n' "$l" "$w" "$TIGHT_OPS" >>"$cells"; done
done
for l in $LAYOUTS; do printf 'counters\t%s\t8\thash\t%s\n' "$l" "$HASH_OPS" >>"$cells"; done
for v in packed padded cached; do printf 'ring\t%s\t2\tspsc\t%s\n' "$v" "$RING_ITEMS" >>"$cells"; done

measure() { # measure <kind> <layout> <workers> <work> <ops>
  local out
  if [ "$1" = ring ]; then
    out="$( { /usr/bin/time -l "$bin" ring "$2" "$5"; } 2>&1 )"
  else
    out="$( { /usr/bin/time -l "$bin" counters "$2" "$3" "$4" "$5"; } 2>&1 )"
  fi
  awk '
    /checksum=/ { for (i = 1; i <= NF; i++) { split($i, kv, "="); f[kv[1]] = kv[2] } }
    / real / { real = $1; user = $3 }
    /instructions retired/ { ins = $1 }
    /cycles elapsed/ { cyc = $1 }
    END { printf "%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n", f["wall_ns"], f["ns_per_op"], f["base_mod128"], real, user, ins, cyc, f["checksum"] }
  ' <<<"$out"
}

printf 'rep\tkind\tlayout\tworkers\twork\tops\twall_ns\tns_per_op\tbase_mod128\treal_s\tuser_s\tinstructions\tcycles\tchecksum\tloadavg1\n' >"$work/runs.tsv"
for rep in $(seq 1 "$REPS"); do
  # Shuffle the cell order with a seeded awk RNG (reproducible per rep).
  awk -v seed="$rep" 'BEGIN { srand(seed) } { print rand() "\t" $0 }' "$cells" | sort -k1,1 | cut -f2- |
    while IFS=$'\t' read -r kind l w wk ops; do
      load="$(sysctl -n vm.loadavg | awk '{print $2}')"
      printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$rep" "$kind" "$l" "$w" "$wk" "$ops" "$(measure "$kind" "$l" "$w" "$wk" "$ops")" "$load" >>"$work/runs.tsv"
    done
  echo "rep $rep done: $(wc -l <"$work/runs.tsv") rows"
done

# CPU profiles for the pprof screenshots: the same cell, packed vs padded.
"$bin" counters packed 8 hash "$HASH_OPS" "$work/profiles/hash-packed.pprof" >/dev/null
"$bin" counters pad128 8 hash "$HASH_OPS" "$work/profiles/hash-pad128.pprof" >/dev/null
echo "done: $work/runs.tsv"
