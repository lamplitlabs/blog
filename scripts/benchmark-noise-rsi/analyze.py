#!/usr/bin/env python3
"""Decision rules vs noise, from the timings collect.py wrote (stdlib only).

    python3 scripts/benchmark-noise-rsi/analyze.py quiet.csv busy.csv \
        --jekyll jekyll-aa.tsv > scripts/data/benchmark-noise-rsi.json

Each file is scored twice: on wall time and on the thread's CPU time.
For every sample size n and every rule it draws contiguous windows of n
rounds (a random start, the same rounds for both arms, so slow drift on the
machine is kept, not shuffled away) and asks: would the rule keep the
candidate? Baseline is arm A. Candidates:
  A2 (identical: any "keep" is a false win), F1 (1% faster), F3 (3% faster),
  S3 (3% slower: any "keep" is a regression merged as a win).
Rules:
  once      one run each, keep if the candidate was faster at all
  mean1     mean of n each, keep if the candidate is >1% faster
  mwu       benchstat's default: two-sided exact Mann-Whitney U, alpha 0.05,
            keep if significant and the candidate's median is lower
  paired    median of the n per-round ratios candidate/A < 0.99 and the
            sign test over the n rounds two-sided p < 0.05
"""
import argparse
import csv
import json
import random
import statistics
from functools import lru_cache
from math import comb, erf, sqrt

CANDS = ["A2", "F1", "F3", "S3"]
NS = [1, 3, 5, 10, 20, 40, 80]
RULES = ["once", "mean1", "mwu", "paired", "confirm", "min"]


def load(path, metric):
    """metric "wall" reads ns (CLOCK_MONOTONIC), "cpu" reads cpu_ns (thread CPU time)."""
    col = "ns" if metric == "wall" else "cpu_ns"
    rounds = {}
    for row in csv.DictReader(open(path)):
        rounds.setdefault(int(row["round"]), {})[row["arm"]] = int(row[col]) / 1e6
    return [rounds[k] for k in sorted(rounds)]


@lru_cache(maxsize=None)
def u_count(m, n, u):
    """Number of orderings of m X and n Y values with Mann-Whitney U == u."""
    if u < 0:
        return 0
    if m == 0 or n == 0:
        return 1 if u == 0 else 0
    return u_count(m - 1, n, u - n) + u_count(m, n - 1, u)


def mwu_p(x, y):
    """Exact two-sided p of the Mann-Whitney U test (no ties in ns timings)."""
    m, n = len(x), len(y)
    if m + n > 40:
        return mwu_p_normal(x, y)
    u = sum(1 for a in x for b in y if a > b) + 0.5 * sum(1 for a in x for b in y if a == b)
    lo = min(u, m * n - u)
    total = comb(m + n, m)
    tail = sum(u_count(m, n, k) for k in range(int(lo) + 1))
    return min(1.0, 2.0 * tail / total)


def mwu_p_normal(x, y):
    """Two-sided U-test p from the normal approximation, for larger samples."""
    m, n = len(x), len(y)
    u = sum(1 for a in x for b in y if a > b) + 0.5 * sum(1 for a in x for b in y if a == b)
    mu = m * n / 2.0
    sd = sqrt(m * n * (m + n + 1) / 12.0)
    z = (abs(u - mu) - 0.5) / sd
    return min(1.0, 2.0 * (1 - 0.5 * (1 + erf(z / sqrt(2)))))


def sign_p(k, n):
    """Two-sided exact sign test: k of n rounds favoured the candidate."""
    lo = min(k, n - k)
    return min(1.0, 2.0 * sum(comb(n, i) for i in range(lo + 1)) / 2 ** n)


def keep(rule, base, cand):
    if rule == "once":
        return cand[0] < base[0]
    if rule == "mean1":
        return statistics.mean(cand) < 0.99 * statistics.mean(base)
    if rule == "mwu":
        return statistics.median(cand) < statistics.median(base) and mwu_p(cand, base) < 0.05
    if rule == "paired":
        ratios = [c / b for c, b in zip(cand, base)]
        wins = sum(1 for r in ratios if r < 1)
        return statistics.median(ratios) < 0.99 and sign_p(wins, len(ratios)) < 0.05
    if rule == "min":
        return min(cand) < 0.995 * min(base)
    raise ValueError(rule)


def evaluate(rounds, trials, rng):
    out = {}
    for n in NS:
        for rule in RULES:
            if rule != "once" and n == 1:
                continue
            if rule == "once" and n != 1:
                continue
            res = {}
            for cand in CANDS:
                kept, gains = 0, []
                for _ in range(trials):
                    span = 2 * n if rule == "confirm" else n
                    s = rng.randrange(0, len(rounds) - span + 1)
                    win = rounds[s:s + n]
                    base = [r["A"] for r in win]
                    c = [r[cand] for r in win]
                    if rule == "confirm":
                        win2 = rounds[s + n:s + 2 * n]
                        ok = (keep("mwu", base, c) and
                              keep("mwu", [r["A"] for r in win2], [r[cand] for r in win2]))
                    else:
                        ok = keep(rule, base, c)
                    if ok:
                        kept += 1
                        gains.append(1 - statistics.median(c) / statistics.median(base))
                res[cand] = {"keep_rate": kept / trials,
                             "median_claimed_gain": statistics.median(gains) if gains else None}
            out["%s/n=%d" % (rule, n)] = res
    return out


RATCHET = [("once", 1), ("mean1", 10), ("min", 10), ("mwu", 10), ("confirm", 10)]


def ratchet(rounds, rng, experiments=50, sims=1000):
    """An improvement loop fed 50 changes that do nothing (A2 is A).

    Each experiment takes a fresh window and applies the rule; every keep
    adds the gain the rule measured to the loop's running claim. Returns,
    per rule, the median and p90 number of kept no-op changes and the
    median claimed total speedup (1 - product of (1 - gain))."""
    out = {}
    for rule, n in RATCHET:
        kept_counts, claims = [], []
        for _ in range(sims):
            kept, factor = 0, 1.0
            for _ in range(experiments):
                span = 2 * n if rule == "confirm" else n
                s = rng.randrange(0, len(rounds) - span + 1)
                w = rounds[s:s + n]
                base = [r["A"] for r in w]
                c = [r["A2"] for r in w]
                if rule == "confirm":
                    w2 = rounds[s + n:s + 2 * n]
                    ok = keep("mwu", base, c) and keep("mwu", [r["A"] for r in w2],
                                                       [r["A2"] for r in w2])
                else:
                    ok = keep(rule, base, c)
                if ok:
                    kept += 1
                    if rule == "min":
                        factor *= min(c) / min(base)
                    elif rule == "mean1":
                        factor *= statistics.mean(c) / statistics.mean(base)
                    else:
                        factor *= statistics.median(c) / statistics.median(base)
            kept_counts.append(kept)
            claims.append(1 - factor)
        q = statistics.quantiles(kept_counts, n=10)
        out["%s/n=%d" % (rule, n)] = {"kept_median": statistics.median(kept_counts),
                                     "kept_p90": q[-1],
                                     "claimed_speedup_median": statistics.median(claims)}
    return out


def blocked(rounds, rng, trials=2000):
    """Baseline and candidate measured in separate blocks, not interleaved.

    The no-op candidate (A2) is taken from a block that starts `gap` rounds
    after the baseline block (A): gap == n is back to back, gap == 100 is
    a cached baseline measured 500 runs earlier.
    Same U-test rule as mwu; returns the false keep rate."""
    out = {}
    for n in (10, 20):
        for gap in (0, n, 100):
            kept = 0
            for _ in range(trials):
                s = rng.randrange(0, len(rounds) - gap - n + 1)
                base = [r["A"] for r in rounds[s:s + n]]
                c = [r["A2"] for r in rounds[s + gap:s + gap + n]]
                kept += keep("mwu", base, c)
            out["mwu/n=%d/gap=%d" % (n, gap)] = kept / trials
    return out


def describe(rounds):
    d = {}
    for arm in ["A", "A2", "F1", "F3", "S3"]:
        v = [r[arm] for r in rounds]
        q = statistics.quantiles(v, n=20)
        d[arm] = {"n": len(v), "median_ms": statistics.median(v),
                  "p5_ms": q[0], "p95_ms": q[-1], "min_ms": min(v), "max_ms": max(v),
                  "cv": statistics.stdev(v) / statistics.mean(v)}
    aa = [r["A2"] / r["A"] - 1 for r in rounds]
    q = statistics.quantiles(aa, n=20)
    d["aa_paired_delta"] = {"p5": q[0], "p95": q[-1], "median": statistics.median(aa),
                            "share_beyond_1pct": sum(1 for x in aa if abs(x) > 0.01) / len(aa),
                            "share_beyond_3pct": sum(1 for x in aa if abs(x) > 0.03) / len(aa)}
    a_ = [r["A"] for r in rounds]
    b_ = [r["A2"] for r in rounds]
    d["lag1_autocorr_A"] = statistics.correlation(a_[:-1], a_[1:])
    d["same_round_corr_A_A2"] = statistics.correlation(a_, b_)
    d["series_A_ms"] = [round(r["A"], 3) for r in rounds]
    d["series_A2_ms"] = [round(r["A2"], 3) for r in rounds]
    return d


def jekyll(path):
    rows = [l.split("\t") for l in open(path) if "\t" in l]
    t = [float(r[1]) for r in rows]
    first, rest = t[0], t[1:]
    return {"runs_s": t, "first_s": first, "median_rest_s": statistics.median(rest),
            "min_rest_s": min(rest), "max_rest_s": max(rest),
            "spread_rest": max(rest) / min(rest) - 1,
            "cv_rest": statistics.stdev(rest) / statistics.mean(rest)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", nargs="+")
    ap.add_argument("--jekyll")
    ap.add_argument("--trials", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    result = {"rules": RULES, "sizes": NS, "trials": a.trials, "conditions": {}}
    for path in a.csv:
        name = open(path).readlines()[1].split(",")[0]
        for metric in ("wall", "cpu"):
            rounds = load(path, metric)
            result["conditions"]["%s/%s" % (name, metric)] = {
                "describe": describe(rounds),
                "decisions": evaluate(rounds, a.trials, rng),
                "noop_ratchet": ratchet(rounds, rng),
                "blocked_noop": blocked(rounds, rng)}
    if a.jekyll:
        result["jekyll_aa"] = jekyll(a.jekyll)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
