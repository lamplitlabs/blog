#!/usr/bin/env bash
# Reproduce the measurements of the "Go generics and GC shapes" post.
#
#   bash scripts/go-generics-shapes/measure.sh <work-dir>
#
# Needs: macOS (/usr/bin/time -l reports instructions retired and cycles
# elapsed), a Go toolchain (the post used go1.27.4 on an M2 Pro), python3 for
# summarise.py. Nothing is downloaded: gshape uses the standard library only.
# Writes into <work-dir>:
#   bin/gshape          the benchmark binary (go build -trimpath)
#   machine.txt         CPU, core counts, go version
#   inline.txt          go build -gcflags=-m=2 lines about the generic helpers
#   asm-*.txt           go tool objdump of the loops the post shows
#   shapes.txt          every generic instantiation in the binary (go tool nm)
#   runs.tsv            REPS interleaved runs of every cell: wall, counters
#   profiles/*.pprof    CPU profiles of gen-method vs gen-func (scan)
# Cells run one per process, in a shuffled order inside each rep, so slow
# periods of a loaded host spread over all cells instead of hitting one.
set -euo pipefail
work="$(mkdir -p "$1" && cd "$1" && pwd)"
here="$(cd "$(dirname "$0")" && pwd)"
REPS=${REPS:-7}
SCAN_N=${SCAN_N:-4096}          # 64 KiB of records: fits the P-core L1d
SCAN_PASSES=${SCAN_PASSES:-50000}
SORT_BIG_N=${SORT_BIG_N:-100000}
SORT_BIG_ROUNDS=${SORT_BIG_ROUNDS:-30}
SORT_SMALL_N=${SORT_SMALL_N:-1000}
SORT_SMALL_ROUNDS=${SORT_SMALL_ROUNDS:-5000}
SCANS="none concrete gen-method gen-func gen-func-noinl gen-lessof gen-key iface concrete-ptr gen-method-ptr gen-func-ptr concrete-u64 ordered-u64"
SORTS="none sort-interface sort-slice slices-func slices-func-ptr slices-u64"

mkdir -p "$work/bin" "$work/profiles"
src="$here/gshape"
(cd "$src" && go build -trimpath -o "$work/bin/gshape" .)
bin="$work/bin/gshape"
{
  echo "go=$(go version)"
  echo "os=$(sw_vers -productVersion 2>/dev/null || uname -r)"
  for k in machdep.cpu.brand_string hw.ncpu hw.perflevel0.physicalcpu hw.perflevel1.physicalcpu \
    hw.perflevel0.l1dcachesize hw.perflevel0.l2cachesize; do
    echo "$k=$(sysctl -n "$k" 2>/dev/null || echo '?')"
  done
} >"$work/machine.txt"

# What the compiler decided: inlining of the generic helpers and their shapes.
(cd "$src" && go build -gcflags=-m=2 -o /dev/null . 2>&1) |
  grep -E 'rec\.(Max|LessOf)|runScan\.func' | grep -v -E 'escape|leak|from |does not' | sed "s#$src/##" >"$work/inline.txt" || true
go tool nm "$bin" | grep -E 'example.com/gshape/rec\.(Max[A-Za-z]*|LessOf)\[' | sed -E 's/^ *[0-9a-f]+ +[A-Za-z] +//' | sort -u >"$work/shapes.txt"
go tool objdump -s 'rec\.MaxBy\[go\.shape\.struct' "$bin" >"$work/asm-maxby-shape.txt"
go tool objdump -s 'rec\.MaxFuncNoInline\[go\.shape\.struct' "$bin" >"$work/asm-maxfunc-noinline.txt"
go tool objdump -s 'main\.runScan$' "$bin" >"$work/asm-runscan.txt"

cells="$work/cells.tsv"
: >"$cells"
for v in $SCANS; do printf 'scan\t%s\t%s\t%s\n' "$v" "$SCAN_N" "$SCAN_PASSES" >>"$cells"; done
for v in $SORTS; do
  printf 'sort\t%s\t%s\t%s\n' "$v" "$SORT_BIG_N" "$SORT_BIG_ROUNDS" >>"$cells"
  printf 'sort\t%s\t%s\t%s\n' "$v" "$SORT_SMALL_N" "$SORT_SMALL_ROUNDS" >>"$cells"
done

measure() { # measure <kind> <variant> <n> <reps>
  local out
  out="$( { /usr/bin/time -l "$bin" "$1" "$2" "$3" "$4"; } 2>&1 )"
  awk '
    /checksum=/ { for (i = 1; i <= NF; i++) { split($i, kv, "="); f[kv[1]] = kv[2] } }
    / real / { real = $1; user = $3 }
    /instructions retired/ { ins = $1 }
    /cycles elapsed/ { cyc = $1 }
    /maximum resident set size/ { rss = $1 }
    END { printf "%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n", f["elapsed_ns"], f["ns_per_op"], real, user, ins, cyc, rss, f["checksum"] }
  ' <<<"$out"
}

printf 'rep\tkind\tvariant\tn\treps\telapsed_ns\tns_per_op\treal_s\tuser_s\tinstructions\tcycles\tmaxrss\tchecksum\tloadavg1\n' >"$work/runs.tsv"
for rep in $(seq 1 "$REPS"); do
  awk -v seed="$rep" 'BEGIN { srand(seed) } { print rand() "\t" $0 }' "$cells" | sort -k1,1 | cut -f2- |
    while IFS=$'\t' read -r kind v n r; do
      load="$(sysctl -n vm.loadavg | awk '{print $2}')"
      printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$rep" "$kind" "$v" "$n" "$r" "$(measure "$kind" "$v" "$n" "$r")" "$load" >>"$work/runs.tsv"
    done
  echo "rep $rep done: $(wc -l <"$work/runs.tsv") rows"
done

# CPU profiles for the pprof screenshots: the same scan, method vs func value.
"$bin" scan gen-method "$SCAN_N" "$SCAN_PASSES" "$work/profiles/scan-gen-method.pprof" >/dev/null
"$bin" scan gen-func "$SCAN_N" "$SCAN_PASSES" "$work/profiles/scan-gen-func.pprof" >/dev/null
"$bin" sort sort-slice "$SORT_BIG_N" "$SORT_BIG_ROUNDS" "$work/profiles/sort-slice.pprof" >/dev/null
"$bin" sort slices-func "$SORT_BIG_N" "$SORT_BIG_ROUNDS" "$work/profiles/sort-slices-func.pprof" >/dev/null
echo "done: $work/runs.tsv"
