#!/usr/bin/env bash
# Replay one Rust race trial verbosely and print what cargo says about clone B.
#   bash scripts/agent-build-cache/race_demo.sh <work-dir>
# Clone B is copied and gets a broken score function first; clone A, copied
# earlier, then builds into the same CARGO_TARGET_DIR; then B runs its tests.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
work="$(mkdir -p "$1" && cd "$1" && pwd)"
rm -rf "$work/clone-a" "$work/clone-b" "$work/shared-target"
export CARGO_TARGET_DIR="$work/shared-target"
copy() { mkdir -p "$2" && (cd "$here/rustsvc" && tar cf - --exclude target .) | (cd "$2" && tar xmf -); }
copy "$here/rustsvc" "$work/clone-a"
sed -i '' 's/CLONE_TAG: &str = "base"/CLONE_TAG: \&str = "a"/' "$work/clone-a/crates/core/src/lib.rs"
copy "$here/rustsvc" "$work/clone-b"
sed -i '' 's/CLONE_TAG: &str = "base"/CLONE_TAG: \&str = "b"/; s|spent as f64 / done|2.0 * spent as f64 / done|' "$work/clone-b/crates/core/src/lib.rs"
sleep 1.1
echo "\$ grep -n 'CLONE_TAG\\|/ done' clone-b/crates/core/src/lib.rs"
(cd "$work" && grep -n 'CLONE_TAG: \|/ done' clone-b/crates/core/src/lib.rs)
(cd "$work/clone-a" && cargo build --offline -q --tests)
echo "\$ cd clone-b && cargo test --offline -v   # same CARGO_TARGET_DIR as clone-a"
(cd "$work/clone-b" && cargo test --offline -v 2>&1 | grep -E 'Fresh ledger|Compiling ledger|test result: .* [1-9][0-9]* passed|FAILED|tokens_per|scores_per' | sed "s|$work/||g")
echo "\$ cargo run -q -p ledger-cli"
(cd "$work/clone-b" && cargo run --offline -q -p ledger-cli)
