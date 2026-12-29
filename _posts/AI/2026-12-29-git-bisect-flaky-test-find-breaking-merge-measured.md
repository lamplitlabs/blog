---
layout: post
title: "AI-Native SDLC, Hands-On: Find the Merge That Broke Main When the Test Is Flaky"
date: 2026-12-29 06:00:00 +0100
categories: ai
tags: [ai, ai-sdlc, sdlc, agents, automation, git, ci, testing, python, benchmark]
author: manishtiwari25
description: "git bisect trusts every test result, so a flaky test makes it blame the wrong merge. We measured how often, and compare a one-line fix with a small script."
image:
  path: /assets/img/headers/ai/git-bisect-flaky-test-find-breaking-merge-measured.webp
  alt: "Header graphic titled Find the merge that broke main when the test is flaky. A bar chart of 100 git bisect runs over the same 48 changes: 30 name the right one, and the other 70 are spread over 20 wrong ones."
---

Main is red. Forty-eight changes have landed since it was last known to be
green, many of them written by agents. `git bisect` can find the one that
broke it in about six test runs, if the test tells the truth every time.

We took a real broken merge from this blog's history and made the check fail
one time in five for no reason. `git bisect` then named the right merge in 30
of 100 attempts. In the other 70 it blamed 20 different innocent changes, and
nothing in its output said that it was unsure.

The short version:

- **If good commits sometimes fail, retry inside the bisect.** Calling a commit
  good as soon as one of five tries passes gave the right answer 100 times out
  of 100. It is one line of shell.
- **If the bug itself only shows sometimes, that same line makes things
  worse.** You need the opposite loop.
- **If both happen, or you do not know which, measure first.** A 154-line
  script below does that, and keeps testing until it is 99% sure. It
  costs more test runs.

## See it happen

[`demo.sh`](https://github.com/lamplitlabs/blog/blob/main/scripts/flaky-bisect/demo.sh)
builds a small repository with 64 changes and puts a bug in change 41. Its test
catches the bug every time, but also fails 20% of the time with a made-up
timeout. The demo runs `git bisect` eight times, then our script once:

![Terminal output of demo.sh. Eight runs of git bisect on the same repository name change 41 six times, change 40 once and change 23 once. flakebisect.py measures 4 failures in 20 on the good commit and 20 in 20 on the bad one, then names change 41 with 99.3% after 18 more runs.](/assets/img/posts/ai/git-bisect-flaky-test-find-breaking-merge-measured-demo.webp){: width="1500" height="582" }

Your output will differ from run to run. To try it, you need Git and Python 3:

```sh
git clone https://github.com/lamplitlabs/blog
cd blog
sh scripts/flaky-bisect/demo.sh
```

## Why one false failure is enough

`git bisect` halves the range after each result and never looks back. If a good
commit fails by accident, the search moves to the older half. The real culprit
is no longer in the range, so every later test is wasted.

This also means the mistakes point in one direction:

- When **good commits sometimes fail**, a wrong answer is always too old.
- When **the bug sometimes passes**, a wrong answer is always too new.

Every wrong answer from plain `git bisect` in our simulations of these two
cases followed that rule. If you doubt a bisect result, it tells you which side
to look at.

## A real break, replayed

On 26 November, [pull request #83](https://github.com/lamplitlabs/blog/pull/83)
left this blog with two posts at the same web address. We described how that
happened in
[an earlier post]({% post_url AI/2026-12-02-ai-native-sdlc-agent-prs-measured %}).
It makes a good test case, because the right answer is known.

The rule is a few lines of shell that read the list of files in a commit. We
searched the 48 changes to main up to the broken one, 42 pull request merges and
6 direct commits, 100 times with each method. The break is real; the 20% flake
is one we added.

![Three bar charts of which change was blamed in 100 searches. git bisect run is right 30 times and scatters the rest over older changes. git bisect run with up to 5 tries per change is right 100 times. flakebisect.py is right 99 times.](/assets/img/posts/ai/git-bisect-flaky-test-find-breaking-merge-measured-replay.webp){: width="1500" height="900" }

| Method | Right | Test runs |
| --- | ---: | ---: |
| `git bisect` | 30% | 5.2 |
| with 5 tries | 100% | 6.2 |
| `flakebisect.py` | 99% | 50.7 |

Test runs are the average per search. "With 5 tries" means up to five tries per
change, stopping at the first pass.

Retrying is cheap here because the culprit is the newest change in the range.
Every commit the search visits is good, and a good commit usually passes on the
first try. With the culprit at a random place among 64 commits, five tries cost
18.6 runs on average.

## The one-line fix, and when it backfires

For a test that sometimes fails on good code, put the retries in the bisect
command. `GOOD` is a commit where the test was fine:

```sh
git bisect start --first-parent HEAD GOOD
git bisect run sh -c 'for i in 1 2 3 4 5; do npm test && exit 0; done; exit 1'
git bisect reset
```

For a bug that shows only sometimes, such as a race condition, turn it around.
One failure is enough to call the commit bad:

```sh
git bisect run sh -c 'for i in 1 2 3 4 5; do npm test || exit 1; done'
```

Two details matter:

- **`--first-parent`** keeps the search on the commits of main itself. Without it,
  Git named a merge commit inside the branch of pull request #83. That was
  also correct, but the pull request is what you would revert.
- **Exit code 125** tells `git bisect run` that
  [a commit cannot be tested](https://git-scm.com/docs/git-bisect#_bisect_run),
  for example because it does not build. These short loops turn it into an
  ordinary failure. Build first and return 125 yourself if that can happen.

Picking the wrong loop is worse than not retrying at all. We simulated 2,000
searches for each point below:

![Two line charts of how often the right commit is found among 64. When good commits sometimes fail, accepting one pass in 5 tries and flakebisect.py stay near 100% up to a 30% flake, while plain git bisect falls to 38%. When the bug sometimes passes, the same retry falls to 4% at a 70% bug, and only flakebisect.py stays above 85% down to a 20% bug.](/assets/img/posts/ai/git-bisect-flaky-test-find-breaking-merge-measured-strategies.webp){: width="1500" height="860" }

Even a small flake matters. At 5%, plain `git bisect` was wrong in 14% of the
searches. If the bug showed up in 70% of runs, the "one pass is good" loop found
the right commit in only 4% of them, against 38% for plain `git bisect`.

## When you do not know which one you have

[`flakebisect.py`](https://github.com/lamplitlabs/blog/blob/main/scripts/flaky-bisect/flakebisect.py)
starts by measuring. It runs the test 20 times on the good commit and 20 times
on the bad one, and then searches with those two failure rates in mind:

```sh
python3 flakebisect.py GOOD HEAD -- sh -c 'npm ci || exit 125; npm test'
```

The test runs in a temporary worktree, so your checkout stays as it is. A fresh
worktree has no installed packages, which is why the command starts with
`npm ci`.

It never rules a commit out. It keeps a probability for each one, tests the
commit whose result should teach it the most, and updates the probabilities.
A surprising result costs a few more runs instead of ending the search in the
wrong place:

![Four stages of one search over 48 commits where commit 31 is the culprit. After run 1 the candidates are commits 28 to 48. False failures of commit 30 at runs 5, 7 and 8 push the belief to commit 30 at 98%. More tests correct it, and after run 14 commit 31 stands at 99%.](/assets/img/posts/ai/git-bisect-flaky-test-find-breaking-merge-measured-belief.webp){: width="1500" height="900" }

In this example two more false failures put 98% on the wrong commit. The limit
is 99%, so it kept testing and recovered. The bars in each panel are scaled to
the tallest one.

The heart of it is Bayes' rule, in a few lines:

```python
def update(belief, i, failed, false_fail, false_pass):
    if_bad = 1 - false_pass if failed else false_pass
    if_good = false_fail if failed else 1 - false_fail
    new = [b * (if_bad if k <= i else if_good) for k, b in enumerate(belief)]
    total = sum(new)
    return [b / total for b in new]
```

The idea is not ours. Google published
[Flake Aware Culprit Finding](https://research.google/pubs/flake-aware-culprit-finding/)
and studied it on more than 13,000 test breakages.
[`git_bayesect`](https://github.com/hauntsaninja/git_bayesect) is an installable
tool built on the same principle. We have not compared our script with either.

### What it costs

This is how often each method was right among 64 commits, in percent, with the
average number of test runs in brackets. "Loop" is the better of the two
five-try loops, "script" is `flakebisect.py` with its 40 measuring runs
included, and plain `git bisect` always takes 6 runs. The first column says how
often good commits fail and how often the bug shows, also in percent:

| Flake / bug | Plain | Loop | Script |
| --- | ---: | ---: | ---: |
| 20 / 100 | 52 | 100 (19) | 99.6 (55) |
| 0 / 50 | 19 | 91 (21) | 98 (72) |
| 0 / 20 | 5 | 35 (23) | 86 (184) |
| 5 / 50 | 15 | 45 (21) | 96 (90) |

For the first row, use the loop. The script earns its extra runs when the bug
itself is unreliable. If you already know the rates, for example from CI
history, `--rates 0.2,0` skips the measuring: the first row then takes 12 runs
instead of 55.

## Hand the result to an agent

The script exits with 0 only when it is sure enough, and with 2 when it is not.
That makes it usable as a step before an agent starts:

```sh
if python3 flakebisect.py --json GOOD HEAD -- sh -c 'npm ci || exit 125; npm test' > result.json; then
  culprit=$(python3 -c 'import json; print(json.load(open("result.json"))["commit"])')
  git switch -c revert-culprit
  git revert --no-edit -m 1 "$culprit"     # -m 1 is for merges only
fi
```

Then check the revert the same way you found the problem: with repeated runs.
On our replay, the rule failed 20 of 20 times on the broken merge and 5 of 20
after the revert. That is the flake we had added, and the break was gone. One
failed run after the revert would have looked like the break was still there.

We build [Hive](https://hivefleet.dev), a harness for coding agents. It can
[run a check script on a schedule](https://hivefleet.dev/docs/sdlc/) against the
default branch and queue one job when the check fails. We have not connected
this search to it. It would fit in front of that job, so the agent starts from
one suspect change instead of 48.

## Limits

- **Flakes must be independent.** If a service is down for ten runs in a row,
  retrying right away asks the same broken service again. With flakes lasting
  ten runs on average, the five-try loop was right in 79% of the searches and
  our script in 85%. Leave time between tries if your flakes come in bursts.
- **99% is only as good as the measured rates.** Twenty runs give a rough
  estimate. When the bug showed in 30% of runs, the script was right 94% of the
  time. Using `--calibrate 100` raised that to 98.7%, for 249 runs instead of
  112.
- **It assumes one lasting break.** If the bug was fixed and came back, or the
  flake rate changed along the way, the answer can be wrong. We hit this
  ourselves with a range that ended after the repair. With the 20% flake, the
  script found the culprit in 15 of 100 searches, named a wrong change in 8 and
  gave no answer in 77. Make sure that `BAD` really is broken.
- **The accuracy figures are mostly simulated.** The replay is one real break
  with a synthetic flake, in one repository.

The scripts and raw results are in
[`scripts/flaky-bisect`](https://github.com/lamplitlabs/blog/tree/main/scripts/flaky-bisect)
and
[`scripts/data/flaky-bisect`](https://github.com/lamplitlabs/blog/tree/main/scripts/data/flaky-bisect).
