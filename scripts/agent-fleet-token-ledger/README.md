# Agent fleet token ledger, measured

Data and images for `_posts/AI/2026-12-10-ai-native-sdlc-agent-fleet-token-ledger-measured.md`.

- `collect.py [FROM] [TO]`: exports every agent run on this blog between two UTC dates
  from Hive's store (`~/.hive/hive.sqlite`, opened read-only) to stdout. It keeps the job
  kind, start time, seconds, status, outcome, commits, prompt and completion tokens, model
  calls and model, and the PR the job was merged in (from `land.merged` events). For a
  review job it keeps the PR it read. Whether a merged PR added a post comes from
  `git diff --diff-filter=A` on its merge commit. No titles, summaries, logs or paths are kept.
- `runs.json`: the export, 891 runs, 2026-11-09 to 2026-12-09 inclusive.
- `summarise.py`: `runs.json` -> `scripts/data/agent-fleet-token-ledger.json`. A merge that
  adds a post counts as a post PR only when a writing job (improve, experiment or task) built
  it. Four lead/reflect PRs that stacked on another branch carried its post in.
- `gen_images.py [--shot PNG]`: draws the 1500x788 (40:21) header and three charts into
  `assets/img/headers/ai` and `assets/img/posts/ai`. `--shot` is a browser screenshot of
  the "Set the budgets" table on https://hivefleet.dev/docs/how-to/models/ (headless
  Chromium via playwright-core at 1600 px wide, with the table's wrapper set to
  `overflow: visible` so all columns show). It is saved as webp.

The window starts on 9 November because the store has token counts for nearly every run
from then on (886 of 891; the 5 without are setup errors that stopped before any model call).
