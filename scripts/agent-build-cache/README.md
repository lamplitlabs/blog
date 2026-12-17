# Build cache for agents in throwaway clones (Rust and Go)

Scripts and sample projects behind the post
`_posts/AI/2026-12-15-ai-native-sdlc-build-cache-agent-clones-rust-go-measured.md`.

- `rustsvc/`: a three-crate Cargo workspace (81 crates in `Cargo.lock`, bundled SQLite).
  The lockfile pins versions this machine's registry cache holds, so it builds `--offline`.
- `gosvc/`: a Go service (chi, jwt, yaml, modernc.org/sqlite) with four tests.
- `measure.py <work> [--reps N] [--trials N] [--orders race,control,race_touch]`: copies a
  project into fresh "clones" and times the verify command (`cargo test`, `go test ./...`)
  cold, warm, warm with an edit, and four at once; then runs the shared-cache race trials.
  Appends to `<work>/runs.jsonl` and `<work>/env.jsonl`. 5 rounds + 10 trials took ~40 min
  on a loaded M2 Pro.
  `--release-reps N` (default 0) adds Rust-only release rounds after the debug rounds:
  `release_cold`, `release_rerun`, `release_warm_same` and `release_warm_edit`, the same
  fresh-clone, rerun, sibling-cache and one-line-edit steps with `cargo build --release --offline -q`
  and a cache of their own, checking the release binary prints the clone's tag.
  `--reps 5 --release-reps 5 --trials 0 --langs rust` took 4 min 42 s at load 2-14 (17 December).
- `summarise.py <work> [--out PATH]`: medians and ranges into `scripts/data/agent-build-cache.json`
  (or PATH). Only the languages and scenarios present in the run are written. With release rounds it
  adds `release_speedup_cold_over_warm_edit` and, when debug rounds ran too,
  `release_cold_over_debug_cold`. The post's release table is
  `summarise.py <work> --out scripts/data/agent-build-cache-release.json` of the 17 December run.
- `race_demo.sh <work>`: one Rust race trial with `cargo test -v`, as captured in the post.
- `hivefleet_shot.mjs <png>`: screenshot of the build-cache rows of
  https://hivefleet.dev/docs/settings/ (playwright-core, `PLAYWRIGHT_CORE_DIR`, `BROWSER_PATH`).
- `gen_images.py --demo <txt> --shot <png>`: draws the 40:21 header and charts.

The race: clone B is copied and edited (a bug its unit test catches), then clone A,
copied earlier, builds into the same `CARGO_TARGET_DIR`, then B runs `cargo test`.
Cargo fingerprints workspace crates by path relative to the workspace root and by mtime,
so B's crates show as `Fresh` and A's build is tested. Go's `GOCACHE` hashes contents.
