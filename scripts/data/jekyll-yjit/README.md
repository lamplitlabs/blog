# Raw data for "Ruby YJIT on a Jekyll Build, Measured"

One row per process, written by `scripts/jekyll-yjit/bench.py` on an Apple M2 Pro.
`scripts/jekyll-yjit/summarise.py` turns these files into `../jekyll-yjit.json`.

- `build`, `scale`, `when`, `threshold`, `trap`, `proofer` (2026-12-26): restored
  from the rows bench.py printed, because the working copy that held the files was
  lost after the run. The printed rows have every column except `extra` (per-phase
  times as JSON), so these files have no `extra` column. No row is missing.
- `stats`, `same-output.txt`, `env.json` (2026-12-27): the files as
  bench.py wrote them, same machine and same site commit.
- `build-earlier-pass` (2026-12-26, site commit a20c28a): 12 rounds of the same
  experiment before every build waited for a quiet machine; builds started at
  loads up to 21. Restored the same way. Not used for the charts or the table;
  the post's Limits section gives its result. A second pass was stopped partway,
  as was a third on 2026-12-27 after three builds; their rows are not included.
- `stats` ran without the load gate and with statistics on. Use its counters,
  not its times.

Columns: `wall_s`, `user_s`, `sys_s`, `rss_mb`, `ginstr` (10^9 instructions) and
`gcycles` (10^9 cycles) come from `/usr/bin/time -l`; `load1` is the 1-minute load
average when the process started.
