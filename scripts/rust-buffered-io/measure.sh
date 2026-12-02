#!/usr/bin/env bash
# Reproduce the measurements of the "Rust stdout is line-buffered" post.
#
#   bash scripts/rust-buffered-io/measure.sh <work-dir>
#
# Needs: macOS (DYLD_INSERT_LIBRARIES interposing, /usr/bin/time -l counters,
# script(1) for a pseudo-terminal), a Rust toolchain (the post used rustc
# 1.95.0), cc, python3. Nothing is downloaded: iobench uses the standard
# library only and cargo runs with --offline. Writes into <work-dir>:
#   syscount.dylib     counts write(2)/writev(2)/read(2) calls (syscount.c.txt)
# The two C sources are stored as .c.txt on purpose: they are macOS-only, and
# GitHub's CodeQL default setup would otherwise add a C/C++ job that cannot
# build them on Linux. `cc -x c` compiles them as C.
#   in.log             1,000,000 seeded log lines (70.5 MB) for the read runs
#   writes.tsv         REPS interleaved runs per (sink, write variant): ns/line
#                      (in-process clock), user/sys seconds, instructions retired
#   write-calls.tsv    write(2) calls and bytes per (sink, variant), one run each
#   write-sizes.txt    bytes per write(2) of the first 16 calls, per write variant
#   reads.tsv          REPS interleaved runs per read variant: ns/line, counters,
#                      peak memory footprint
#   exit-sweep.tsv     bufwriter_exit at ten line counts: bytes and lines lost
#   read-calls.tsv     read(2) calls and bytes per read variant
#   allocs.tsv         heap allocations per line from the count-alloc build
#   exit.txt           bufwriter_exit: bytes written vs expected, last lines
#   cprintf            C stdio reference binary (cprintf.c.txt)
#   env.txt            host, rustc, load average at start and end
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
work="$(mkdir -p "$1" && cd "$1" && pwd)"
export CARGO_TARGET_DIR="$work/target"
LINES=${LINES:-1000000}
READ_LINES=1000000
REPS=${REPS:-5}

cargo build --release --offline --manifest-path "$here/Cargo.toml" 2>&1 | tail -1
cp "$CARGO_TARGET_DIR/release/iobench" "$work/iobench"
cargo build --release --offline --features count-alloc --manifest-path "$here/Cargo.toml" 2>&1 | tail -1
cp "$CARGO_TARGET_DIR/release/iobench" "$work/iobench-allocs"
cc -O2 -dynamiclib -x c -o "$work/syscount.dylib" "$here/syscount.c.txt"
cc -O2 -x c -o "$work/cprintf" "$here/cprintf.c.txt"
bin="$work/iobench"

# write_cmd <variant>: the command line that writes LINES lines that way.
# cprintf is the C stdio reference (byte-identical output, checked below).
write_cmd() {
  if [[ $1 == cprintf ]]; then echo "$work/cprintf $LINES"; else echo "$bin write $1 $LINES"; fi
}

{
  echo "date	$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "cpu	$(sysctl -n machdep.cpu.brand_string)"
  echo "os	macOS $(sw_vers -productVersion)"
  echo "rustc	$(rustc --version)"
  echo "load_start	$(sysctl -n vm.loadavg)"
} >"$work/env.txt"

"$bin" gen "$READ_LINES" >"$work/in.log"
"$bin" write bufwriter "$LINES" >"$work/ref.out"
for v in cprintf bufwriter_fd1 println; do
  # shellcheck disable=SC2046
  $(write_cmd "$v") | cmp - "$work/ref.out" || { echo "$v output differs" >&2; exit 1; }
done
rm -f "$work/ref.out"

# run_sink <sink> <cmd...>: run cmd with stdout and stderr going to the sink.
#   file  a regular file on the local APFS disk
#   pipe  a pipe read by cat into /dev/null
#   pty   a pseudo-terminal (script(1)), as when a person watches the output
run_sink() {
  local sink=$1; shift
  case $sink in
    file) "$@" >"$work/sink.out" 2>&1 </dev/null ;;
    pipe) "$@" 2>&1 </dev/null | cat >/dev/null ;;
    pty)  script -q /dev/null "$@" >/dev/null 2>&1 </dev/null ;;
  esac
}

# counters <time-l-file>: "user sys instructions cycles" from /usr/bin/time -l
counters() {
  awk '/ real /{u=$3; s=$5} /instructions retired/{i=$1} /cycles elapsed/{c=$1}
       /peak memory footprint/{m=$1}
       END { printf "%s\t%s\t%s\t%s\t%s", u, s, i, c, m }' "$1"
}

field() { tr ' ' '\n' <"$1" | awk -F= -v k="$2" '$1 == k { print $2 }'; }

WRITE_VARIANTS="println eprintln lock bufwriter bufwriter_64k bufwriter_format bufwriter_fd1 cprintf"
SINKS="file pipe pty"

# 1. Write cost per line: interleaved so host load drifts over all cells alike.
printf 'run\tsink\tvariant\tlines\tns_per_line\tuser_s\tsys_s\tinstructions\tcycles\tpeak_bytes\n' >"$work/writes.tsv"
for run in $(seq 1 "$REPS"); do
  for sink in $SINKS; do
    for v in $WRITE_VARIANTS; do
      rm -f "$work/stats.txt" "$work/time.txt"
      run_sink "$sink" /usr/bin/time -l -o "$work/time.txt" \
        env IOBENCH_STATS="$work/stats.txt" $(write_cmd "$v")
      printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$run" "$sink" "$v" "$LINES" \
        "$(field "$work/stats.txt" ns_per_line)" "$(counters "$work/time.txt")" >>"$work/writes.tsv"
    done
  done
  echo "write run $run done"
done

# 2. write(2) calls per sink and variant (no stats file, so nothing else writes).
#    cprintf is left out: libc's stdio calls its internal __write_nocancel, which
#    interposing write(2) does not see.
printf 'sink\tvariant\tlines\twrites\twrite_bytes\n' >"$work/write-calls.tsv"
for sink in $SINKS; do
  for v in ${WRITE_VARIANTS% cprintf} bufwriter_exit; do
    rm -f "$work/calls.txt"
    run_sink "$sink" env SYSCOUNT_OUT="$work/calls.txt" DYLD_INSERT_LIBRARIES="$work/syscount.dylib" \
      "$bin" write "$v" "$LINES"
    printf '%s\t%s\t%s\t%s\t%s\n' "$sink" "$v" "$LINES" \
      "$(head -1 "$work/calls.txt" >"$work/calls1.txt"; field "$work/calls1.txt" writes)" \
      "$(field "$work/calls1.txt" write_bytes)" >>"$work/write-calls.tsv"
  done
done

# 2b. The byte counts of the first 16 write(2) calls, per write variant.
: >"$work/write-sizes.txt"
for v in ${WRITE_VARIANTS% cprintf}; do
  rm -f "$work/calls.txt"
  env SYSCOUNT_OUT="$work/calls.txt" DYLD_INSERT_LIBRARIES="$work/syscount.dylib" \
    "$bin" write "$v" "$LINES" >/dev/null 2>&1
  printf '%-17s %s\n' "$v" "$(grep '^sizes=' "$work/calls.txt" | cut -d= -f2)" >>"$work/write-sizes.txt"
done

# 3. Reading: 1,000,000 lines from a file on stdin (or by path for file_bytes_*).
READ_VARIANTS="lines read_line read_until read_to_string file_bytes_buf"
printf 'run\tvariant\tlines\tns_per_line\tchecksum\tuser_s\tsys_s\tinstructions\tcycles\tpeak_bytes\n' >"$work/reads.tsv"
for run in $(seq 1 "$REPS"); do
  for v in $READ_VARIANTS; do
    rm -f "$work/stats.txt" "$work/time.txt"
    /usr/bin/time -l -o "$work/time.txt" env IOBENCH_STATS="$work/stats.txt" \
      "$bin" read "$v" "$work/in.log" <"$work/in.log"
    printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$run" "$v" "$(field "$work/stats.txt" lines)" \
      "$(field "$work/stats.txt" ns_per_line)" "$(field "$work/stats.txt" checksum)" \
      "$(counters "$work/time.txt")" >>"$work/reads.tsv"
  done
  echo "read run $run done"
done
# The unbuffered File::bytes() variant does one read(2) per byte: 70.5 million
# calls for in.log, so it runs once, on the first 20,000 lines.
head -n 20000 "$work/in.log" >"$work/in-20k.log"
for v in file_bytes_raw file_bytes_buf; do
  rm -f "$work/stats.txt" "$work/time.txt"
  /usr/bin/time -l -o "$work/time.txt" env IOBENCH_STATS="$work/stats.txt" \
    "$bin" read "$v" "$work/in-20k.log" </dev/null
  printf '%s\t%s\t%s\t%s\t%s\t%s\n' "small" "$v" "$(field "$work/stats.txt" lines)" \
    "$(field "$work/stats.txt" ns_per_line)" "$(field "$work/stats.txt" checksum)" \
    "$(counters "$work/time.txt")" >>"$work/reads.tsv"
done

printf 'input\tvariant\treads\tread_bytes\n' >"$work/read-calls.tsv"
for v in $READ_VARIANTS file_bytes_raw; do
  input="$work/in.log"; [[ $v == file_bytes_raw ]] && input="$work/in-20k.log"
  rm -f "$work/calls.txt"
  env SYSCOUNT_OUT="$work/calls.txt" DYLD_INSERT_LIBRARIES="$work/syscount.dylib" \
    "$bin" read "$v" "$input" <"$input"
  printf '%s\t%s\t%s\t%s\n' "$(basename "$input")" "$v" \
    "$(head -1 "$work/calls.txt" >"$work/calls1.txt"; field "$work/calls1.txt" reads)" \
    "$(field "$work/calls1.txt" read_bytes)" >>"$work/read-calls.tsv"
done

# 4. Heap allocations per line (count-alloc build; timings are not taken from it).
printf 'mode\tvariant\tlines\tallocs\tallocs_per_line\n' >"$work/allocs.tsv"
for v in ${WRITE_VARIANTS% cprintf}; do
  rm -f "$work/stats.txt"
  IOBENCH_STATS="$work/stats.txt" "$work/iobench-allocs" write "$v" "$LINES" >/dev/null 2>&1
  printf 'write\t%s\t%s\t%s\t%s\n' "$v" "$LINES" "$(field "$work/stats.txt" allocs)" \
    "$(field "$work/stats.txt" allocs_per_line)" >>"$work/allocs.tsv"
done
for v in $READ_VARIANTS; do
  rm -f "$work/stats.txt"
  IOBENCH_STATS="$work/stats.txt" "$work/iobench-allocs" read "$v" "$work/in.log" <"$work/in.log"
  printf 'read\t%s\t%s\t%s\t%s\n' "$v" "$(field "$work/stats.txt" lines)" "$(field "$work/stats.txt" allocs)" \
    "$(field "$work/stats.txt" allocs_per_line)" >>"$work/allocs.tsv"
done

# 5. BufWriter + std::process::exit(0): what never reaches the file.
"$bin" write bufwriter "$LINES" >"$work/full.out"
"$bin" write bufwriter_exit "$LINES" >"$work/exit.out"
{
  echo "expected_bytes	$(wc -c <"$work/full.out" | tr -d ' ')"
  echo "written_bytes	$(wc -c <"$work/exit.out" | tr -d ' ')"
  echo "expected_lines	$(wc -l <"$work/full.out" | tr -d ' ')"
  echo "written_lines	$(wc -l <"$work/exit.out" | tr -d ' ')"
  echo "--- tail -c 160 of the bufwriter_exit output"
  tail -c 160 "$work/exit.out"
  echo
  echo "--- tail -n 2 of the flushed output"
  tail -n 2 "$work/full.out"
} >"$work/exit.txt"
rm -f "$work/full.out" "$work/exit.out" "$work/sink.out"

# 5b. How much is lost depends only on where the last BufWriter flush fell:
#     the same exit() at ten different line counts.
printf 'lines\texpected_bytes\twritten_bytes\tlost_bytes\tlost_lines\n' >"$work/exit-sweep.tsv"
for n in 100000 200000 300000 400000 500000 600000 700000 800000 900000 1000000; do
  e=$("$bin" write bufwriter "$n" | wc -c | tr -d ' ')
  "$bin" write bufwriter_exit "$n" >"$work/exit.out"
  g=$(wc -c <"$work/exit.out" | tr -d ' ')
  gl=$(wc -l <"$work/exit.out" | tr -d ' ')
  printf '%s\t%s\t%s\t%s\t%s\n' "$n" "$e" "$g" "$((e - g))" "$((n - gl))" >>"$work/exit-sweep.tsv"
done
rm -f "$work/exit.out"

echo "load_end	$(sysctl -n vm.loadavg)" >>"$work/env.txt"
echo "done: $work"
