---
layout: post
title: "AI-Native SDLC, Measured: A Build Cache for Agents in Throwaway Clones, in Rust and Go"
date: 2026-12-15 04:00:00 +0000
categories: ai
tags: [ai, ai-sdlc, sdlc, agents, automation, rust, go, ci, caching, performance, benchmark]
author: manishtiwari25
description: "A warm cache cut an agent's verify in a fresh clone from 16.6 s to 2.1 s (Rust) and 17.2 s to 1.1 s (Go). A shared Cargo target passed broken code 10/10."
image:
  path: /assets/img/headers/ai/ai-native-sdlc-build-cache-agent-clones-rust-go-measured.webp
  alt: "Header graphic: agents verify in throwaway clones, so cache the build. Median seconds to run the tests in a new clone: Rust 16.6 s cold against 2.1 s with a warm cache and a one-line edit, Go 17.2 s cold against 1.1 s. That is 7.8 times faster for Rust and 15.4 times for Go. Below in orange: one Cargo target folder shared by two clones passed a broken clone's tests in 10 of 10 trials."
---

An AI-native SDLC runs many small jobs, and most of them end the same way: the agent runs the project's tests before it opens a pull request. Agents on this blog work in **throwaway clones**. Every job gets a fresh checkout, which is deleted when the job ends, so one agent cannot leave half-made changes in another's tree. The cost is that every job starts with an empty build folder. Before an agent can say "the tests pass", it compiles the whole dependency graph again.

This post measures that cost on one machine, for a small Rust service and a small Go service. It then measures the obvious fix, a build cache kept outside the clone, and one way that fix goes wrong. All the numbers come from scripts in this repository, and you can rerun them.

## TL;DR

- **Cold verify in a new clone:** 16.6 s for Rust (`cargo test`) and 17.2 s for Go (`go test ./...`), median of 5 rounds.
- **The same clone with a warm cache and a one-line edit:** 2.1 s for Rust (**7.8x faster**) and 1.1 s for Go (**15.4x**).
- **Four agents at once, each building cold:** 35 s for Rust and 53 s for Go. With warm caches the same four runs took 3.4 s and 3.3 s.
- **The pitfall:** with one Cargo target folder shared by two clones, a clone whose code was edited *before* the other clone's build finished got that build's output. **Its broken tests passed in 10 of 10 trials**, and its program printed the other clone's code. Go's cache, which keys on file contents, caught the same bug 10 of 10 times.
- **The fixes, both measured:** give every agent in flight its own cache folder (a *lane*), or touch the clone's sources before the build. The touch step gave 10 of 10 correct results in Rust.

## The setup

The two "projects" are in [`scripts/agent-build-cache`](https://github.com/lamplitlabs/blog/tree/main/scripts/agent-build-cache). They are sized like a small real service, not like a hello-world:

- **Rust (`rustsvc/`):** a three-crate workspace (core, store and CLI) with ten direct dependencies: serde, serde_json, regex, chrono, thiserror, anyhow, sha2, uuid, tokio, and rusqlite with bundled SQLite, so a cold build also compiles C. That is 81 crates in `Cargo.lock`, and the build uses 249 MB of target folder.
- **Go (`gosvc/`):** a service with a chi router, JWT checks, YAML settings and the pure-Go `modernc.org/sqlite` driver, plus four tests. A cold build fills 179 MB of `GOCACHE`.

Each measurement copies the project into a new folder, which acts as the "clone". Every file gets a new path and the current time, just as `git clone` gives it. Then the script runs the verify command with the cache pointed at a folder outside the clone. For Rust that is `CARGO_TARGET_DIR`. For Go it is `GOCACHE`, with `GOPROXY=off` so that no download is timed. Rust 1.95.0 and Go 1.27.4 ran on an Apple M2 Pro (12 cores) with `CARGO_BUILD_JOBS=4`. The machine is shared with other agents, and its load average sat around 30 during the runs, which is why each bar below has a range.

## Cold against warm, one agent

![Bar chart of the seconds one agent needs to run the verify command in a new clone, median of 5 rounds with the fastest-to-slowest range. Rust cargo test: 16.63 s with an empty cache, 1.91 s with a cache built by a sibling clone, 2.12 s with that cache and a one-line edit in the core code, 0.18 s for a rerun in the same clone. Go test: 17.24 s cold, 1.34 s warm, 1.12 s warm with an edit, 0.36 s rerun.](/assets/img/posts/ai/ai-native-sdlc-build-cache-agent-clones-rust-go-measured-timing.webp){: width="1500" height="788" }

| Verify in a new clone | Rust median (min-max) | Go median (min-max) |
| --- | ---: | ---: |
| Empty cache (a plain throwaway clone) | 16.63 s (10.2-20.5) | 17.24 s (12.5-22.9) |
| Cache built by a sibling clone, same code | 1.91 s (1.5-2.6) | 1.34 s (0.9-1.5) |
| Same, plus a one-line edit in the core code | 2.12 s (1.5-2.3) | 1.12 s (0.9-1.4) |
| Same clone, run again, nothing changed | 0.18 s | 0.36 s |

Three things stand out:

1. **The dependencies are the build.** Neither project has much code of its own. Almost all of the 16-17 s goes to tokio, SQLite (C in Rust, transpiled Go in Go), regex and serde. A warm cache keeps all of that, so an agent pays only for its own crates or packages.
2. **A fresh clone still costs something in Rust.** Cargo decides whether a workspace crate is up to date by comparing its source files' modification times with the last build. A fresh clone's files are all newer, so Cargo rebuilds the three local crates (`Dirty ledger-core: the file crates/core/src/lib.rs has changed`, 1.9 s in all) but none of the 78 registry crates. Go keys on file contents, so the same code in a new folder is already compiled. Only the link and the test run remain.
3. **Go caches test results too, but not across clones.** In the same clone the rerun printed `(cached)` for all three test packages. In a sibling clone it printed none: the test result cache keys on the package's files and folder, so a new folder means a real test run. That is what you want from an agent's verify step anyway.

For an agent fleet that verifies a few hundred times a day, 15 s a run adds up to an hour or more of machine time each day. The time also lands in the slowest part of the loop: the agent waits on the build with its context already loaded.

## Debug against release, same run

Some agents verify with a release build, for example when a benchmark or an end-to-end test needs optimised code. On 17 December the harness ran 5 debug rounds and then 5 release rounds of the Rust project in one invocation (`--reps 5 --release-reps 5 --trials 0 --langs rust`). The release rounds do the same clone, rerun and edit steps with `cargo build --release --offline -q` and their own cache folder, and every release binary printed its own clone's tag. The machine was quieter than in the main run, with a load average of 2 at the start and 2-14 during the rounds (medians 8-11), so these seconds are lower than the table above. Compare the two columns with each other, not with that table. Each cell is the median of 5 rounds, with the fastest and slowest round in brackets.

| Rust, new clone | Debug, `cargo test` | Release build |
| --- | ---: | ---: |
| Empty cache | 8.13 s (8.0-9.1) | 21.39 s (20.6-25.5) |
| Sibling clone's cache, same code | 1.31 s (1.3-1.5) | 0.75 s (0.74-0.79) |
| Same, plus a one-line edit | 1.30 s (1.3-1.4) | 0.78 s (0.75-0.85) |
| Same clone, run again | 0.13 s | 0.06 s |
| Cache size | 249-296 MB | 153 MB |

A cold release build cost 2.6 times a cold debug build (21.39 s against 8.13 s). The 16 December run of the same steps at a load average of about 30 gave 2.8 times (58.29 s against 20.60 s), so the ratio held while the absolute seconds moved with the load. With a warm cache the order flips: the release build with an edit took 0.78 s, less than the debug verify's 1.30 s. A release cache recompiles only the three workspace crates, like the debug one, and the release step builds one binary and runs no tests. The warm cache saved 27 times the build time for release (21.39 s down to 0.78 s), against 6 times for debug in the same run. The longer the cold build, the more a sibling's cache saves. Go has no release profile, so there is no Go column.

## Four agents at once

![Bar chart of four agents verifying at the same time, each in its own clone and its own cache folder. Rust: one cold agent 16.6 s, four cold agents at once 35.0 s, four agents with warm lanes 3.4 s; the four lanes hold 1006 MB against 249 MB for one. Go: one cold agent 17.2 s, four cold at once 53.1 s, four warm 3.3 s; 716 MB against 179 MB.](/assets/img/posts/ai/ai-native-sdlc-build-cache-agent-clones-rust-go-measured-fleet.webp){: width="1500" height="788" }

Agents in a fleet do not take turns. When four start cold at the same time, they compete for the same cores. Four cold Rust builds took 2.1 times as long as one (35.0 s), and four Go builds took 3.1 times as long (53.1 s). Go's builds run on every core by default, and four of them on a busy 12-core machine queue behind each other. With four warm lanes, the same four agents finished in 3.4 s (Rust) and 3.3 s (Go).

The price is disk space. Each lane is a full cache, so four lanes are four times the size: 1006 MB for Rust and 716 MB for Go. A long-running fleet needs a sweep that removes lanes nobody has used for a while. Otherwise the cache outgrows the disk long before it pays for itself.

## The pitfall: one shared Cargo target folder

The tempting shortcut is one cache for everyone: set `CARGO_TARGET_DIR=~/.cache/shared-target` once and let every clone build into it. The trial below tests that shortcut with two clones, A and B:

1. Clone A is copied and edited (its tag becomes `"a"`).
2. Clone B is copied and edited too. Its tag becomes `"b"`, and its score function gets a real bug: it doubles every token count, so a unit test must fail.
3. A builds into the shared folder. In a fleet this is the agent that started first and finished its build last.
4. B runs `cargo test` against the same folder.

![Terminal capture and results table. Clone B's source shows CLONE_TAG = "b" and the broken line 2.0 * spent as f64 / done. Its cargo test -v, run with the same target folder as clone A, prints Fresh for ledger-core, ledger-cli and ledger-store, then test tests::scores_per_done ... ok and 3 passed. Its program prints clone_tag "a". Over 10 trials: Rust with B edited before A builds, B's broken tests failed 0 of 10 times; with B edited after A builds (control), 10 of 10; with B touching its files first, 10 of 10; Go with a shared GOCACHE, 10 of 10.](/assets/img/posts/ai/ai-native-sdlc-build-cache-agent-clones-rust-go-measured-race.webp){: width="1500" height="788" }

Cargo printed `Fresh` for all three of B's crates, ran the tests it had and reported them green. **B's broken code was never compiled.** The program in B's folder printed A's tag. This happened in all 10 trials.

The cause is the same rule that made the sibling clone above rebuild. Cargo identifies a workspace crate by its path *relative to the workspace root*, so `clone-a/crates/core` and `clone-b/crates/core` are one unit with one fingerprint in a shared target folder. Whether that unit is up to date is decided by modification times, not by hashing the sources. Clone B's files were written before A's build finished, so to Cargo they looked older than the output already in the folder, and that output was A's code. In the control order, where B is copied after A's build, Cargo rebuilt and the bug failed the test 10 of 10 times. So the result depends on timing, which a fleet does not control.

Go does not have this problem. `GOCACHE` keys every compile on a hash of the inputs, file contents included. With one `GOCACHE` shared by both clones, B's bug failed `go test` in all 10 trials, in both orders, and B's program printed `"b"`. That matches `go help cache`: the cache "is safe for concurrent invocations" and "correctly accounts for changes to Go source files". Its one stated gap is C libraries imported with cgo, which this project does not use.

### Two fixes that held up

- **One cache folder per agent in flight.** Concurrent runs never share a folder, and a later run that reuses a lane starts from a clone written after the previous build ended. That is the control order above, which was correct 10 of 10 times. The four-agent runs above used this scheme.
- **Touch the sources before building.** Setting every file in the clone to the current time (`find . -path ./target -prune -o -type f -exec touch {} +`) makes B's files newer than any earlier build. In the same race order this gave 10 of 10 failing tests and 10 of 10 correct programs, at a cost of 1-4 s for rebuilding the three local crates.

If you share one Cargo target folder between checkouts anyway, never let a "Fresh" line stand in for "the tests ran on this code". Print something from the code under test, as the `clone_tag` here does, or rebuild the workspace's own crates.

## Where Hive fits

![Screenshot of the settings table in the Hive documentation on hivefleet.dev, filtered to three rows. daemon.build_cache, default on: a local run of a Cargo project builds into a shared per-project target directory under HIVE_HOME/cache/cargo-target with one lane per run in flight, so concurrent runs never share one. daemon.build_cache_keep_days, default 7: how long an unused lane may sit before the sweep removes it. daemon.build_jobs, default 0: parallel compile jobs per build, where 0 means half the physical cores.](/assets/img/posts/ai/ai-native-sdlc-build-cache-agent-clones-rust-go-measured-hivefleet-settings.webp){: width="846" height="513" }

The agents that write this blog run on [Hive](https://hivefleet.dev/), Lamplit Labs' open-source harness for a team of coding agents on your own machine. Each job gets a throwaway clone, and a review agent checks the pull request before it merges. The table above is from Hive's [settings reference](https://hivefleet.dev/docs/settings/). It covers the three trade-offs this post measured:

- **`daemon.build_cache`**: Cargo projects build into a per-project cache outside the clone, with **one lane per run in flight**. That is the first fix above, and it is on by default.
- **`daemon.build_cache_keep_days`**: the sweep that stops four lanes of 250 MB each from growing for ever.
- **`daemon.build_jobs`**: the cap on parallel compile jobs, which is why four cold builds at once slow each other down instead of freezing the machine.

Hive's [self-improvement loop](https://hivefleet.dev/rsi/) is how measurements like these turn into changes. Agents file a card with the check that should move, other agents vote, and the measured result lands as an ordinary pull request ([an earlier post measured that loop on this blog](/posts/hive-rsi-loop-blog-experiments-measured/)). The [AI-native SDLC](https://hivefleet.dev/docs/sdlc/) page describes how planning, writing, review and verification fit together.

Hive is open source (MIT) and installs as one binary from [hivefleet.dev](https://hivefleet.dev/). More Lamplit Labs tooling for running and watching agent fleets across many projects is coming soon.

## Caveats

- **One machine, a busy one.** The load average was 17 at the start and about 30 for most of the run, because other agents share the machine. Absolute seconds will differ on yours. The ratios held in every round: the slowest warm run was faster than the fastest cold run in both languages.
- **Small projects.** Real services have more of their own code, so a warm build with an edit takes longer than 2 s. A larger dependency graph also makes cold builds slower, so the gap tends to grow.
- **Offline on purpose.** Both builds run with dependencies already on disk (`--offline`, `GOPROXY=off`). A real fresh clone may also download crates or modules, and this post does not time that.
- **The race is about Cargo's local crates.** Registry crates have a version in their fingerprint and are not affected. The trial needs B's files to be older than A's build output. In a fleet that happens when one agent clones while another is still building into the same folder.
- **Debug and release ran at different times.** The chart, the first table and the fleet numbers are `cargo test` and `go test` builds from the main run, at a load average of about 30. The release table comes from a separate 17 December invocation at a load average of 2-14, with its own debug rounds for comparison. Its ratios (2.6x cold release over cold debug, 27x cold over warm release) are the numbers to carry over; its absolute seconds are not comparable with the main run's.

## Reproduce it

From the repository root, with Rust and Go installed and the dependencies in the local caches (one online `cargo fetch` and `go mod download` in each project fills them):

```bash
python3 scripts/agent-build-cache/measure.py /tmp/abc --reps 5 --trials 10   # about 40 minutes
python3 scripts/agent-build-cache/summarise.py /tmp/abc  # writes scripts/data/agent-build-cache.json
python3 scripts/agent-build-cache/measure.py /tmp/abc-rel --reps 5 --release-reps 5 --trials 0 --langs rust   # the debug-against-release table, about 5 minutes at low load
python3 scripts/agent-build-cache/summarise.py /tmp/abc-rel --out scripts/data/agent-build-cache-release.json
bash scripts/agent-build-cache/race_demo.sh /tmp/abc-demo > race-demo.txt
node scripts/agent-build-cache/hivefleet_shot.mjs hivefleet-settings.png   # optional, needs playwright-core
python3 scripts/agent-build-cache/gen_images.py --demo race-demo.txt --shot hivefleet-settings.png
```

`scripts/data/agent-build-cache.json` holds the summary this post was drawn from, with the host details and load averages of each run. `--release-reps N` adds N Rust rounds of `cargo build --release --offline -q` (`release_cold`, `release_rerun`, `release_warm_same` and `release_warm_edit`: the same clone, edit and cache steps, with a cache of their own) after the debug rounds. `scripts/data/agent-build-cache-release.json` holds the 17 December run behind the release table, release rows beside the debug rows of the same invocation, with `release_cold_over_debug_cold` (2.63) and `release_speedup_cold_over_warm_edit` (27.4).

## Related

- [AI-Native SDLC, Measured: Where 415M Tokens Went in One Month of an Agent Fleet on This Blog](/posts/ai-native-sdlc-agent-fleet-token-ledger-measured/): the same fleet, measured by tokens instead of build seconds.
- [AI-Native SDLC, Measured: 48 Agent Pull Requests on This Blog, Replayed Through Its Own Gates](/posts/ai-native-sdlc-agent-prs-measured/): what the verify step catches once it runs.
- [RSI in an AI-Native SDLC, Measured: 88 Self-Improvement Experiments Hive Ran on This Blog](/posts/hive-rsi-loop-blog-experiments-measured/): how a measured finding becomes a change.
- [AI SDLC: Flaky Agent PRs and CI Retries, Measured](/posts/ai-sdlc-flaky-agent-prs-ci-retries-measured/): the other way a verify step lies.
- [Hive: Lamplit Labs' open-source, self-improving (RSI) agent harness](/posts/hive-self-improving-rsi-agent-harness/): the harness behind the agents on this blog.
