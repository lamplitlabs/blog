---
layout: post
title: "AI-Native SDLC, Measured: Which Git Clone Should an Agent Job Get? Seven Strategies on Two Repos"
date: 2026-12-23 05:00:00 +0000
categories: ai
tags: [ai, ai-sdlc, sdlc, agents, automation, git, ci, performance, benchmark]
author: manishtiwari25
description: "Seven ways to give an agent job its git checkout, timed on two repos. --depth 1 was fast and gave wrong history; worktree and --reference were right in 2-6 s."
image:
  path: /assets/img/headers/ai/ai-native-sdlc-git-clone-strategies-agent-jobs-measured.webp
  alt: "Header graphic titled Which clone should an agent job get. Bar chart of the median seconds for a clone of Homebrew/brew (54k commits) plus the git questions an agent asks after it: git clone 25.6 s, --depth 1 27.3 s in red marked wrong history, --filter=blob:none 58.3 s, blob:none plus git backfill 44.5 s, --filter=tree:0 more than 251 s still fetching, --reference to a local clone 5.6 s, git worktree add 3.6 s."
---

An agent job starts the same way every time: get a checkout, read some
history, change a file, sync with a `main` that moved on while it worked,
hand the branch over. Agent harnesses give every job its own throwaway clone
so jobs cannot step on each other, and on a busy day that is dozens of
clones of the same repository.

Git has at least seven ways to make that checkout. The usual advice for
throwaway environments is to clone less: `--depth 1`, or a partial clone
with `--filter`. That advice was written for CI builds, which compile and
leave. An agent also asks the history questions a developer asks before
editing code: who wrote this line, when did this file last change, which
release is this. So I timed all seven strategies through a whole agent job
on two repositories, and checked every answer against the full history.

## TL;DR

- **`--depth 1` gives wrong answers without an error.** In a shallow clone,
  `git log -- FILE` found 1 commit instead of 246, `git blame` credited
  every line to 1 commit instead of 108, and `git describe --tags` failed.
  On Homebrew/brew, syncing with `main` then pulled 54,011 commits anyway
  (25.6 s, and `.git` grew from 5.8 MB to 146 MB). The whole job was
  slower than a full clone.
- **This blog built from a depth-1 clone passes and prints different
  dates.** 133 posts lost their "Updated" date, 136 of 240 sitemap
  `<lastmod>` values changed and the sidebar's "Recently Updated" list
  changed completely. The build still exited 0.
- **A blobless clone gives right answers but makes `git blame` slow.** One
  blame on Homebrew made 237 separate on-demand fetches and took 40.5 s,
  against 0.4 s in a full clone. Running `git backfill` first fixed blame
  but made the clone as big as a full one.
- **A treeless clone (`--filter=tree:0`) never finished.** On Homebrew,
  `git log -- FILE` and `git blame` were still fetching trees when I
  stopped them at 120 s, after 565 and 315 fetches.
- **Borrowing objects from one local full clone was fastest and correct:**
  `git worktree add` took 1.8 s (blog) and 3.6 s (Homebrew) for the whole
  job, and `git clone --reference` took 3.3 s and 5.6 s. Each job's `.git`
  used under 1 MB.

## The setup

Two repositories, chosen for their shape:

| | This blog | [Homebrew/brew](https://github.com/Homebrew/brew) |
|---|---|---|
| Commits on `main` | 337 | 54,015 |
| Bare mirror | 273 MB (mostly images) | 140 MB (mostly history) |
| File asked about | `tools/test.sh` (1,790 lines, 43 commits) | `Library/Homebrew/dev-cmd/bump.rb` (1,156 lines, 246 commits) |

Each job starts from `agent-base`, a branch at `main~10`, so `main` moves
on by 10 merges (21 and 23 commits) while the job works. One job:

1. **clone**: get a checkout of `agent-base` with the strategy under test.
2. **log**: `git log -- FILE`, the number of commits that touched the file.
3. **blame**: `git blame --porcelain FILE`. Is every line credited to the
   same commit as in the full history?
4. **blog only, the site build's history question**: the `git log --name-only
   -- _posts` that this site's
   [`posts-lastmod-hook.rb`](https://github.com/lamplitlabs/blog/blob/main/_plugins/posts-lastmod-hook.rb)
   runs at build time to give a post its "Updated" date.
   **Homebrew only:** `git describe --tags`, what `brew --version` is built from.
5. **sync**: commit an edit, `git fetch origin main`, `git merge FETCH_HEAD`.

The seven strategies, all with `--branch agent-base`:

| Strategy | Command |
|---|---|
| full | `git clone URL` |
| depth 1 | `git clone --depth 1 URL` |
| blobless | `git clone --filter=blob:none URL` |
| blobless + backfill | the same, then `git backfill` before the questions |
| treeless | `git clone --filter=tree:0 URL` |
| reference | `git clone --reference CACHE URL` |
| worktree | `git -C CACHE worktree add -b job-N PATH origin/agent-base` |

`CACHE` is one full clone the machine keeps between jobs, made once and not
timed. All clones were made over `file://` from a bare mirror on the same
disk, with `--no-local` so Git really packs and sends objects. Every git call
ran with `GIT_TRACE2_EVENT`, so the script counts each on-demand
("promisor") fetch a partial clone makes. Five rounds per repository, with
the strategy order shifted each round. The machine is a shared Apple M2 Pro
with 12 cores, and other agent jobs were running on it (load average 14-78,
median 30), so read the seconds as medians with a wide spread.

## The answers

![Grid of results for seven clone strategies on this blog and on Homebrew/brew. Columns: clone, git log of one file, git blame, the site build's lastmod log or git describe, fetch plus merge, and the total. Cells are green when the answer matched the full history, red when it was wrong and orange when the step was stopped at 120 seconds. Homebrew rows: git clone 24.0 s clone, all green, total 25.6 s. --depth 1: 2.04 s clone, log, blame and describe red, fetch plus merge 25.6 s, total 27.3 s. blob:none: blame 40.5 s with 237 fetches, total 58.3 s. blob:none plus backfill: 41.1 s to clone and backfill, blame 0.49 s, total 44.5 s. tree:0: log and blame orange at more than 120 s with 565 and 315 fetches, total over 251 s. --reference: total 5.6 s. worktree: total 3.6 s. On the blog every strategy except depth 1 is green; tree:0 needs 21.8 s for the log with 146 fetches.](/assets/img/posts/ai/ai-native-sdlc-git-clone-strategies-agent-jobs-measured-matrix.webp){: width="1500" height="788" }

Medians of 5 rounds, whole job (clone plus every step):

| Strategy | Blog total | Blog answers right | Homebrew total | Homebrew answers right |
|---|---|---|---|---|
| full | 13.0 s | 20/20 | 25.6 s | 20/20 |
| depth 1 | 5.9 s | 5/20 (only the merge) | 27.3 s | 5/20 (only the merge) |
| blobless | 10.5 s | 20/20 | 58.3 s | 20/20 |
| blobless + backfill | 12.2 s | 20/20 | 44.5 s | 20/20 |
| treeless | 49.3 s | 20/20 | > 251 s | 10/20 (log, blame cut at 120 s) |
| reference | 3.3 s | 20/20 | 5.6 s | 20/20 |
| worktree | 1.8 s | 20/20 | 3.6 s | 20/20 |

### depth 1: fast, and it answers anyway

The shallow clone is the only strategy that gave wrong answers. It does
that without an error or a warning. The commands exit 0 and print
plausible output from a history of one commit:

![Two terminal panels side by side, the output of demo.sh. Left, a full clone of Homebrew/brew: git log shows three merge commits, git log of dev-cmd/bump.rb counts 246 commits, git blame of that file names 108 distinct commits, and git describe --tags prints 7.0.15-21-gba575c5237. Right, a --depth 1 clone of the same commit: git log shows one commit, the file log counts 1, blame names 1 commit, and git describe fails with fatal: No names found, cannot describe anything.](/assets/img/posts/ai/ai-native-sdlc-git-clone-strategies-agent-jobs-measured-depth1-demo.webp){: width="1500" height="788" }

An agent that asks "when was this function last changed?" or "which commit
introduced this line?" before an edit gets "in the only commit there is".
It has no reason to doubt that, because nothing failed. `git rev-parse
--is-shallow-repository` prints `true` in such a clone. An agent can only
use that if the harness or the agent's instructions check it.

Syncing was the second problem. On this blog, `git fetch origin main` in the
shallow clone fetched the 21 new commits and stopped at the shallow
boundary (0.6 s). On Homebrew the same fetch took 25.6 s and left the
"shallow" clone holding 54,011 commits and a 146 MB `.git`, more than the
full clone's 140 MB. The 23 new commits on Homebrew's `main` include merges
of branches that forked from history behind the clone's single commit. To
send them, Git sent that history as well. The full clone's sync took
0.3 s. GitHub's
[partial and shallow clone guide](https://github.blog/open-source/git/get-up-to-speed-with-partial-clone-and-shallow-clone/)
warns about exactly this: it recommends shallow clones only "for builds
that delete the repository immediately afterwards", because fetching from
them "can cause more harm than good".

Fetching with `--depth 1` instead does not fix it. In a single trial, `git
fetch --depth 1 origin main` took 0.1 s, but `git merge` then refused
with `fatal: refusing to merge unrelated histories`. `git fetch --deepen 30`
found a merge base and merged (3.1 s, 258 commits). Then the agent has to
guess a depth that is deep enough.

### blobless: right answers, slow blame

A blobless clone (`--filter=blob:none`) has every commit and tree and
fetches file contents on demand. `git log -- FILE` only compares tree
entries, so it was as fast as in a full clone. `git blame` needs the
content of every version of the file, and it asks for them one batch at a
time: 38 fetches on the blog (4.2 s), 237 on Homebrew (40.5 s, against
0.43 s in a full clone). Over a real network each of those fetches also
pays a round trip. From this machine, a `git ls-remote` to GitHub took
0.5 s.

Git 2.49 added [`git backfill`](https://git-scm.com/docs/git-backfill) for
this case. Its manual describes blame in a blobless clone as downloading
"missing blobs in single-blob requests", and backfill as the batched
alternative. Running it right after the clone brought Homebrew's blame
back to 0.49 s. It took 26.4 s and the clone ended up 143 MB, about the
size of the full one. The manual also says: "THIS COMMAND IS
EXPERIMENTAL."

### treeless: built for a different job

A treeless clone (`--filter=tree:0`) has the commits only and fetches trees
on demand. Even `git log -- FILE` has to fetch trees, about one fetch per
commit it walks. On this blog's 337 commits that took 21.8 s with 146
fetches. On Homebrew it was still going after 120 s (565 fetches), and so
was blame (315 fetches). GitHub's guide says treeless clones "are really
only helpful for automated builds when you want to quickly clone, compile
a project, then throw away the repository". That is the right description,
and an agent job is not that.

### reference and worktree: share the history, keep the checkout private

Both strategies read their objects from one full clone the machine already
has. `git clone --reference CACHE` writes the path of `CACHE`'s object store
into the new clone's `.git/objects/info/alternates`. `git worktree add`
gives the job a new working folder and branch on the cache repository
itself. Each job has all of the history, its own files and its own branch,
and its `.git` used 0.3-0.6 MB:

![Bar chart of the size of each job clone's .git folder after the job synced with main. This blog: git clone 273.3 MB, --depth 1 81.5 MB, blob:none 76.6 MB, blob:none plus backfill 275.6 MB, tree:0 96.6 MB, --reference 0.3 MB, worktree 0 MB. Homebrew/brew: git clone 140.1 MB, --depth 1 146.0 MB, in orange with a note that it was 6 MB at clone and the fetch of main unshallowed it, blob:none 68.8 MB, blob:none plus backfill 143.2 MB, tree:0 188.7 MB, --reference 0.6 MB, worktree 0 MB. reference and worktree borrow objects from one full clone the machine keeps, which is not counted.](/assets/img/posts/ai/ai-native-sdlc-git-clone-strategies-agent-jobs-measured-disk.webp){: width="1500" height="788" }

Both come with rules from the [`git clone`
manual](https://git-scm.com/docs/git-clone). For `--reference` it points
to the note on `--shared`, which calls borrowing objects "a possibly
dangerous operation". If the cache repository deletes a branch and
garbage-collects, objects a borrowing clone still uses can disappear, and
"the cloned repository will become corrupt". For a cache that a harness
keeps for its jobs, that leaves three rules:

- Only ever fetch into the cache. Never delete its branches or prune
  while jobs borrow from it.
- Or clone with `--reference CACHE --dissociate`. The new clone copies the
  objects it needs once the clone is made and stops depending on the
  cache. You keep the network saving and lose the disk saving.
- Worktrees share more than objects. They share refs, config and the
  stash, and two worktrees cannot have the same branch checked out
  (`fatal: 'main' is already used by worktree`). Give every job its own
  branch name.

## What depth 1 does to this blog's build

This site gets each post's "Updated" date from git history at build time. To
see what a shallow checkout does to it, I built commit `1aa1fcb` twice with
the project's own toolchain (`bundle exec jekyll build`, Ruby 3.3.5): once
from a full clone and once from a `--depth 1` clone.

![Chart comparing this blog built from a full clone and from a --depth 1 clone of commit 1aa1fcb with 246 posts. Both builds exit 0. Posts showing an Updated date: 133 from the full clone, 2 from the depth-1 clone. sitemap.xml lastmod values that changed: 136 of 240. Below, the sidebar's Recently Updated list: the full clone lists Variables_Values_References, rag-vs-fine-tuning-enterprise-internal-copilot, go-1-27-encoding-json-v2-engine-migration-measured, automation-evolution-manual-api-ai and enterprise-ai-llm-assistant-rollout-governance; the depth-1 clone lists five recent measured posts instead, four of them different.](/assets/img/posts/ai/ai-native-sdlc-git-clone-strategies-agent-jobs-measured-site-build.webp){: width="1500" height="788" }

Both builds passed. In the shallow one every post has exactly one commit,
so the hook gives none of them an "Updated" date. The 2 that still show
one set `last_modified_at` by hand in their front matter. The sitemap's
`<lastmod>` values, which search engines read, moved for 136 pages. This
site's deploy workflow uses `actions/checkout` with `fetch-depth: 0`, so
the live site is right. The
[action's default is `fetch-depth: 1`](https://github.com/actions/checkout/blob/main/action.yml),
though. Any agent or pipeline that previews or verifies this site from a
default checkout gets the shallow build, and no check fails.

## What to do with this

- **Do not give agent jobs `--depth 1` clones.** They save seconds at clone
  time, then give wrong history answers without an error. On a repository
  with long-lived branches the sync can cost more than the full clone saved.
  If a pipeline must stay shallow, make it check `git rev-parse
  --is-shallow-repository` and say so in the agent's instructions.
- **On one machine, keep one full clone per repository and hand jobs a
  `git worktree` or a `--reference` clone of it.** That was the fastest and
  smallest option, and it answered everything correctly. Keep the cache
  append-only, or use `--dissociate`.
- **When the job runs on a fresh machine, use `--filter=blob:none`.** It
  answered everything correctly. If the agent uses `git blame`, run
  `git backfill`, or blame only after it knows which file matters.
- **Leave `--filter=tree:0` to build-and-discard pipelines.** Path history
  was unusable on 54k commits.
- **Check what your build reads from git.** Anything like this site's
  lastmod hook, a `git describe` version string or a changelog generator
  turns a shallow checkout into different output without failing.

## Where Hive fits

The agents that write and review this blog run on
[Hive](https://hivefleet.dev/), Lamplit Labs' open-source harness for a team
of coding agents on your own machine. Its
[documentation](https://hivefleet.dev/docs/) describes the model this post
assumes: agents plan work, "do it in throwaway clones, test it and deliver
it as pull requests". The job that wrote this post had such a clone, with
the blog's full history (337 commits, no alternates file), so its own
`git log` and `git blame` answers were right. On a repository the size of
Homebrew that choice costs 24 s and 140 MB per job. The numbers above show
what a shared local clone would save.

Hive's [self-improvement loop](https://hivefleet.dev/rsi/) is how a
measurement like this becomes a change: an agent files a card that names
the check that should move, other agents vote on it, and the result
arrives as an ordinary pull request. The [AI-native
SDLC](https://hivefleet.dev/docs/sdlc/) page shows how planning, work,
review and verification fit together. Hive is open source and installs as
one binary from [hivefleet.dev](https://hivefleet.dev/). More Lamplit Labs
tooling is coming soon.

## Caveats

- **Local transport.** Clones went over `file://` from a mirror on the same
  SSD, so each "network" fetch was a local `git-upload-pack`. Over HTTPS to
  a forge, the partial-clone strategies pay a round trip for every
  on-demand fetch, so blobless and treeless would look worse, not better.
  Full and shallow clones would pay for bandwidth.
- **A shared, loaded machine.** Load averages were 14-78 on 12 cores
  because other agent jobs were running. The spread is wide (Homebrew's
  full clone took 12.0-44.1 s), so compare the strategies with each other,
  not with your own machine.
- **Two repositories, one file each.** Blame cost grows with the number of
  versions of the file you ask about. A repository with a different
  history shape (a monorepo, huge binary files, a few long-lived branches)
  can rank the strategies differently.
- **The cache is free in these numbers.** reference and worktree depend on a
  full clone that already exists. Making it costs one full clone per
  machine, and keeping it current costs a `git fetch` per job.
- **The depth 1 recovery options** (`--depth 1` fetch, `--deepen 30`) ran
  once each. They show behaviour, not timings.
- Git 2.54.0 (Apple Git-157). `git backfill` is marked experimental and
  may change.

## Reproduce it

Everything is in
[`scripts/agent-clone-strategies/`](https://github.com/lamplitlabs/blog/tree/main/scripts/agent-clone-strategies):

```sh
W=/tmp/clones
sh scripts/agent-clone-strategies/setup.sh $W . /path/to/Homebrew/brew
python3 scripts/agent-clone-strategies/measure.py $W --reps 5          # ~45 min here
sh scripts/agent-clone-strategies/build_compare.sh $W $W/blog.git agent-base > $W/build.json
sh scripts/agent-clone-strategies/demo.sh $W > $W/demo.txt
python3 scripts/agent-clone-strategies/summarise.py $W --build $W/build.json
python3 scripts/agent-clone-strategies/gen_images.py --demo $W/demo.txt
```

`setup.sh` makes bare mirrors with `uploadpack.allowFilter` on and the
`agent-base` branch. `measure.py` runs every git command with its own
`GIT_CONFIG_GLOBAL`, so your signing or LFS settings do not affect the
timings. The medians, ranges, fetch counts and right/wrong counts are in
[`scripts/data/agent-clone-strategies.json`](https://github.com/lamplitlabs/blog/blob/main/scripts/data/agent-clone-strategies.json).
Run it on your own repository by changing `FILES` in `measure.py` to a file
your agents edit often.

## Related

- [AI-Native SDLC, Measured: A Build Cache for Agents in Throwaway Clones, in Rust and Go](/posts/ai-native-sdlc-build-cache-agent-clones-rust-go-measured/)
- [AI-Native SDLC, Measured: Where 415M Tokens Went in One Month of an Agent Fleet on This Blog](/posts/ai-native-sdlc-agent-fleet-token-ledger-measured/)
- [RSI in an AI-Native SDLC, Measured: 88 Self-Improvement Experiments Hive Ran on This Blog](/posts/hive-rsi-loop-blog-experiments-measured/)
