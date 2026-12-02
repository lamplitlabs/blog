# ai-native-sdlc-history: this blog's own agent pull requests, measured

Data and harness for the post `_posts/AI/2026-12-02-ai-native-sdlc-agent-prs-measured.md`.
Everything is read from this repository's git history; only git, Python 3 (with Pillow for
the images) and the pinned Ruby (`mise exec ruby@3.3.5`) for the replays are needed.

- `collect_history.py` - every first-parent merge on main: branch, job id timestamp, commit
  times, files, lines, kind of change, plus the replay results below.
  Writes `scripts/data/ai-native-sdlc-history.json`.
- `replay_gates.sh` - today's 20 pre-build gates of `tools/test.sh`, one at a time, on every
  merged PR tip (`gates-pr-tips.tsv`) or, with `REPLAY_ON=merge`, on main right after each
  merge (`gates-main-after-merge.tsv`). About 15 minutes each.
- `replay_full.sh` - each merge's *own* `tools/test.sh` (gates, jekyll build, html-proofer)
  on main right after that merge (`full-own-rules.tsv`). About 30 minutes.
- `gen_images.py` - the header and the two charts; `--shot` adds the hivefleet.dev screenshot.

```bash
mise exec ruby@3.3.5 -- bash scripts/ai-native-sdlc-history/replay_gates.sh .tmp/replay > scripts/ai-native-sdlc-history/gates-pr-tips.tsv
REPLAY_ON=merge mise exec ruby@3.3.5 -- bash scripts/ai-native-sdlc-history/replay_gates.sh .tmp/replay > scripts/ai-native-sdlc-history/gates-main-after-merge.tsv
mise exec ruby@3.3.5 -- bash scripts/ai-native-sdlc-history/replay_full.sh .tmp/replay > scripts/ai-native-sdlc-history/full-own-rules.tsv
python3 scripts/ai-native-sdlc-history/collect_history.py --rev 6af30a2 \
  --gates scripts/ai-native-sdlc-history/gates-pr-tips.tsv \
  --gates-merge scripts/ai-native-sdlc-history/gates-main-after-merge.tsv \
  --full scripts/ai-native-sdlc-history/full-own-rules.tsv
"$BROWSER_PATH" --headless=new --window-size=1440,900 --hide-scrollbars \
  --virtual-time-budget=8000 --screenshot=$PWD/.tmp/hivefleet.png https://hivefleet.dev/
python3 scripts/ai-native-sdlc-history/gen_images.py --shot .tmp/hivefleet.png
```

The replays ran against main at 6af30a2 (48 merges, 2026-11-04 to 2026-12-01). Pass
`GATES_REV=6af30a2` to the two shell scripts and `--rev 6af30a2` to `collect_history.py`
to get the same set of merges on a later main.

The check that each red PR's own agent commit was green (63246aa, fcfc2d2, 18bcf3f) is the
same as `replay_full.sh` on one commit: `git archive <sha>` into a scratch folder, copy in
today's Gemfile and Gemfile.lock, run `bash tools/test.sh` there.
