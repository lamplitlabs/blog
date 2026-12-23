# Which git clone should an agent job get?

Scripts and data behind the post
`_posts/AI/2026-12-23-ai-native-sdlc-git-clone-strategies-agent-jobs-measured.md`.

An agent job starts from its own checkout, answers a few history questions
(`git log -- FILE`, `git blame`, `git describe`, the site build's `git log`),
commits, then syncs with a `main` that moved on. This times seven ways to get
that checkout and checks every answer against the full history.

- `setup.sh <work> <blog-repo> <brew-repo>`: bare mirrors `<work>/blog.git` and
  `<work>/brew.git` (copied with `--no-local`), `uploadpack.allowFilter` on,
  `agent-base` = `main~10`.
- `measure.py <work> [--reps N] [--op-timeout S]`: per round, per repo, per
  strategy (`full`, `depth1`, `blobless`, `blobless_bf`, `treeless`,
  `reference`, `worktree`) a fresh checkout of `agent-base`, then the questions
  and a commit + `git fetch origin main` + `git merge`. Counts on-demand
  (promisor) fetches from `GIT_TRACE2_EVENT`. Uses its own `GIT_CONFIG_GLOBAL`
  (no signing, no LFS filter). Writes `runs.jsonl`, `env.jsonl`, `reference.json`.
  5 rounds took about 50 min on a loaded M2 Pro; the treeless Homebrew steps
  are cut at `--op-timeout` (120 s).
- `summarise.py <work> --build <build.json>`: medians, min/max, fetch counts,
  right/wrong per op into `scripts/data/agent-clone-strategies.json`.
- `build_compare.sh <work> <blog-repo> [ref]`: builds this site from a full
  and from a depth-1 clone (`mise exec ruby@3.3.5 -- bundle exec jekyll build`)
  and counts posts showing "Updated", the sidebar's "Recently Updated" and
  sitemap `<lastmod>` values that differ. About 3 min.
- `demo.sh <work>`: the full vs `--depth 1` side by side on Homebrew, as
  printed in the post.
- `gen_images.py --demo <demo.txt>`: the 40:21 header and the charts.

Reproduce:

```sh
W=/tmp/clones
sh scripts/agent-clone-strategies/setup.sh $W . /path/to/Homebrew/brew
python3 scripts/agent-clone-strategies/measure.py $W --reps 5
sh scripts/agent-clone-strategies/build_compare.sh $W $W/blog.git agent-base > $W/build.json
sh scripts/agent-clone-strategies/demo.sh $W > $W/demo.txt
python3 scripts/agent-clone-strategies/summarise.py $W --build $W/build.json
python3 scripts/agent-clone-strategies/gen_images.py --demo $W/demo.txt
```

Limits: clones go over `file://` from a mirror on the same disk, so the
"network" is a local `git-upload-pack`; over HTTPS to GitHub each on-demand
fetch also pays a round trip (about 0.5 s for `git ls-remote` from this
machine). The host was shared with other jobs (load 20-40 on 12 cores).
