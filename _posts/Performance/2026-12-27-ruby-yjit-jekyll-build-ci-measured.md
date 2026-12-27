---
layout: post
title: "Ruby YJIT on a Jekyll Build, Measured"
date: 2026-12-27 06:00:00 +0100
categories: performance programming
tags: [ruby, jekyll, performance, benchmark, build-performance, ci, static-site, github-pages, apple-silicon]
author: manishtiwari25
description: "One environment variable cut this blog's cold Jekyll build by 21% and its warm build by 26% on an M2 Pro. Below about 40 posts, YJIT made it slower."
image:
  path: /assets/img/headers/performance/ruby-yjit-jekyll-build.webp
  alt: "Header chart for Ruby YJIT on a Jekyll build of 238 posts on an Apple M2 Pro with Ruby 3.3.5. Median wall time of 8 paired rounds: cold build 17.3 s with the interpreter and 13.5 s with YJIT, 21% less time; warm build 14.6 s and 11.0 s, 26% less time. Both produce the same HTML."
---

Ruby 3.3 ships with a JIT compiler, YJIT, and leaves it off. This blog is built
by Ruby, 238 posts at a time, on every push. So the question is simple: does
turning YJIT on make `jekyll build` faster, or does the process end before the
compiler has paid for itself?

```bash
RUBY_YJIT_ENABLE=1 bundle exec jekyll build
```

On an Apple M2 Pro with Ruby 3.3.5 and Jekyll 4.4.1:

- A **cold** build (no `.jekyll-cache`) took **21% less time**: 17.3 s became 13.5 s.
- A **warm** build took **26% less time**: 14.6 s became 11.0 s.
- The HTML was the same. All 1,444 output files matched once the build timestamp was masked.
- On a **small site it was slower**. With 1 to 15 posts YJIT cost 13% to 31% more time. It broke even at about 40 posts.

YJIT won all 16 paired comparisons in the main table below.

## How it was measured

Each round builds the site with the interpreter and with YJIT, in random order.
Both use the same command line; only environment variables differ. The percentages
are the median of the per-round ratios, so they can differ slightly from dividing
the two median times.
`/usr/bin/time -l` supplies wall time, CPU time, peak memory and cycles.

This Mac also runs other jobs. The script therefore waits before every timed
build until the 1-minute load average is below 7 on 12 cores. It cannot stop a
job from starting halfway through a build, and in the main table that shows:

| Build | Interpreter, median (range) | YJIT, median (range) | Time ratio, median (range) | CPU cycles ratio |
| --- | --- | --- | --- | --- |
| Cold | 17.30 s (16.00-29.62) | 13.50 s (12.58-16.38) | 0.79 (0.50-0.85) | 0.79 |
| Warm | 14.59 s (13.79-23.93) | 10.97 s (10.40-12.92) | 0.74 (0.47-0.86) | 0.75 |

The best rounds, where YJIT looks twice as fast, are rounds where something else
slowed the interpreter down. Ignore them. The medians are supported by the cycle
counts, and by a later, quieter run of the warm build in which every round fell
between 0.73 and 0.79.

Peak memory was a median 7% higher cold and 13% higher warm, but single rounds
ranged from 18% lower to 27% higher. I would not claim more than "no large
change" from that.

Why it works at all: one separate build with `--yjit-stats=quiet` reported that
99.7% of the Ruby instructions ran in compiled code, after compiling 1,710
methods and blocks. Rendering took 96% of the CPU time spent in Jekyll's build
phases in that run. It is the same Liquid and Markdown code over and over, for every page.

## Small sites lose

A JIT compiler spends time up front and earns it back by running the compiled
code many times. A small site ends before that happens. To find the crossover I
built only the newest N posts of this blog, cold, six rounds each. Links to posts
that were left out were replaced by a fixed link, because Jekyll stops on them:

![Dot chart of cold Jekyll build time with YJIT relative to the interpreter for the newest 1, 5, 15, 40, 100 and 238 posts. The median ratio is 1.31, 1.27, 1.13, 0.99, 0.88 and 0.79, so YJIT is slower up to 15 posts, level at 40 and faster from 100.](/assets/img/posts/performance/ruby-yjit-jekyll-build-scale.webp){: width="1500" height="788" }
*Ratio of cold build times, YJIT to interpreter. Above 1.0, YJIT is slower.*

The losses are small in seconds: about 1.1 s became 1.4 s for one post. The point is
the shape. If your blog has a dozen posts, leave YJIT off. The crossover depends
on how heavy your theme is, so treat 40 as this site's number and not as a rule.

## Where you switch it on barely matters

`RubyVM::YJIT.enable` turns YJIT on from Ruby code. The
[YJIT documentation](https://github.com/ruby/ruby/blob/v3_3_5/doc/yjit/yjit.md)
suggests calling it after an application has booted, so that boot-only code is
never compiled. I tried three places on the warm build, eight rounds each:

| YJIT starts | Median build | Ratio to interpreter |
| --- | --- | --- |
| never | 13.84 s | 1.00 |
| at boot, `RUBY_YJIT_ENABLE=1` | 10.49 s | 0.76 |
| when plugins load | 10.23 s | 0.74 |
| just before the render phase | 10.20 s | 0.74 |

Starting late saved another 2% to 3%. That is real for the render variant, which
beat the boot variant in all eight rounds, but it is a quarter of a second. The
useful part is that a one-line plugin works as well as the variable:

```ruby
# _plugins/yjit.rb
RubyVM::YJIT.enable if defined?(RubyVM::YJIT) && RubyVM::YJIT.respond_to?(:enable)
```

Everyone who builds the site then gets YJIT without having to remember a
variable. The guard keeps Rubies without YJIT, or older than 3.3, working.

Tuning did not help either. I ran `--yjit-call-threshold`, the number of calls
before a method is compiled, at 2, 5, 10, 60, 120 and 500 against the default of
30. Every median landed within 4% of the default. Leave it alone.

## A different flag costs more than you think

This one can spoil a benchmark. Jekyll stores its whole configuration in
`.jekyll-cache` and clears the cache when the configuration changes
([`clear_if_config_changed`](https://github.com/jekyll/jekyll/blob/v4.4.1/lib/jekyll/cache.rb)).
Command-line options are part of that configuration. So a build with one extra
flag is not a warm build, even if no file changed.

Four builds in a row, all with YJIT, five rounds:

![Bar chart of four Jekyll builds in a row with YJIT on and no file changed. Build 1, plain: 10.4 s. Build 2, with --future added: 12.6 s, cache cleared. Build 3, --future again: 10.6 s. Build 4, plain again: 12.8 s, cache cleared.](/assets/img/posts/performance/ruby-yjit-jekyll-build-trap.webp){: width="1500" height="788" }
*Only the flag changes between these builds.*

Each switch costs about two seconds here, more than half of what YJIT saves on a
warm build. This repository's test script builds with `--future` and the deploy
does not, so running them in turn throws the cache away every time. Two things
follow:

- When you benchmark Jekyll, give every variant exactly the same command line.
  Otherwise one of them builds cold and you measure the cache.
- When two scripts build the same site with different flags, give each its own
  cache. Jekyll 4.4.1 has no command-line option for that, but it has a
  `cache_dir` setting. Put it in a second config file:

```bash
echo "cache_dir: .jekyll-cache-test" > _config.test.yml
bundle exec jekyll build --future --config _config.yml,_config.test.yml
```

An environment variable is not part of the configuration, so turning YJIT on
does not clear the cache.

## What this means for CI

The deploy workflow of this blog starts from a clean checkout and does not
restore `.jekyll-cache`, so the cold number is the one that applies. The change
is one more line in the build step's `env`:

```yaml
- name: Build site
  run: bundle exec jekyll build
  env:
    JEKYLL_ENV: production
    RUBY_YJIT_ENABLE: "1"
```

I have **not** measured this on a GitHub-hosted runner. Those are different
machines from a Mac laptop, so expect a different percentage. Check first that
the Ruby you get has YJIT compiled in: `ruby --yjit -v` must print `+YJIT`. Then
compare the build step's time over several runs, because one run on a shared
machine proves little.

The link checker gains less. `html-proofer` over the built site went from 12.07 s
to 11.16 s, 8% less, in eight out of eight rounds.

## Decision

- **About 100 posts or more:** turn it on. It is one variable, the output is the
  same, and it saved this site about 3.5 s per build.
- **A few dozen posts:** measure, or do not bother.
- **A dozen posts or fewer:** leave it off.
- **Before any of that:** look for wasted work. Removing
  [278 git subprocesses from one plugin hook](/posts/jekyll-build-time-git-lastmod-hook/)
  took this blog's build from 8.0 s to 3.3 s in October, when it had 139 posts.

## Limits

- One machine, one site, one Ruby version. Newer Rubies have a newer YJIT.
- The main table is not my first pass. An earlier one, 12 rounds with a looser
  load check, gave median time ratios of 0.81 cold and 0.70 warm, and in one of
  its 24 comparisons YJIT was slower. I replaced it because builds had started
  at loads up to 21. Its cycle ratios, 0.79 and 0.73, agree with the table. A
  second pass was stopped partway to add the stricter check.
- The site grows, so its build times today are not comparable with older posts.
- The main tables come from 26 December 2026. The working copy with those files
  was lost after the run, and I restored them from the rows the script had
  printed. Every row and every column used here survived. The data folder's
  README says which files that affects.

## Run it yourself

The scripts are written for macOS. The work directory must be outside the
repository. The timed experiments took me 78 minutes, including the
waits for a quiet machine.

```bash
python3 scripts/jekyll-yjit/bench.py /tmp/yjit-work   # raw rows -> scripts/data/jekyll-yjit/
python3 scripts/jekyll-yjit/summarise.py              # -> scripts/data/jekyll-yjit.json
python3 scripts/jekyll-yjit/gen_images.py             # the charts
```

*Baseline, one change, paired rounds, then a decision: the self-improvement (RSI) loop in [**Hive**](https://hivefleet.dev/), Lamplit Labs' open-source agent harness for AI-native software delivery, works the same way. An agent proposes a change and a check measures it. This post was written and measured as a Hive job.*

## Related posts

- [Why This Jekyll Blog Took 8 Seconds to Build: 278 Git Subprocesses in One Plugin Hook](/posts/jekyll-build-time-git-lastmod-hook/): the bigger win on the same build.
- [Jekyll Site Performance Audit](/posts/jekyll-site-performance-audit/): what the reader's browser pays for, after the build.
- [Benchmark Noise in an RSI Loop, Measured](/posts/ai-native-sdlc-benchmark-noise-rsi-loop-measured/): why the rounds here are paired.
- [Build Caches for Agent Clones in Rust and Go, Measured](/posts/ai-native-sdlc-build-cache-agent-clones-rust-go-measured/): the same cold and warm question for compilers.
