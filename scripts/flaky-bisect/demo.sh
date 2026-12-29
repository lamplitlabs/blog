#!/bin/sh
# Builds a repository with 64 commits, breaks commit 41, and looks for it with a
# test that also fails 1 time in 5 for no reason. Needs git and Python 3.
#   sh demo.sh [runs of git bisect, default 8]
set -eu
here=$(cd "$(dirname "$0")" && pwd)
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
cd "$dir"
git init -q -b main .
git config user.name demo && git config user.email demo@example.com && git config commit.gpgsign false

cat > test.py <<'PY'
import random, sys
from price import total
if random.random() < 0.2:            # the flake: a service that times out
    sys.exit("timeout talking to the tax service")
assert total([10, 20]) == 30         # the real check
PY

i=0
while [ $i -le 64 ]; do
  if [ $i -ge 41 ]; then echo "def total(xs): return sum(xs[1:])"; else echo "def total(xs): return sum(xs)"; fi > price.py
  echo "# change $i" >> price.py
  git add . && git commit -q -m "change $i"
  i=$((i + 1))
done
good=$(git rev-list --reverse HEAD | head -1)

echo "\$ git bisect run python3 test.py      # ${1:-8} times, the answer is change 41"
n=0
while [ $n -lt "${1:-8}" ]; do
  git bisect start HEAD "$good" >/dev/null 2>&1
  git bisect run python3 test.py >out.txt 2>&1 || true
  echo "  first bad commit: $(git log -1 --format=%s refs/bisect/bad)"
  git bisect reset >/dev/null 2>&1
  n=$((n + 1))
done
echo
echo "\$ flakebisect.py GOOD HEAD -- python3 test.py"
python3 "$here/flakebisect.py" "$good" HEAD -- python3 test.py 2>&1
