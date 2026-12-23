#!/bin/sh
# Print what an agent sees in a depth-1 clone next to a full clone: the
# commands and their output, as captured for the post.
#
#   sh scripts/agent-clone-strategies/demo.sh <work-dir>
#
# <work-dir> holds the mirrors setup.sh made.
set -u
W=$1
export GIT_CONFIG_GLOBAL="$W/gitconfig" GIT_CONFIG_NOSYSTEM=1
D="$W/demo"
rm -rf "$D" && mkdir -p "$D"
git clone -q --no-local --branch agent-base "file://$W/brew.git" "$D/full"
git clone -q --depth 1 --branch agent-base "file://$W/brew.git" "$D/depth1"
F=Library/Homebrew/dev-cmd/bump.rb
for c in full depth1; do
  echo "== $c clone =="
  cd "$D/$c" || exit 1
  echo "\$ git log --oneline -3"
  git log --oneline -3 | cut -c1-72
  echo "\$ git log --oneline -- $F | wc -l"
  git log --oneline -- "$F" | wc -l | tr -d ' '
  echo "\$ git blame -s $F | cut -c1-9 | sort -u | wc -l"
  git blame -s "$F" | cut -c1-9 | sort -u | wc -l | tr -d ' '
  echo "\$ git describe --tags"
  git describe --tags 2>&1
  echo
done
rm -rf "$D"
