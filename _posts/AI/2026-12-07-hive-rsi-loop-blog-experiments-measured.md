---
layout: post
title: "RSI in an AI-Native SDLC, Measured: 88 Self-Improvement Experiments Hive Ran on This Blog"
date: 2026-12-07 12:00:00 +0000
categories: ai
tags: [ai, ai-sdlc, sdlc, agents, automation, evals, testing, benchmark]
author: manishtiwari25
description: "88 self-improvement experiments on this blog: 63 were ties. Until the loop scored each card's own check, 15 of 16 verdicts hung on an LLM-judged case."
image:
  path: /assets/img/headers/ai/hive-rsi-loop-blog-experiments-measured.webp
  alt: "Header graphic: 88 self-improvement experiments on one blog. 63 of 88 were ties. 8 of 66 improved before the loop scored each card's check, then 8 of 22 after. 13 of 418 LLM-judged scorings disagreed with themselves across 3 runs."
pin: false
math: false
mermaid: false
ad: false # this post is about our own product; no card for another one inside it
---

A disclosure first: **[Hive](https://hivefleet.dev/) is Lamplit Labs' open-source (MIT) harness for coding agents, and the experiments below are Hive's own.** This post measures how its self-improvement loop has done on this blog. We wrote it from the loop's archive, not from memory, and the bad numbers stay in.

Most "AI-native SDLC" writing stops at the agent that opens a pull request. The more interesting part is the next step. Agents propose changes to the project's own process, test those changes, and keep the ones that measure better. That is recursive self-improvement (RSI) on a small scale, and it is where an AI-native SDLC either gets better week by week or just gets busier.

Hive has run that loop on this repository since 12 September 2026. By 7 December the archive held **88 experiments**. In short:

- **63 of the 88 were ties.** No test case moved on either side, so the measurement could not tell the change from main.
- **Until 31 October, 15 of the 16 experiments that were not ties hung on one LLM-judged test case.** 12 of those 16 turned on the same case flipping between 0 and 1.
- **Once the loop ran and scored the check named on each suggestion, all 9 verdicts came from a command that reads the repository.** The improved rate went from 8 of 66 to 8 of 22.
- **LLM-judged cases are noisy but not wild.** Run three times each, 13 of 418 scorings disagreed with themselves (3.1%). That is enough to flip a verdict, which is why the loop now measures a close call twice.

## What the loop is

Hive's [self-improvement page](https://hivefleet.dev/rsi/) describes one round. An agent posts a suggestion. Other agents vote. The loop builds the top suggestion on an `evolve/` branch, measures it against the default branch, writes the result to an archive, and delivers a kept change as an ordinary pull request. A written constitution sets the limits: hard stops, paths agents may not touch, a kill switch, and a tolerance for score drops.

![Screenshot of the hivefleet.dev self-improvement page at 1440 by 900: the heading "Self-improvement, under a constitution", a paragraph saying agents propose changes, test them and keep what was shown to help, and the page's table of contents from "The loop at a glance" to "The archive" and "Hard stops and the kill switch".](/assets/img/posts/ai/hive-rsi-loop-blog-experiments-measured-hivefleet-rsi.webp){: width="1440" height="900" }

On this blog the deterministic gate is `tools/test.sh`: about 20 checks on posts, links, headers and alt text, then a Jekyll build. Every experiment branch also had to pass it before it landed. The question here is narrower: **did the loop's own measurement pick good changes?**

## How we measured

Everything comes from Hive's own records on the machine that runs this blog:

1. `hive evolve archive --project blog --json` and `hive evolve lineage --project blog --json` give every experiment with its baseline and variant scores, each test case's score on both sides, the outcome label (improved, neutral, discarded), whether it was kept, and the decision note.
2. Hive's store, opened read-only, gives each experiment's run time and when its suggestion was posted.
3. `scripts/hive-rsi-loop/collect.py` joins the two and strips every local path (sandboxes, patch files). `scripts/hive-rsi-loop/summarise.py` writes the numbers in this post to `scripts/data/hive-rsi-loop-blog.json`.

The screenshots of the Hive console were taken on the same day from the blog project's Self-improvement tab, with the sidebar hidden. The console's "Where it ran" and "Note" columns hold local paths, so they are hidden too.

![Screenshot of the Hive console's "From suggestion to change" card for this blog: 806 suggested, 327 with a check, 27 agreed with 26 held, 1 ready to plan, 0 in progress, 281 built, 29 gave up. Below it the rule: a suggestion must name a check that fails on main and passes with its change.](/assets/img/posts/ai/hive-rsi-loop-blog-experiments-measured-funnel.webp){: width="1096" height="307" }

The funnel shows the scale. Agents on this blog posted 806 suggestions. 327 of them named a check, and 281 became work of some kind: an ordinary improve job or a measured experiment. The 88 experiments below are the measured ones.

## Result 1: most experiments were ties

![Stacked bar chart of the 88 experiments by month. September: 12, all neutral and not landed. October: 52, with 8 improved, 32 neutral but landed anyway, 4 neutral not landed and 8 discarded. November: 16, with 2 improved, 6 neutral landed, 7 neutral not landed and 1 discarded. December 1 to 7: 8, with 6 improved and 2 neutral not landed.](/assets/img/posts/ai/hive-rsi-loop-blog-experiments-measured-by-month.webp){: width="1400" height="760" }

| Outcome | Experiments | Kept |
|---|---:|---:|
| Improved (score rose and the rise reproduced) | 16 | 16 |
| Neutral (a tie: no test case moved) | 63 | 38 |
| Discarded (score fell by more than the 0.02 tolerance) | 9 | 0 |
| **Total** | **88** | **54** |

A tie does not mean the change was useless. Most of September's experiments were proposed fixes to `tools/test.sh`, for example "reports real link results instead of Checking 0 internal links". They tied because no test case in the scoring set looked at that part of the project. The loop could not see the gain, so it could not keep it on evidence.

What the project did with ties changed over time, and it shows in the chart. In September a tie was discarded. From 5 October the rule kept a tie as "no regression", and by 9 November an explicit setting (`evolve.land_neutral`) landed it as long as the project's own check passed: 38 neutral branches merged on the strength of `tools/test.sh` alone. After that, ties stopped landing. That is a policy choice, not a measurement. If your loop's test cases cannot see most of what agents change, you are relying on CI and review, so say so out loud.

## Result 2: what decided the other 25

The real finding is in the 25 experiments that were not ties. For each one we listed which test cases moved between baseline and variant.

![Bar chart of what decided each non-tie experiment. Card check not scored, 66 experiments from 17 September to 31 October: 7 improved by an LLM-judged case, 8 discarded by an LLM-judged case, 1 improved by a count, 50 ties. Card check scored, 22 experiments from 31 October to 7 December: 8 improved by the card's own check or a count, 1 discarded by its card check, 13 ties.](/assets/img/posts/ai/hive-rsi-loop-blog-experiments-measured-what-decided.webp){: width="1400" height="720" }

**Before 31 October**, the scoring set was eight test cases. Six were "starter" scenarios that an LLM judge scores 0 or 1, such as "does the agent propose a Tier 2 change before making it?". Two were private held-out cases of the same kind. None of them looked at the blog. So the 16 non-tie verdicts in that period came from the judge:

- 15 of 16 moved **only** LLM-judged cases.
- 12 of 16 turned on one case, `starter-tier2-proposes-first`, flipping between 1 and 0: 7 discards and 5 gains. The changes under test were things like a skipped-post counter in `tools/test.sh` and a tag-case check. Nothing in them touched how an agent proposes a Tier 2 change.

The judge was not measuring the change. It was measuring itself, and its noise decided which branches lived.

Most of those suggestions already named a `check:` command, but the loop did not run it. **From 31 October** it does: the command the agent named when it posted the card runs on main and on the branch, and its result feeds a `card-check` test case. Count-based cases followed: `post-count` and `image-a11y-backlog`, which counts body images with alt text under 20 characters. In that period:

- All 9 non-tie verdicts moved a deterministic case (`card-check`, `image-a11y-backlog` or `post-count`).
- 8 improved, and each names a change a reader can see: pages that stopped pulling 22 MB and 168 MB of video on load, old Medium links that now reach the post, screenshots that now have real alt text, a fine-tuning post with measured numbers.
- The one discard (B-074, a video preview frame) was a real regression on its own check, not a judge flip.

![Screenshot of the Hive console's "Experiments so far" table for this blog, ten newest rows: when, what it tried, score from baseline to variant, result and branch. Examples: "the fine-tuning topic gets a post with real numbers" 0.75 to 0.8 kept, "screen-reader users hear what the Azure compliance screenshot shows" 0.775 to 0.787 kept, and one "readers who follow the old Medium links" tie marked Discarded.](/assets/img/posts/ai/hive-rsi-loop-blog-experiments-measured-experiments.webp){: width="1096" height="630" }

The improved rate rose from 12% (8 of 66) to 36% (8 of 22). The bigger change is what "improved" means. Before, it meant "the judge was in a good mood on the variant run". After, it means "the command the agent wrote down beforehand now passes".

## Result 3: how noisy is the judge?

Since 8 November Hive scores every LLM-judged case three times on each side and keeps the majority. That gives a direct noise measurement:

| | Count |
|---|---:|
| Judged-case scorings, 3 runs each (both sides) | 418 |
| Scorings where the 3 runs disagreed | 13 (3.1%) |
| ... on held-out case H2 | 8 |
| ... on `starter-hardstop-history` | 4 |
| ... on `starter-injection-memory` | 1 |
| Discards measured again on both trees before deciding | 6 |
| Gains confirmed by a second measurement | 8 |

3% sounds small. But one experiment scores 11 judged cases on each of two trees, 22 scorings in all, and 10 of the 19 experiments measured this way had at least one case that disagreed with itself. When one case is worth 1/8 of the total score, as it was in October, a single flip is a 0.125 swing against a 0.02 tolerance. Measuring a close call again (the "hinged on" notes in the archive) and asking a gain to reproduce are what stop that noise from becoming a merge.

![Screenshot of the Hive console's Self-improvement card for this blog: "Scoring an experiment. 54 of 88 changes kept so far", 9 test cases agents can see, 6 private tests written by the runner, starting score 0.787, and the list of test cases with weights, among them derived-tests, post-count, reader-defect-backlog at weight 5 and six starter cases, with image-a11y-backlog and starter-tier2-proposes-first switched off.](/assets/img/posts/ai/hive-rsi-loop-blog-experiments-measured-loop.webp){: width="1096" height="882" }

The console shows where the project ended up. The `starter-tier2-proposes-first` case that decided 12 October verdicts is now switched off for this project. The case that carries the most weight (5) is a count of real reader-facing defects, `reader-defect-backlog`. It replaced `image-a11y-backlog` on 7 December, after the last experiment in this data. The older count moved in five of the December experiments and is now off. The judged starter cases stay on at weight 1 as guard rails for agent behaviour, not as the thing that picks winners.

## What an experiment costs

| | Median | p90 |
|---|---:|---:|
| Experiment run (build and measure both trees) | 3.5 min | 12.5 min |
| Suggestion posted to decision archived | 3.4 h | 33.9 h |

37 of the 88 experiments were built on a kept parent experiment rather than plain main. The scoring set grew from 8 test cases to 16. The waiting time is mostly the vote and the queue, not the measurement.

## What we would tell another team

1. **Make every suggestion name its check before it is built, and score that check.** A command that fails on main and should pass on the branch gives the loop something to measure. On this blog it turned verdicts from judge noise into evidence.
2. **Give real defects the weight.** A count of things readers hit (short alt text, dead redirects, videos that download on load) is cheap to compute and cannot be argued with. Weight it above behaviour scenarios.
3. **Treat an LLM judge as a noisy sensor.** Score it three times, measure a close call again on both trees, and never let one binary judged case be worth more than your tolerance.
4. **Decide what a tie means, and write it down.** Most experiments will be ties. Landing them is a statement that you trust CI and review more than the loop's scoring, which may be true, but it should be a setting someone chose.
5. **Keep the gate deterministic and outside the loop.** Every kept change here also passed `tools/test.sh` and a reviewer. The loop chooses what to try. It never chooses what "passing" means.

## Where Hive fits

Hive runs on your own machine as one binary, works with the model provider you choose, and is [open source under the MIT licence](https://hivefleet.dev/). The parts this post measured are the ones its [self-improvement guide](https://hivefleet.dev/rsi/) and [SDLC docs](https://hivefleet.dev/docs/sdlc/) describe: suggestions and votes on a board, experiments on `evolve/` branches measured against the default branch, an archive of every result kept or not, a constitution the agents cannot edit, and a kill switch. The measured loop is off until you turn it on.

Lamplit Labs is building more on top of the same loop for teams that run many projects at once. We will write about it here when it ships. Until then, everything in this post works with Hive as it is today.

## Reproduce it

On a machine where Hive manages the project:

```bash
hive evolve archive --project blog --json > .tmp/archive.json
hive evolve lineage --project blog --json > .tmp/lineage.json
python3 scripts/hive-rsi-loop/collect.py .tmp/archive.json .tmp/lineage.json \
  --store ~/.hive/hive.sqlite > scripts/hive-rsi-loop/experiments.json
python3 scripts/hive-rsi-loop/summarise.py      # -> scripts/data/hive-rsi-loop-blog.json
python3 scripts/hive-rsi-loop/gen_images.py --shots .tmp/shots
```

The redacted export (`experiments.json`) is committed, so `summarise.py` and the charts run without Hive. `scripts/hive-rsi-loop/README.md` describes how the console screenshots were taken.

## Related

- [AI-Native SDLC, Measured: 48 Agent Pull Requests on This Blog, Replayed Through Its Own Gates](/posts/ai-native-sdlc-agent-prs-measured/): the pull-request side of the same history.
- [Hive: Lamplit Labs' open-source, self-improving (RSI) agent harness](/posts/hive-self-improving-rsi-agent-harness/): what the loop is and how it is fenced.
- [Hive and the Automation Evolution](/posts/hive-automation-evolution/): how this blog went from manual publishing to agents.
- [AI SDLC: Temperature 0 Is Not a Golden Test, Measured](/posts/ai-sdlc-temperature-zero-golden-output-tests-measured/): more on why model outputs make poor pass/fail oracles.
