# Hive self-improvement loop on this blog, measured

Data and images for `_posts/AI/2026-12-07-hive-rsi-loop-blog-experiments-measured.md`.

- `collect.py`: joins `hive evolve archive --json` and `hive evolve lineage --json`
  (plus Hive's store, opened read-only, for run times and suggestion times) into
  `experiments.json`, with every local path removed.
- `experiments.json`: the redacted export, 89 rows (B-001 baseline to B-089) as of 2026-12-07.
- `summarise.py`: `experiments.json` -> `scripts/data/hive-rsi-loop-blog.json`.
- `gen_images.py --shots DIR`: draws the header (1500x788) and the two charts, and
  turns the screenshots in DIR into webp.
- `console_shots.mjs OUTDIR`: takes `funnel.png`, `loop.png` and `experiments.png`
  from the blog project's Self-improvement tab of a local Hive console
  (`http://localhost:8765/project/?slug=blog&tab=evolution`). It hides the sidebar
  (it shows the machine name), un-sticks headers, hides the table's "Where it ran"
  and "Note" columns (local paths) and keeps the 10 newest rows. Set
  `PLAYWRIGHT_CORE_DIR` (a node_modules folder with playwright-core) and
  `BROWSER_PATH` (a Chromium or chrome-headless-shell binary). It prints a count of
  local paths left in each card's text; all three were 0.

`hivefleet-rsi.png` is a plain 1440x900 screenshot of https://hivefleet.dev/rsi/.
