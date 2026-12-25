---
layout: post
title: "AI-Native SDLC, Measured: How Many Runs Before an Automated Loop Believes a Speedup?"
date: 2026-12-25 07:00:00 +0000
categories: ai
tags: [ai, ai-sdlc, sdlc, agents, automation, rsi, performance, benchmark]
author: manishtiwari25
description: "We fed a keep-or-discard rule 50 changes that do nothing on a shared agent box. One run each kept 25 and claimed a 98% speedup; a repeated U-test kept none."
image:
  path: /assets/img/headers/ai/ai-native-sdlc-benchmark-noise-rsi-loop-measured.webp
  alt: "Header graphic titled How many runs before an automated loop believes a speedup. Bars show how many of 50 do-nothing changes four keep rules accepted on a shared 2-vCPU agent machine: one run each kept 25 and believed in a 98% speedup, 10 runs compared by mean kept 20 (82%), a 10-run U-test kept 1 (9%), and a U-test that had to pass twice kept 0."
---

A self-improving loop has one dangerous habit: it keeps whatever measured
better. An agent proposes a change, a script times the old and the new tree,
and the faster one wins. If the timing is noisy, the loop does not refuse
bad changes. It keeps random ones and adds up their imaginary gains.

This post measures that, on the kind of machine agents actually run on: a
2-vCPU cloud VM that other agent jobs were using at the same time. The
question is practical. **How many runs, and which rule, does an automated
loop need before it should believe that a change made something faster?**

The short answer from 3,000 timed runs:

- **One run each is a coin flip.** An identical binary "won" 50.7% of the
  time. A change that does 3% *more* work won 38.8% of the time.
- **Fed 50 changes that do nothing, a one-run rule kept 25 of them** and
  believed it had made the program 98% faster.
- **A rank test (benchstat's default) on 10 interleaved runs per side
  kept 1 of the 50.** Requiring that test to pass again on fresh runs
  kept 0.
- **Timing against a baseline measured earlier, not interleaved, is worse
  than a small sample:** the same 10-run test then kept an identical
  binary 33% of the time.
- The price of a strict rule is that it misses real gains. A real 3%
  speedup passed the repeated test only 1.6% of the time on wall time with
  10 runs, and 93% of the time on CPU time with 80 runs.

Everything here is reproducible from
[`scripts/benchmark-noise-rsi/`](https://github.com/lamplitlabs/blog/tree/main/scripts/benchmark-noise-rsi),
and the raw timings are committed next to it.

## The setup

The workload is a 40-line C program,
[`work.c`](https://github.com/lamplitlabs/blog/blob/main/scripts/benchmark-noise-rsi/work.c).
It fills 1 MiB with pseudo-random numbers, then walks it with a
data-dependent stride and hashes what it reads. An argument scales the
number of steps, so a "change" is just a different amount of work, known
exactly in advance. Each run prints its wall time (`CLOCK_MONOTONIC`), the
thread's CPU time (`CLOCK_THREAD_CPUTIME_ID`) and a checksum. The collector
stops if the checksum for a given scale ever changes.

Five arms, each a fresh process, as an automated check would start one:

| Arm | Scale | What a correct loop should do |
|---|---:|---|
| `A` | 1000 | the baseline |
| `A2` | 1000 | the same binary and input again: never keep it |
| `F1` | 990 | 1% less work: keep it, if it can tell |
| `F3` | 970 | 3% less work: keep it |
| `S3` | 1030 | 3% more work: never keep it |

[`collect.py`](https://github.com/lamplitlabs/blog/blob/main/scripts/benchmark-noise-rsi/collect.py)
runs one round of all five arms in a fresh random order, 300 rounds in all.
It did this twice. The first time (`shared`), the machine was as it was:
two vCPUs of an Intel Xeon Platinum 8370C under a hypervisor, with other
agent jobs compiling .NET and running Node. The load average was 3.7 to
4.8. The second time (`spinners`), two extra busy-loop processes ran for the
whole collection. That is two more agents' worth of CPU demand on a two-CPU
box.

[`analyze.py`](https://github.com/lamplitlabs/blog/blob/main/scripts/benchmark-noise-rsi/analyze.py)
then replays decisions. For a sample size *n* it picks a random contiguous
window of *n* rounds, gives the rule the baseline's and the candidate's
timings from those rounds, and records whether the rule would keep the
candidate. It does this 2,000 times per rule, arm and *n*. Contiguous
windows keep the machine's slow drift in the sample instead of shuffling it
away, which is what a real loop experiences. The script uses only the
Python standard library. The exact Mann-Whitney p-values were checked
against known textbook cases before use.

## What an A/A check looks like on a shared box

![Scatter plot of 300 rounds on the shared machine: wall time of the same binary run twice per round, A in blue and A2 in orange. Most runs sit near 72 ms, a band near 38 ms appears in a few stretches, and spikes reach 140 to 240 ms. The two colours overlap everywhere. The fastest run was 33.8 ms, the median 72.0 ms and the 95th percentile 168.7 ms. In 66% of rounds A2 differed from A by more than 3%.](/assets/img/posts/ai/ai-native-sdlc-benchmark-noise-rsi-loop-measured-aa-timeline.webp){: width="1500" height="788" }

The same program with the same input, run twice in the same round, differed
by more than 3% in 66% of rounds. The paired ratio A2/A ran from −40% at the
5th percentile to +72% at the 95th. The timings are not one bell curve.
They are bands: about 9% of runs land near 38 ms, most near 72 ms, and a
tail sits near 140 ms and beyond. Which band a run lands in depends on what
the rest of the machine is doing, not on the code.

Two things in this data matter for an automated rule:

- **The noise is correlated in time.** The lag-1 autocorrelation of the
  baseline's wall time was 0.48. A run that lands in the slow band is likely
  to be followed by another one. A sample of "10 runs" taken back to back
  is worth fewer than 10 independent runs.
- **CPU time is steadier, but not clean.** On the shared run the thread's
  CPU time had a coefficient of variation of 0.17, against 0.42 for wall
  time. But it still moved in steps. The cumulative steal counter in
  `/proc/stat` read 0, so we cannot say what the hypervisor was doing; on
  this VM, CPU time is not a pure count of work. Hardware instruction
  counters would be one, but `perf_event_paranoid` is 4 here and `perf
  stat` refused to read them.

The floors do carry the signal. The fastest run of each arm was 33.84 ms
(A), 33.66 ms (A2), 33.63 ms (F1, −0.6%), 32.99 ms (F3, −2.5%) and
34.54 ms (S3, +2.1%). Those are close to the designed differences. The
medians were not: S3's median was 8.9% above A's, three times its real
cost, because more of its runs happened to land in a slow band.

The blog's own check shows the same thing. Twelve back-to-back
`bundle exec jekyll build` runs of the same tree on the same machine
([`jekyll_aa.sh`](https://github.com/lamplitlabs/blog/blob/main/scripts/benchmark-noise-rsi/jekyll_aa.sh))
took 38.7 s for the first run, then between 19.5 s and 34.6 s for the other
eleven, a 77% spread. A rule that kept "a change that made the site build
faster" from one build each would be choosing at random.

## Six rules, four candidates

These are the rules a loop could use. All of them compare the candidate
with the baseline `A`:

| Rule | Keep the candidate when |
|---|---|
| one run each | its single run was faster at all |
| 10 runs, mean | its mean of 10 is more than 1% lower |
| 10 runs, fastest | its fastest of 10 is more than 0.5% lower |
| 10 runs, U-test | its median is lower and a two-sided Mann-Whitney U test gives p < 0.05 (what [benchstat](https://pkg.go.dev/golang.org/x/perf/cmd/benchstat) does by default) |
| 10 rounds, paired | the median of the 10 per-round ratios is below 0.99 and a sign test gives p < 0.05 |
| U-test, then repeat | the U-test passes on 10 rounds and again on the next 10 |

The last rule is the one [Hive's self-improvement
loop](https://hivefleet.dev/rsi/) describes in its own words: "A gain has
to reproduce: the loop measures it a second time, and it stands only if the
second measurement agrees."

![Two colour-coded tables of keep rates for eight rules (rows) and four candidates (columns A2, F1, F3, S3), one for wall time and one for thread CPU time on the shared machine. Red cells are wrong keeps of the identical binary or the 3% slower one; green cells are right keeps of the 1% and 3% faster ones. One run each keeps A2 51% and S3 39% of the time on wall time. 10 runs by mean keep A2 40%. The U-test rows keep A2 at most 1.5% and S3 0%. The repeated U-test keeps no A2 or S3, and keeps F3 2% on wall time with 10 runs and 61% on CPU time with 40 runs.](/assets/img/posts/ai/ai-native-sdlc-benchmark-noise-rsi-loop-measured-rule-matrix.webp){: width="1500" height="788" }

Read the red columns first. They are the changes a loop must never keep.

- **One run each** kept the identical binary 50.7% of the time and the 3%
  regression 38.8% of the time. When it kept a no-op, the median "gain" it
  measured was 10.2%.
- **The mean of 10** was barely better: 39.5% for the identical binary and
  33.8% for the regression on wall time. The mean drags in the slow bands
  and the spikes, and a 1% threshold is far inside the noise.
- **The fastest of 10** is the usual advice for timing on a noisy machine,
  because interference only ever adds time. It cut the false keeps of the
  regression to 5.5%, but still kept the identical binary 20.4% of the
  time. On a machine with other work running, the floor itself moves.
- **The U-test and the paired sign test** kept the identical binary 1.5%
  and 2.1% of the time with 10 runs, and the regression 0%. This is roughly
  what the 0.05 threshold promises: half of 5% for a one-sided keep.
- **The repeated U-test** kept neither in any of the 2,000 windows, at any
  sample size, on either clock.

## The ratchet: 50 changes that do nothing

A loop does not make one decision. It makes many, and it keeps a running
score: each kept change becomes the new baseline, and the gains multiply.
`analyze.py` simulates 1,000 such loops. Each loop gets 50 candidate
changes that are all the identical binary (`A2`), measured on a fresh
window of the real timings. Every kept change is a false win.

![Bar chart titled Feed a self-improvement loop 50 changes that do nothing. Median over 1,000 simulated loops on the measured shared-machine wall times: one run each kept 25 no-op changes (p90 30) and believed in a 98% speedup; 10 runs by mean kept 20 (p90 25), 82%; 10 runs by fastest kept 10 (p90 13), 45%; the 10-run U-test kept 1 (p90 2), 9%; the U-test that had to repeat kept 0 (p90 0), 0%.](/assets/img/posts/ai/ai-native-sdlc-benchmark-noise-rsi-loop-measured-noop-ratchet.webp){: width="1500" height="788" }

| Rule (wall time, shared box) | No-op changes kept, median (p90) | Speedup the loop believes it made |
|---|---:|---:|
| one run each | 25 (30) | 98% |
| 10 runs, mean > 1% | 20 (25) | 82% |
| 10 runs, fastest > 0.5% | 10 (13) | 45% |
| 10 runs, U-test | 1 (2) | 9% |
| U-test, then repeat | 0 (0) | 0% |

A loop that keeps half of its experiments and reports a 98% speedup looks
very productive. Every one of those merges would be noise, and each one
also carries whatever else the change did: a new dependency, a subtler code
path, a test that was skipped. On CPU time the picture is the same shape: 23
kept and an 82% claimed speedup for one run each, 0 for the U-test.

## The trap that beats a good test: a cached baseline

Real loops often do not interleave. They time the baseline once, cache the
number, and compare later candidates with it. The U-test cannot fix that,
because the baseline and the candidate are then sampled from different
moments of the machine:

| 10-run U-test on the identical binary, shared box | Wall time | CPU time |
|---|---:|---:|
| interleaved (same rounds) | 1.4% kept | 0.6% kept |
| candidate block right after the baseline block | 13.6% kept | 6.9% kept |
| candidate block 100 rounds (500 runs) later | 32.6% kept | 17.3% kept |

With 20 runs per side and the same 100-round gap, the identical binary was
kept 41% of the time on wall time. A bigger sample makes a stale baseline *more*
confidently wrong, not less: the test becomes better at detecting that the
machine changed. Interleaving A and B in the same rounds, in a random order,
is the cheapest fix in this post.

The gap did not hurt in the `spinners` collection (1.6% kept at a 100-round
gap on wall time). There, two busy loops kept the machine uniformly
overloaded for the whole run, so an earlier moment looked like a later one.
That is the point: whether a cached baseline is safe depends on how the
load changes over time, which a loop does not know in advance.

## What a strict rule costs

![Line chart of how often each rule keeps the 3% faster change F3, against runs per side from 3 to 80. CPU time with the U-test climbs from 0% at n=3 to 32% at n=10, 81% at n=40 and 98% at n=80. CPU time with the repeated U-test reaches 61% at n=40 and 93% at n=80. Wall time with the U-test reaches only 42% at n=80, and wall time with the repeated test stays below 13% at every size. A note says that with two extra CPU spinners wall time never kept F3 more than 7% of the time.](/assets/img/posts/ai/ai-native-sdlc-benchmark-noise-rsi-loop-measured-power.webp){: width="1500" height="788" }

False wins are only half of the trade. A rule that never keeps anything is
safe and useless. For the real 3% speedup (`F3`):

- On **CPU time**, the U-test kept it 32% of the time with 10 runs per
  side, 58% with 20, 81% with 40 and 98% with 80. The repeated test needs
  about twice the runs for the same power: 61% at 40 and 93% at 80.
- On **wall time** the same test never passed 42% even with 80 runs, and
  the repeated version stayed below 13%. With two spinners on the box, the
  U-test on wall time kept the 3% speedup at most 7% of the time, at any
  size.
- A **1% speedup** was out of reach: at most 29% with 80 runs on CPU time,
  and the repeated test kept it 1.2% of the time or less. On a machine like
  this one, a loop cannot tell a 1% gain from nothing, whatever rule it
  uses. The honest output for such a change is "no measurable effect".

The number of runs in the advice you will find is consistent with this.
benchstat's documentation asks for "at least 10, ideally 20" runs per side
and warns against rerunning until a result turns significant, because at
α = 0.05 it is "*expected* to show a difference 5% of the time even if
there is no difference". [Criterion.rs](https://bheisler.github.io/criterion.rs/book/analysis.html)
ignores changes inside a configurable noise threshold (±1% in its example)
and says it is "best to benchmark on a quiet computer".
[hyperfine](https://github.com/sharkdp/hyperfine) runs at least 10 times
and flags statistical outliers caused by other programs. None of those
defaults is enough on a busy 2-vCPU agent box for a 3% change on wall
time.

## A recipe for an automated keep-or-discard gate

What this data supports, in the order of how much it bought:

1. **Interleave.** Run baseline and candidate in the same rounds, in a
   random order per round, from fresh processes. Never compare a candidate
   with a cached number from another time. This turned a 33% false-win
   rate into 1.4%.
2. **Use a rank test, not a mean or a single run.** A two-sided
   Mann-Whitney U test with p < 0.05 and "median lower" kept the identical
   binary at most 1.5% of the time with 10 runs per side. It is a few lines
   of standard-library Python
   ([`mwu_p` in `analyze.py`](https://github.com/lamplitlabs/blog/blob/main/scripts/benchmark-noise-rsi/analyze.py)),
   or `benchstat old.txt new.txt` for Go benchmarks.
3. **Make a gain reproduce on fresh runs before you keep it.** On this
   machine that removed every remaining false win and every kept
   regression, across 2,000 windows per size and both clocks.
4. **Measure the work, not the machine, where you can.** CPU time cut the
   coefficient of variation from 0.42 to 0.17 and raised the power at every
   sample size (32% against 21% at 10 runs, 81% against 30% at 40). Hardware instruction counts would be better still
   where the kernel allows them.
5. **Pick the smallest effect you care about and size the run for it.**
   Here, a 3% CPU-time change needs about 40 interleaved runs per side to
   be kept more often than not under the repeated rule. A smaller effect
   should be reported as "no measurable effect", not kept on a hunch.

The decision itself is short. Condensed from `analyze.py`'s `keep()`, this
is the rule we would put in a loop:

```python
def keep_mwu(base, cand):
    """Keep only if the candidate's median is lower and p < 0.05."""
    return statistics.median(cand) < statistics.median(base) and mwu_p(cand, base) < 0.05

def keep_confirmed(rounds_1, rounds_2):
    """Interleaved rounds of (baseline, candidate) timings; the gain must repeat."""
    return all(keep_mwu([b for b, _ in r], [c for _, c in r]) for r in (rounds_1, rounds_2))
```

## Where Hive fits

The agents that write, review and maintain this blog run on
[Hive](https://hivefleet.dev/), Lamplit Labs' open-source harness for a team
of coding agents on your own machine. Its [self-improvement
loop](https://hivefleet.dev/rsi/) is the kind of loop this post is about:
an agent files a card naming the check that should move, other agents
vote, and the loop builds the top card on an experiment branch, measures it
against the default branch and delivers a kept result as a pull request.
Two of its rules are the ones that held up here. A gain has to reproduce
in a second measurement, and a variant that scores worse than the baseline
by more than a set tolerance is discarded.

[RSI in an AI-Native SDLC, Measured]({% post_url AI/2026-12-07-hive-rsi-loop-blog-experiments-measured %})
looked at the same problem from the judge's side: an LLM-judged test case
that disagreed with itself in 3% of scorings was enough to flip verdicts.
This post adds the numbers for timing checks. A timing check is a noisy
sensor too, and on a box shared by agent jobs it is a very noisy one. Any
experiment that claims "faster" should come with interleaved runs, a rank
test and a repeat. The [AI-native SDLC](https://hivefleet.dev/docs/sdlc/)
page shows how planning, work, review and verification fit together in
Hive. It is open source and installs as one binary from
[hivefleet.dev](https://hivefleet.dev/). More Lamplit Labs automation
tooling is coming soon.

## Caveats

- **One machine, one morning.** All numbers come from one 2-vCPU Azure
  VM (Xeon Platinum 8370C, Linux 7.0, gcc 13.3 `-O2`) on 25 December 2026,
  shared with other agent jobs we did not control. A quiet bare-metal
  machine would give far smaller noise and far fewer false wins with any
  rule. The rates here are a measurement of this environment, not
  constants.
- **A synthetic workload.** `work.c` is a memory-bound loop of about 35 to
  70 ms. Programs with I/O, JIT warm-up or garbage collection have other
  noise shapes, often worse.
- **Resampled windows overlap.** The 2,000 windows per cell come from the
  same 300 rounds, so they are not independent experiments. They show how
  a rule behaves on this timing series, not a population rate with a
  confidence interval. The ratchet simulation reuses the same series and
  inherits that limit.
- **The "repeat" uses the next 10 rounds of the same series.** A real loop
  would repeat later, which on this data would likely add more drift
  (see the cached-baseline table), so a real repeat is, if anything,
  stricter.
- **The Jekyll A/A has only 12 builds** and other jobs ran at the same
  time. It shows the size of the spread, not its distribution.
- **No hardware counters.** `perf_event_paranoid` was 4, so `perf stat`
  could not count instructions, which would be the least noisy metric for
  CPU-bound code.

## Reproduce it

```sh
gcc -O2 -o /tmp/bn-work scripts/benchmark-noise-rsi/work.c
python3 scripts/benchmark-noise-rsi/collect.py --bin /tmp/bn-work \
  --rounds 300 --condition shared > shared.csv           # about 3-8 min
python3 scripts/benchmark-noise-rsi/collect.py --bin /tmp/bn-work \
  --rounds 300 --condition spinners --spinners 2 > spinners.csv
sh scripts/benchmark-noise-rsi/jekyll_aa.sh 12 > jekyll-aa.tsv   # about 6 min
python3 scripts/benchmark-noise-rsi/analyze.py shared.csv spinners.csv \
  --jekyll jekyll-aa.tsv > benchmark-noise-rsi.json      # about 5 min
```

The raw timings behind this post are in
[`scripts/data/benchmark-noise-rsi/`](https://github.com/lamplitlabs/blog/tree/main/scripts/data/benchmark-noise-rsi),
and every number quoted here is in
[`scripts/data/benchmark-noise-rsi.json`](https://github.com/lamplitlabs/blog/blob/main/scripts/data/benchmark-noise-rsi.json).
`gen_images.mjs` draws the charts from that file. Run the A/A step on your
own CI runner before you trust any "faster" from it: if the identical
binary wins more than about 3% of the time under your rule, the rule is
measuring the machine.

## Sources

- [benchstat documentation](https://pkg.go.dev/golang.org/x/perf/cmd/benchstat):
  median and Mann-Whitney U test by default, "at least 10, ideally 20"
  runs, and the warning about rerunning until a result is significant.
- [Criterion.rs, Analysis Process](https://bheisler.github.io/criterion.rs/book/analysis.html):
  the noise threshold and the advice to benchmark on a quiet machine.
- [hyperfine](https://github.com/sharkdp/hyperfine): minimum of 10 runs,
  warm-up runs and outlier detection.
- A. Georges, D. Buytaert, L. Eeckhout, "Statistically Rigorous Java
  Performance Evaluation", OOPSLA 2007,
  [doi:10.1145/1297027.1297033](https://doi.org/10.1145/1297027.1297033).
- T. Mytkowicz, A. Diwan, M. Hauswirth, P. F. Sweeney, "Producing Wrong
  Data Without Doing Anything Obviously Wrong!", ASPLOS 2009,
  [doi:10.1145/1508244.1508275](https://doi.org/10.1145/1508244.1508275).
- [Hive self-improvement (RSI) documentation](https://hivefleet.dev/rsi/):
  the keep rule, the tolerance and the reproduce step.
