#!/usr/bin/env python3
"""Summarise a scripts/rust-parking-lot-rwlock/measure.sh work dir.

Usage:
  python3 scripts/rust-parking-lot-rwlock/summarise.py <work-dir>

Copies the raw output (env.txt, clock.txt, runs.txt, samples.txt) to
scripts/data/rust-parking-lot-rwlock/ and writes two files beside it:
  summary.json  median, min and max over the rounds for every cell, and the
                std / parking_lot ratios
  tables.txt    the same as the tables and ratios quoted in the post

Every quoted value is the median over the rounds. A ratio is taken inside each
round, between runs seconds apart, and then its median is quoted with the number
of rounds each lock won; a round with equal values counts for neither. Percentiles are taken inside each run first, so a p99
here is the median of the runs' p99s.
"""
import json
import os
import shutil
import statistics
import sys
from collections import defaultdict

WORK = sys.argv[1]
OUT = "scripts/data/rust-parking-lot-rwlock"
KEY = ("cmd", "impl", "threads", "work", "think_ns", "period_us")
THREADS = (1, 2, 4, 8, 16)

os.makedirs(OUT, exist_ok=True)
for name in ("env.txt", "clock.txt", "runs.txt", "samples.txt"):
    if os.path.abspath(WORK) != os.path.abspath(OUT):
        shutil.copyfile(f"{WORK}/{name}", f"{OUT}/{name}")

env = dict(line.rstrip("\n").split("\t", 1) for line in open(f"{OUT}/env.txt"))
clock = [dict(p.split("=") for p in line.split()) for line in open(f"{OUT}/clock.txt")]
runs = defaultdict(lambda: defaultdict(dict))  # cell -> metric -> round -> value
loads = []
for line in open(f"{OUT}/runs.txt"):
    f = dict(p.split("=") for p in line.split())
    loads.append(float(f["load"]))
    cell = tuple(f.get(k, "") for k in KEY)
    for k, v in f.items():
        if k not in KEY and k not in ("rep", "load"):
            # Condition 2 repeats some cells of condition 1 in the same round;
            # the first run of a round stays the one that is quoted for it.
            again = int(f["rep"]) in runs[cell][k]
            runs[cell + ("again",) if again else cell][k][int(f["rep"])] = float(v)


def cell(impl, again=False, **want):
    want = {"cmd": "read", "work": "bare", "impl": impl, **want}
    if want["cmd"] == "read":
        want.setdefault("think_ns", 0)
    return tuple(str(want.get(k, "")) for k in KEY) + (("again",) if again else ())


def rounds(metric, impl, **want):
    r = runs[cell(impl, **want)][metric]
    assert r, (metric, impl, want)
    return r


def med(metric, impl, **want):
    return statistics.median(rounds(metric, impl, **want).values())


def ratio(metric, a, b, better, **want):
    """Per-round a/b: median, min, max, and in how many rounds b is better."""
    x, y = rounds(metric, a, **want), rounds(metric, b, **want)
    r = [x[k] / y[k] for k in sorted(x) if k in y and y[k]]
    above, below = sum(v > 1 for v in r), sum(v < 1 for v in r)
    won, lost = (below, above) if better == "higher" else (above, below)
    return {"median": statistics.median(r), "min": min(r), "max": max(r), "won": won, "lost": lost, "of": len(r)}


cells = []
for key, metrics in runs.items():
    c = {k: v for k, v in zip(KEY + ("again",), key) if v}
    for m, r in metrics.items():
        v = list(r.values())
        c[m] = {"median": statistics.median(v), "min": min(v), "max": max(v), "rounds": len(v)}
    cells.append(c)


def ns(v):
    if v >= 1e6:
        return f"{v / 1e6:.2f} ms"
    return f"{v / 1e3:.1f} us" if v >= 1e4 else f"{v / 1e3:.2f} us" if v >= 1e3 else f"{v:.0f} ns"


def mops(v):
    return f"{v / 1e6:.2f} M/s" if v < 1e7 else f"{v / 1e6:.1f} M/s"


out, ratios = [], []


def table(title, conds, metric, fmt, impls, better, against=("std", "parking_lot"), **fixed):
    """One row per condition; the last column compares std with parking_lot."""
    a, b = against
    out.append(f"\n{title}")
    word = f"{b} faster by" if better == "higher" else f"{a} / {b}"
    out.append("  " + " " * 12 + "".join(f"{i:>18}" for i in impls) + f"  {word}")
    for label, want in conds:
        want = {**fixed, **want}
        r = ratio(metric, a, b, better, **want)
        if better == "higher":  # quote b/a, so above 1 always favours parking_lot
            r = ratio(metric, b, a, "lower", **want)
        ratios.append({"metric": metric, "a": a, "b": b, **{k: str(v) for k, v in want.items()}, **r})
        row = "".join(f"{fmt(med(metric, i, **want)):>18}" for i in impls)
        out.append(f"  {label:<12}{row}  {r['median']:.2f}x ({r['min']:.2f} to {r['max']:.2f}), {b} better in {r['won']}, {a} in {r['lost']} of {r['of']}")


T = [(f"{t} readers", {"threads": t}) for t in THREADS]
three = ["none", "std", "parking_lot"]
for work, name in (("bare", "Empty critical section (load one u64)"), ("flag", "One HashMap lookup under the lock")):
    table(f"{name}: read operations per second, all threads", T, "ops_per_s", mops, three, "higher", work=work)
    for m in ("p50", "p99", "p999"):
        table(f"{name}: {m} of one timed operation", T, f"read_{m}", ns, three, "lower", work=work)

toys = ["toy-cas-cas", "toy-cas-sub", "toy-backoff-sub"]
out.append("\nWhich part makes the difference: empty critical section, operations per second, back to back")
out.append("  " + " " * 12 + "".join(f"{i:>18}" for i in ["std", *toys, "parking_lot"]))
for t in (1, 2, 8):
    row = [med("ops_per_s", "std", threads=t, again=True), *(med("ops_per_s", i, threads=t) for i in toys),
           med("ops_per_s", "parking_lot", threads=t, again=True)]
    out.append(f"  {f'{t} readers':<12}" + "".join(f"{mops(v):>18}" for v in row))
for a, b in (("toy-cas-cas", "toy-cas-sub"), ("toy-cas-sub", "toy-backoff-sub")):
    for t in (1, 2, 8):
        r = ratio("ops_per_s", b, a, "lower", threads=t)
        ratios.append({"metric": "ops_per_s", "a": a, "b": b, "threads": str(t), **r})
        out.append(f"  {b} / {a}, {t} readers: {r['median']:.2f}x ({r['min']:.2f} to {r['max']:.2f}), {b} better in {r['won']}, {a} in {r['lost']} of {r['of']}")

P = [(f"{t // 1000} us", {"think_ns": t}) for t in (1000, 10000, 100000)]
table("8 readers, HashMap lookup, other work between two lookups: operations per second", P, "ops_per_s", mops, three, "higher",
      work="flag", threads=8)
for m in ("p50", "p99"):
    table(f"8 readers, HashMap lookup, other work between two lookups: {m} of one timed operation", P, f"read_{m}", ns, three,
          "lower", work="flag", threads=8)

W = [(f"{t} readers", {"threads": t}) for t in (0, *THREADS)]
two = ["std", "parking_lot"]
for m in ("p50", "p90", "p99", "max"):
    table(f"One writer every 1 ms, HashMap lookup: {m} of the writer's wait for the lock", W, f"wait_{m}", ns, two, "lower",
          cmd="write", work="flag", period_us=1000)
table("One writer every 1 ms: read operations per second", W[1:], "ops_per_s", mops, two, "higher",
      cmd="write", work="flag", period_us=1000)
table("One writer every 1 ms: p99 of one timed read", W[1:], "read_p99", ns, two, "lower",
      cmd="write", work="flag", period_us=1000)
out.append("\nWrites done per second (1,000 were due; a write that waits past its next slot skips it)")
for t in (0, *THREADS):
    out.append(f"  {t} readers: " + ", ".join(
        f"{i} {med('writes_per_s', i, cmd='write', work='flag', period_us=1000, threads=t):.0f}" for i in two))

c = lambda k: statistics.median(float(x[k]) for x in clock)
out.append(f"\nClock: smallest step {c('smallest_step'):.0f} ns; one Instant::now() {c('call_ns'):.1f} ns; "
           f"two back to back: p50 {c('pair_p50'):.0f} ns, p99 {c('pair_p99'):.0f} ns")
out.append(f"Size of RwLock<u64>: std {c('std_rwlock_u64_bytes'):.0f} bytes, parking_lot {c('parking_lot_rwlock_u64_bytes'):.0f} bytes")
out.append(f"Load average before each run: median {statistics.median(loads):.1f}, min {min(loads):.1f}, max {max(loads):.1f}; "
           f"{len(loads)} runs in {max(len(r) for r in runs[cell('std', threads=1)].values())} rounds")

with open(f"{OUT}/summary.json", "w") as f:
    json.dump({"env": env, "clock": {k: c(k) for k in clock[0] if k != "cmd"}, "cells": cells, "ratios": ratios}, f, indent=1)
    f.write("\n")
with open(f"{OUT}/tables.txt", "w") as f:
    f.write("\n".join(out).lstrip() + "\n")
print("wrote", OUT, len(cells), "cells")
