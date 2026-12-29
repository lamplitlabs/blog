#!/usr/bin/env python3
"""Compare ways to find the first bad commit with an unreliable test. Standard library only, about three minutes.

    python3 simulate.py > ../data/flaky-bisect/simulation.json

Every trial draws a random first bad commit. "flake" is how often the test fails
on a good commit, "shows" how often it fails on a bad one.

  bisect       git bisect, one run per commit
  retry-5      git bisect, a commit is good as soon as one of 5 runs passes
  repeat-5     git bisect, a commit is bad as soon as one of 5 runs fails
  flakebisect  flakebisect.py; its 20 + 20 runs to measure the flake are counted
  known-rates  flakebisect.py --rates with the true rates
  measure-100  flakebisect.py --calibrate 100 (hard cases only)
"""
import json
import random
import sys

from flakebisect import known, rate, search

TRIALS = 2000


def bisect(count, test):
    lo, hi = 0, count - 1               # the first bad commit is in lo..hi
    while lo < hi:
        mid = (lo + hi) // 2
        lo, hi = (lo, mid) if test(mid) else (mid + 1, hi)
    return lo


def trial(rng, strategy, count, flake, shows, burst=1):
    """burst: mean number of runs in a row that a flake lasts; 1 means every run is independent."""
    culprit, runs, down = rng.randrange(count), 0, rng.random() < flake

    def fails(is_bad):
        nonlocal down
        if burst == 1:
            return rng.random() < (shows if is_bad else flake)
        down = rng.random() < (1 - 1 / burst if down else flake / (1 - flake) / burst)
        return down or (is_bad and rng.random() < shows)

    def once(i):
        nonlocal runs
        runs += 1
        return fails(i >= culprit)

    if strategy == "bisect":
        found = bisect(count, once)
    elif strategy == "retry-5":
        found = bisect(count, lambda i: all(once(i) for _ in range(5)))
    elif strategy == "repeat-5":
        found = bisect(count, lambda i: any(once(i) for _ in range(5)))
    else:
        cal = {"known-rates": 0, "flakebisect": 20, "measure-100": 100}[strategy]
        if cal:
            false_fail = rate(sum(fails(False) for _ in range(cal)), cal)
            false_pass = rate(sum(not fails(True) for _ in range(cal)), cal)
        else:
            false_fail, false_pass = known(flake), known(1 - shows)
        if false_fail + false_pass >= 1:
            return None, 2 * cal, 0     # the tool refuses to start
        belief, _ = search(count, once, false_fail, false_pass)
        runs += 2 * cal
        if max(belief) < 0.99:
            return None, runs, 0
        found = belief.index(max(belief))
    return found == culprit, runs, found - culprit


def main():
    cases = [("flaky test, bug always fails", 64, f, 1.0) for f in (0, .01, .02, .05, .1, .2, .3, .5)]
    cases += [("reliable test, bug shows sometimes", 64, 0, s) for s in (.9, .7, .5, .3, .2)]
    cases += [("both", 64, f, s) for f, s in ((.05, .5), (.1, .7), (.2, .8), (.1, .3))]
    cases += [("history length", n, .2, 1.0) for n in (16, 256, 1024)]
    cases = [(*c, 1) for c in cases] + [("flakes in bursts", 64, .2, 1.0, b) for b in (3, 10)]
    out = []
    for group, n, flake, shows, burst in cases:
        for strategy in ("bisect", "retry-5", "repeat-5", "flakebisect", "known-rates") + (("measure-100",) if shows < .6 else ()):
            rng = random.Random(f"{n}-{flake}-{shows}-{burst}-{strategy}")
            res = [trial(rng, strategy, n, flake, shows, burst) for _ in range(TRIALS)]
            runs = sorted(r for _, r, _ in res)
            row = dict(group=group, commits=n, flake=flake, shows=shows, burst=burst, strategy=strategy, trials=TRIALS,
                       right=sum(ok is True for ok, _, _ in res), wrong=sum(ok is False for ok, _, _ in res), too_early=sum(d < 0 for _, _, d in res),
                       gave_up=sum(ok is None for ok, _, _ in res),
                       mean_runs=round(sum(runs) / TRIALS, 1), p95_runs=runs[int(TRIALS * .95)])
            out.append(row)
            print(f"{n:5} flake {flake:4} shows {shows:4} burst {burst:2} {strategy:17} right {row['right']/TRIALS:6.1%} wrong {row['wrong']/TRIALS:6.1%} "
                  f"gave up {row['gave_up']/TRIALS:5.1%} runs {row['mean_runs']:6} p95 {row['p95_runs']}", file=sys.stderr)
    json.dump(out, sys.stdout, indent=0)


if __name__ == "__main__":
    main()
