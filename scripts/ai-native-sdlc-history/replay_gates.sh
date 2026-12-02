#!/usr/bin/env bash
# Replay the pre-build gates of tools/test.sh (as they stand at GATES_REV, default HEAD)
# against the tip of every pull request merged into main, one check at a time.
# Output: one TSV line per (PR tip, check): merge_sha tip_sha check exit_code seconds
# REPLAY_ON=merge checks main right after each merge instead of the PR tip.
# Usage: bash scripts/ai-native-sdlc-history/replay_gates.sh <scratch-dir> > gates.tsv
set -u
scratch="${1:?scratch dir}"
gates_rev="${GATES_REV:-HEAD}"
mkdir -p "$scratch"
root="$(git rev-parse --show-toplevel)"
fns="$scratch/fns.sh"
git -C "$root" show "$gates_rev:tools/test.sh" | sed '$d' > "$fns"
checks="$(grep -A 30 '^main() {' "$fns" | sed -n '/collect_posts/,/check_old_product_name/p' | grep -E '^ *(check|report)_' | tr -d ' ')"
git -C "$root" log --first-parent --merges --format='%H %P' "$gates_rev" | while read -r merge p1 tip; do
  dir="$scratch/tree"
  rm -rf "$dir" && mkdir -p "$dir"
  tree_rev="$tip"; [ "${REPLAY_ON:-tip}" = merge ] && tree_rev="$merge"
  git -C "$root" archive "$tree_rev" | tar -x -C "$dir"
  for c in $checks; do
    s=$(python3 -c 'import time;print(time.time())')
    (cd "$dir" && bash -c "source '$fns'; collect_posts; $c" >/dev/null 2>"$scratch/err.txt")
    rc=$?
    e=$(python3 -c 'import time;print(time.time())')
    printf '%s\t%s\t%s\t%s\t%.2f\n' "$merge" "$tip" "$c" "$rc" "$(python3 -c "print($e-$s)")"
  done
done
rm -rf "$scratch/tree"
