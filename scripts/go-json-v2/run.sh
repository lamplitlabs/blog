#!/usr/bin/env bash
# Go 1.27 encoding/json on the v2 engine, measured.
#
#   bash scripts/go-json-v2/run.sh <work-dir> [count]
#
# Needs Go >= 1.27 (encoding/json/v2 on by default) and unzstd. Writes into
# <work-dir>: corpus/ (Go's seven benchmark corpora, decompressed),
# probe-legacy.jsonl and probe-new.jsonl (behaviour of 24 payloads), bench.txt
# (the v1 API under both builds and the v2 API, <count> rounds, default 10,
# the two test binaries alternating so host load hits both alike) and
# sizes.txt and optcost.txt. summarise.py turns them into scripts/data/go-json-v2.json.
# About 10 minutes on an M2 Pro with count=10.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
work="$(mkdir -p "$1" && cd "$1" && pwd)"
count="${2:-10}"
cd "$here"
go version | tee "$work/go-version.txt"

mkdir -p "$work/corpus"
for f in "$(go env GOROOT)"/src/encoding/json/internal/jsontest/_embed/*.json.zst; do
  unzstd -q -f -o "$work/corpus/$(basename "$f" .zst)" "$f"
done

# Behaviour: legacy v1 code vs the 1.27 build (v1 API, v2 API, options).
GOEXPERIMENT=nojsonv2 go run ./probe >"$work/probe-legacy.jsonl"
go run ./probe >"$work/probe-new.jsonl"

# Binary size of a program that uses only the v1 API, both ways
# (stat -f is BSD/macOS; on Linux use stat -c '%s %n').
GOEXPERIMENT=nojsonv2 go build -trimpath -o "$work/size-legacy" ./sizeprobe
go build -trimpath -o "$work/size-new" ./sizeprobe
GOEXPERIMENT=nojsonv2 go build -trimpath -ldflags=-s -o "$work/size-legacy-stripped" ./sizeprobe
go build -trimpath -ldflags=-s -o "$work/size-new-stripped" ./sizeprobe
(cd "$work" && stat -f '%z %N' size-legacy size-new size-legacy-stripped size-new-stripped) >"$work/sizes.txt"

# Speed: compile both test binaries once, then alternate them.
GOEXPERIMENT=nojsonv2 go test -c -o "$work/bench-legacy.test" ./bench
go test -c -o "$work/bench-new.test" ./bench
: >"$work/bench.txt"
for i in $(seq 1 "$count"); do
  for b in legacy new; do
    echo "# round $i build $b" >>"$work/bench.txt"
    JSONV2_CORPUS="$work/corpus" "$work/bench-$b.test" -test.run '^$' \
      -test.bench . -test.benchtime 300ms -test.count 1 | sed "s/^Benchmark/$b:Benchmark/" >>"$work/bench.txt"
  done
  echo "round $i/$count done"
done

# Which v1 option costs time: DefaultOptionsV1 minus one option (3 corpora).
: >"$work/optcost.txt"
for i in $(seq 1 5); do
  JSONV2_OPTCOST=1 JSONV2_CORPUS="$work/corpus" "$work/bench-new.test" -test.run '^$' \
    -test.bench OptionCost -test.benchtime 300ms -test.count 1 >>"$work/optcost.txt"
done
echo "optcost done"
