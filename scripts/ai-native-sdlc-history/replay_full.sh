#!/usr/bin/env bash
# Run each merged main's OWN tools/test.sh (pre-build gates, jekyll build, post-build
# gates, html-proofer) on the tree main had right after that merge.
# Today's Gemfile and Gemfile.lock are copied in so the gems installed now are used.
# Output: one TSV line per merge: merge_sha exit_code seconds first_error_line
# Usage: mise exec ruby@3.3.5 -- bash scripts/ai-native-sdlc-history/replay_full.sh <scratch-dir> > full.tsv
set -u
scratch="${1:?scratch dir}"
mkdir -p "$scratch"
root="$(git rev-parse --show-toplevel)"
git -C "$root" log --first-parent --merges --format='%H' "${GATES_REV:-HEAD}" | while read -r merge; do
  dir="$scratch/tree"
  rm -rf "$dir" && mkdir -p "$dir"
  git -C "$root" archive "$merge" | tar -x -C "$dir"
  cp "$root/Gemfile" "$root/Gemfile.lock" "$dir/"
  s=$(python3 -c 'import time;print(time.time())')
  (cd "$dir" && bash tools/test.sh >"$scratch/out.txt" 2>&1)
  rc=$?
  e=$(python3 -c 'import time;print(time.time())')
  err="$(sed 's/\x1b\[[0-9;]*m//g' "$scratch/out.txt" | grep -m1 -iE '^(error|ERROR)|htmlproofer.*fail|failures' | tr '\t' ' ' | cut -c1-200)"
  printf '%s\t%s\t%.1f\t%s\n' "$merge" "$rc" "$(python3 -c "print($e-$s)")" "$err"
done
rm -rf "$scratch/tree" "$scratch/out.txt"
