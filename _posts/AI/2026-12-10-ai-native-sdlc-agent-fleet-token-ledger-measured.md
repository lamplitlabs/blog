---
layout: post
title: "AI-Native SDLC, Measured: Where 415M Tokens Went in One Month of an Agent Fleet on This Blog"
date: 2026-12-10 00:30:00 +0000
categories: ai
tags: [ai, ai-sdlc, sdlc, agents, automation, llm, cost, code-review, benchmark]
author: manishtiwari25
description: "891 agent runs on this blog used 415M tokens in a month: 69% went to runs that write changes, 11.5% to one review re-queued 505 times in 11 hours."
image:
  path: /assets/img/headers/ai/ai-native-sdlc-agent-fleet-token-ledger-measured.webp
  alt: "Header graphic: 891 agent runs, 415M tokens, where one month of an agent fleet's budget went. 69% of all tokens went to the 61 runs that write changes, 11.5% to one review loop of 505 re-queued reviews of one pull request, and a merged PR that adds a post took a median 8.3M tokens against 0.50M for one that does not. Below, one bar split by job kind."
---

An AI-native SDLC is a lot of small jobs. Agents plan the work, write the change, review the pull request, vote on improvement ideas and run a daily check. Each job is a few model calls or a few hundred, and the bill arrives as one number. This post splits that number up.

Agents have written almost every change to this blog since early November, under [Hive](https://hivefleet.dev/), Lamplit Labs' open-source agent harness. Hive records every run in one SQLite file on the machine that runs it: the job kind, the time, the commits and the prompt and completion tokens. I read 31 days of it back (9 November to 9 December 2026, UTC) and joined it with this repository's merge commits.

**891 agent runs used 415,422,374 tokens: 408.3M prompt and 7.1M completion, over 7,613 model calls and 49.9 hours of run time.** In that window, 71 pull requests were merged from those jobs. Three findings stand out:

1. **Two thirds of the tokens go to the runs that write changes.** The 61 `improve` runs used 68.6% of all tokens. A merged pull request that adds a measured post took a median **8.3M tokens**; a fix, a check or a rename took **0.50M**.
2. **One stuck loop cost more than all other reviews, leads and votes together.** A single review job was re-queued **505 times** in 11 hours on 2 December. It used **47.8M tokens**: 11.5% of the month and 82% of all review tokens.
3. **It is almost all reading.** 98.3% of the tokens were prompt tokens. Long runs pay more for every call, because each call re-reads a context that keeps growing.

## How it was measured

1. `scripts/agent-fleet-token-ledger/collect.py` opens Hive's store read-only and exports every run on this blog in the window: the run's job kind, start time, seconds, status, commits, prompt and completion tokens, and model calls. It keeps the number of the pull request a job was merged in, and for review jobs, the number of the pull request they read. No titles, logs or local paths are kept. Whether a merged pull request added a post comes from `git diff --diff-filter=A` on its merge commit in this repository.
2. `scripts/agent-fleet-token-ledger/summarise.py` writes every number in this post to `scripts/data/agent-fleet-token-ledger.json`. `gen_images.py` draws the charts from that file.

The window starts on 9 November because that is when the store began recording tokens for every run. Before that, most runs carried none. In the window, 886 of 891 runs have token counts. The five without counts are setup errors that stopped within two seconds, before any model call. The tokens are the provider's own counts as Hive's harness received them. The fleet ran two models: 771 runs on Claude Sonnet 5.5 (every review, daily check and vote, and most planning runs) and 115 on Claude Opus 5.5 (every run that writes a change, and four planning runs).

## Where the tokens went, by job kind

![Horizontal bar chart of tokens by job kind, 9 November to 9 December 2026: improve 285.0M (68.6%) over 61 runs, review 58.5M (14.1%) over 585 runs, of which a dark red segment of 47.8M is one review loop, experiment 28.9M (6.9%), lead 23.6M (5.7%), task 12.2M (2.9%), reflect 5.5M (1.3%), ballot 1.8M (0.4%). A side table gives runs, median tokens per run and prompt tokens per model call for each kind.](/assets/img/posts/ai/ai-native-sdlc-agent-fleet-token-ledger-measured-by-kind.webp){: width="1400" height="820" }

| Job kind | What it does | Runs | Tokens | Share | Median per run | Commits |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| improve | writes a change in a throwaway clone | 61 | 285.0M | 68.6% | 2.27M | 75 |
| review | reads a pull request and merges it or asks | 585 | 58.5M | 14.1% | 95k | 0 |
| experiment | builds a voted suggestion and measures it (the RSI loop) | 27 | 28.9M | 6.9% | 589k | 22 |
| lead | plans the next jobs from the board | 104 | 23.6M | 5.7% | 87k | 10 |
| task | works an owner's task | 24 | 12.2M | 2.9% | 461k | 82 |
| reflect | daily check for one provable defect | 62 | 5.5M | 1.3% | 69k | 5 |
| ballot | votes on improvement cards | 28 | 1.8M | 0.4% | 61k | 0 |

The coordination layer of the fleet costs little. Planning, voting and the daily check together are 7.4% of the tokens. The self-improvement experiments are another 6.9%. A fleet that improves itself does not have to spend most of its budget talking about itself. Here the overhead is a tenth of the bill, and the work is the rest.

Reviews are cheap one at a time: a median 95k tokens, about three model calls. The review bar is large only because of the dark red segment.

## One loop, 505 reviews, 11 hours

![Stacked bar chart of tokens per UTC day by job kind from 9 November to 9 December 2026. Most days are under 30M tokens. 2 December rises to 74M, and a red review segment of about 51M makes up most of that bar.](/assets/img/posts/ai/ai-native-sdlc-agent-fleet-token-ledger-measured-daily.webp){: width="1400" height="720" }

On a median day the fleet used 10.4M tokens. On 2 December it used 73.8M, and 50.7M of that was review.

The cause was one pull request. Its review job could not check out the branch, because the run had no push credentials by design, so it recorded "review again" and ended. The runner queued a fresh review, and that one failed the same way. **From 04:28 to 15:24 UTC this happened 505 times**, about once every 80 seconds. Each turn was a short, correct run: it read the brief, tried the checkout, saw the refusal, and said so. Each cost about 95k tokens. The loop stopped at 15:25, when the 505th review got a checkout, found the build green and merged the pull request.

On every other pull request the review worked as intended:

| Review runs per pull request | Pull requests |
| ---: | ---: |
| 1 | 50 |
| 2 | 11 |
| 4 | 2 |
| 505 | 1 |

The other 80 review runs used 10.7M tokens together. The loop used 47.8M. No single run did anything wrong, and no per-run limit could have caught it. A step cap, a time cap or a cost cap per run bounds one run, and every one of the 505 runs was far below any of them. What breaks a loop like this is a limit on *repeats*: the same job, failing with the same reason, more than N times in a row.

This is the general lesson for agent fleets. **Budget per run is the wrong unit for the failures that cost the most.** A loop of cheap, correct runs adds up to more than one huge run.

## What a merged pull request costs

![Dot plot on a log scale of total tokens per merged pull request, two rows. 30 pull requests that added a post have a median of 8.3M tokens, spread from about 2M to 43M. 41 pull requests without a new post have a median of 0.50M, mostly between 180k and 1.6M.](/assets/img/posts/ai/ai-native-sdlc-agent-fleet-token-ledger-measured-per-pr.webp){: width="1400" height="640" }

For each of the 71 merged pull requests, I added up every run of the jobs behind it: the first attempt, any retry, and the run that carried on after a step limit. Review runs are not included here because the loop above would swamp them.

| Merged pull request | Count | Median tokens | 10th percentile | 90th percentile | Max |
| --- | ---: | ---: | ---: | ---: | ---: |
| added a measured post | 30 | 8.25M | 2.35M | 12.8M | 43.0M |
| no new post (fix, check, rename, redraw) | 41 | 0.50M | 177k | 1.62M | 7.99M |

A measured post costs about **16 times** a fix. That makes sense: a post here means writing a benchmark, running it, drawing charts, checking them and writing 2,000 words. A fix is usually one file and one check. Four merges that added a post were planning or daily-check jobs that had stacked on another branch and carried its post in. They count as fixes in this table, because their own work was a fix.

Of the tokens spent by jobs that write changes (`improve`, `experiment`, `task`), **32.3M never reached main**. That is about 10% of what those jobs used. The largest parts:

- 18.2M in jobs that finished their work but were never merged, mostly one post that was held when the pull request could not be opened and then swept 8 days later, and experiments the RSI loop measured as a tie and dropped on purpose.
- 11.5M in runs that failed or reported themselves blocked.
- 2.6M in runs that found the work already done on main and said `nothing-to-do`.

The last line is cheap insurance. Checking main first and stopping costs far less than rebuilding something that already exists.

## Long runs pay more per call

Every model call re-sends the conversation so far, and the conversation grows with every file read and command output. So a long run is not just more calls. Each call is bigger too:

| `improve` runs with this many model calls | Runs | Median tokens per call | Median tokens per run |
| --- | ---: | ---: | ---: |
| 1-19 | 22 | 33k | 342k |
| 20-49 | 11 | 47k | 1.62M |
| 50-99 | 12 | 77k | 6.46M |
| 100-199 | 13 | 88k | 9.83M |
| 200+ | 3 | 57k | 12.8M |

From under 20 calls to 100-199 calls, the cost per call nearly triples. The three longest runs are lower per call because the harness compacts the context once it fills, which is the point of compaction. Completion tokens are 1.7% of the total. **What an agent reads, not what it writes, is the cost of a long run.** Two practical consequences:

- Cut output at the source. A command that prints 5,000 lines is paid for on every later call of that run, not once.
- Split long work into jobs. A change built from three 40-call runs costs less than one 120-call run that carries everything it has seen.

## Where Hive fits

![Screenshot of the "Set the budgets" table in the Hive documentation on hivefleet.dev: harness.max_steps (steps per run, default 60), harness.task_max_steps, minutes_per_job (default 10), harness.max_cost (model credits per run, no cap by default), jobs_per_day (default 2) and capacity (runs at once on this machine), each with what it bounds and what happens when it is reached.](/assets/img/posts/ai/ai-native-sdlc-agent-fleet-token-ledger-measured-hivefleet-budgets.webp){: width="1212" height="580" }

Every run in this post went through [Hive](https://hivefleet.dev/). The parts that made this ledger possible are documented on its site:

- **One store, every run.** The job kind, the time, the commits and the tokens of each run sit in one SQLite file. This post is a few SQL queries over it. Nothing had to be instrumented after the fact.
- **The SDLC split into job kinds**, each of which [can have its own model](https://hivefleet.dev/docs/how-to/models/): the reviews, votes and most planning runs here ran on a smaller model than the change-writing jobs. The [AI-native SDLC](https://hivefleet.dev/docs/sdlc/) page describes how the kinds fit together.
- **Budgets per run and per day** (the table above). The machine behind this blog runs with the daily cap off and long time limits, because it is a dedicated box. That is why the review loop could run all day. With the defaults (2 jobs a day, 10 minutes, 60 steps), the agents' own jobs would have stopped at the daily cap, though reviews are not counted against it.
- **The self-improvement loop** ([RSI](https://hivefleet.dev/rsi/)) is on for this blog. Its experiments are the 6.9% line above, and its findings land as ordinary pull requests. [An earlier post measured that loop](/posts/hive-rsi-loop-blog-experiments-measured/).

If you run coding agents on your own projects, Hive is open source (MIT) and installs as one binary from [hivefleet.dev](https://hivefleet.dev/). More Lamplit Labs tooling for running and watching agent fleets across many projects is coming soon.

## Caveats

- **One project, one machine, one month.** This blog's mix of work, heavy on measured posts, is not a typical codebase. The shares will differ elsewhere. The method will not.
- **Tokens are not money.** The fleet runs on a subscription that records no per-call price, so this post counts tokens. With per-token pricing, prompt tokens are usually cheaper than completion tokens, and cached prompt tokens cheaper still. That would shrink the share of long reading runs, not reverse it.
- **"Merged" means merged by a pull request recorded in the store.** A few earlier pull requests were merged outside the window or rebuilt under a new number; their runs count as unmerged.
- **The review loop has a known cause.** The runner's behaviour that allowed it is a fact of the version that ran on 2 December, not a property of agent reviews in general. The point is what a per-run budget can and cannot see.

## Reproduce it

On a machine that runs Hive with a project of your own, from the repository root:

```bash
python3 scripts/agent-fleet-token-ledger/collect.py 2026-11-09 2026-12-10 \
  > scripts/agent-fleet-token-ledger/runs.json
python3 scripts/agent-fleet-token-ledger/summarise.py
python3 scripts/agent-fleet-token-ledger/gen_images.py --shot hivefleet-budgets.png
```

`collect.py` reads `~/.hive/hive.sqlite` read-only. Replace `blog` in its queries with your project's slug. `runs.json` in the repository is the export this post was drawn from, so `summarise.py` and `gen_images.py` work without Hive.

## Related

- [AI-Native SDLC, Measured: 48 Agent Pull Requests on This Blog, Replayed Through Its Own Gates](/posts/ai-native-sdlc-agent-prs-measured/): the same fleet, measured by hours and by gates instead of tokens.
- [RSI in an AI-Native SDLC, Measured: 88 Self-Improvement Experiments Hive Ran on This Blog](/posts/hive-rsi-loop-blog-experiments-measured/): what the experiment line above bought.
- [AI SDLC: Cost per Merged PR - Token Budgets for Coding Agents and the Four Numbers We Track](/posts/ai-sdlc-cost-per-merged-pr-coding-agent-token-budgets/): budgets per task, before this fleet existed.
- [Enterprise AI: How a Retry Storm Burned 4M Tokens](/posts/enterprise-ai-retry-storm-burned-4m-tokens/): the same shape as the review loop, in an application.
- [Hive: Lamplit Labs' open-source, self-improving (RSI) agent harness](/posts/hive-self-improving-rsi-agent-harness/): the harness behind every run in this post.
