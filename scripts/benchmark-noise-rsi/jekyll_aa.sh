#!/bin/sh
# A/A timing of this blog's own check: build the same tree N times in a row.
# Usage: sh scripts/benchmark-noise-rsi/jekyll_aa.sh N > jekyll-aa.tsv
# Prints: run<TAB>wall_seconds. Builds into a scratch dir so _site is untouched.
set -eu
n=${1:-12}
dest=$(mktemp -d)
i=1
while [ "$i" -le "$n" ]; do
  t0=$(date +%s.%N)
  mise exec ruby@3.3.5 -- bundle exec jekyll build -q -d "$dest" >/dev/null 2>&1
  t1=$(date +%s.%N)
  printf '%d\t%s\n' "$i" "$(echo "$t1 - $t0" | bc)"
  i=$((i + 1))
done
rm -rf "$dest"
