#!/bin/sh
# Make the two source mirrors measure.py clones from.
#
#   sh scripts/agent-clone-strategies/setup.sh <work-dir> <blog-repo> <brew-repo>
#
# <blog-repo> is a clone of github.com/lamplitlabs/blog, <brew-repo> a clone of
# github.com/Homebrew/brew (a Homebrew install's /opt/homebrew is one). Each is
# copied into <work-dir>/<name>.git as a bare repository with --no-local, so the
# mirror has its own packs, and gets:
#   - main as HEAD,
#   - agent-base = main~10, the commit an "agent job" starts from (main then
#     moves on by 10 merges, which the job has to sync with),
#   - uploadpack.allowFilter, so partial clones (--filter) work over file://.
set -eu
W=$1
BLOG=$2
BREW=$3
mkdir -p "$W"
for pair in "blog:$BLOG" "brew:$BREW"; do
  name=${pair%%:*}
  src=${pair#*:}
  dst="$W/$name.git"
  rm -rf "$dst"
  git clone -q --bare --no-local "$src" "$dst"
  git -C "$dst" config uploadpack.allowFilter true
  git -C "$dst" config uploadpack.allowAnySHA1InWant true
  git -C "$dst" symbolic-ref HEAD refs/heads/main
  git -C "$dst" branch -f agent-base "$(git -C "$dst" rev-parse main~10)"
  echo "$name main=$(git -C "$dst" rev-parse main) agent-base=$(git -C "$dst" rev-parse agent-base) commits=$(git -C "$dst" rev-list --count main)"
done
