#!/usr/bin/env python3
"""Summarise a scripts/rust-lock-sharding/measure.sh work dir.

Usage:
  python3 scripts/rust-lock-sharding/summarise.py <work-dir>

Copies the raw output (env.txt, runs.txt, samples.txt) to
scripts/data/rust-lock-sharding/ and writes two files beside it:
  summary.json  median, min and max over the rounds for every cell
  tables.txt    the same as the tables and ratios quoted in the post

Every quoted value is the median over the interleaved rounds. A ratio is taken
inside each round, between runs seconds apart, and then its median is quoted. Percentiles are
taken inside each run first, so a p99 here is the median of the runs' p99s.
"""
import json
import os
import shutil
import statistics
import sys
from collections import defaultdict

WORK = sys.argv[1]
OUT = "scripts/data/rust-lock-sharding"
IMPLS = ["nolock", "rwlock", "mutex", "sharded-mutex", "sharded-rwlock"]
KEY = {"rep", "load", "cmd", "impl", "threads", "think_ns", "keys", "writes_per_1000", "rps", "wps", "secs"}

os.makedirs(OUT, exist_ok=True)
for name in ("env.txt", "runs.txt", "samples.txt"):
    if os.path.abspath(WORK) != os.path.abspath(OUT):
        shutil.copyfile(f"{WORK}/{name}", f"{OUT}/{name}")

env = dict(line.rstrip("\n").split("\t", 1) for line in open(f"{OUT}/env.txt"))
runs = defaultdict(lambda: defaultdict(list))
for line in open(f"{OUT}/runs.txt"):
    kv = dict(p.split("=", 1) for p in line.split())
    cell = tuple((k, kv[k]) for k in kv if k in KEY and k not in ("rep", "load"))
    for k, v in kv.items():
        if k not in KEY:
            runs[cell][k].append(float(v))

cells = []
for cell, metrics in runs.items():
    row = dict(cell)
    for m, v in metrics.items():
        row[m] = {"rounds": v, "median": statistics.median(v), "min": min(v), "max": max(v), "n": len(v)}
    cells.append(row)
with open(f"{OUT}/summary.json", "w") as f:
    json.dump({"env": env, "cells": cells}, f, indent=1)
    f.write("\n")


def get(metric, which="median", **want):
    hits = [c for c in cells if all(c.get(k) == str(v) for k, v in want.items())]
    assert len(hits) == 1, (want, len(hits))
    return hits[0][metric][which]


def closed(impl, metric, threads=12, think=0, keys="uniform", wpm=18, which="median"):
    return get(metric, which, cmd="closed", impl=impl, threads=threads, think_ns=think, keys=keys, writes_per_1000=wpm)


def ratio(a, b, metric, **cell):
    """Per-round a/b: the median, and in how many rounds a was above b."""
    x, y = (closed(i, metric, which="rounds", **cell) for i in (a, b))
    r = [p / q for p, q in zip(x, y)]
    return statistics.median(r), sum(v > 1 for v in r), len(r)


def ratio_text(*args, **cell):
    m, wins, n = ratio(*args, **cell)
    return f"{m:.2f}x ({wins}/{n})"


def us(ns):
    v = ns / 1000
    return f"{v:.2f}" if v < 10 else f"{v:.1f}" if v < 100 else f"{v:,.0f}"


def mops(v):
    return f"{v / 1e6:.2f}" if v < 1e7 else f"{v / 1e6:.1f}"


out = []


def table(title, cols, fn):
    out.append(f"\n{title}\n")
    out.append("| | " + " | ".join(str(c) for c, _ in cols) + " |")
    out.append("|---|" + "---|" * len(cols))
    for i in IMPLS:
        out.append(f"| {i} | " + " | ".join(fn(i, a) for _, a in cols) + " |")


T = [(t, {"threads": t}) for t in (1, 2, 4, 8, 12, 16)]
C = [("1.8% writes", {}), ("no writes", {"wpm": 0}), ("half on one key", {"keys": "hot"}),
     ("1 us between", {"think": 1000}), ("10 us between", {"think": 10000}), ("100 us between", {"think": 100000})]
for title, cols in (("by threads, 1.8% writes, no pause", T), ("12 threads, by condition", C)):
    table(f"Throughput, million operations/s, {title}", cols, lambda i, a: mops(closed(i, "ops_per_s", **a)))
    table(f"Throughput min-max, {title}", cols,
          lambda i, a: f"{mops(closed(i, 'ops_per_s', which='min', **a))}-{mops(closed(i, 'ops_per_s', which='max', **a))}")
    for q in ("p50", "p99", "p999", "max"):
        table(f"Lookup {q}, microseconds, {title}", cols, lambda i, a: us(closed(i, f"read_{q}", **a)))
    table(f"Lookup p99 min-max, microseconds, {title}", cols,
          lambda i, a: f"{us(closed(i, 'read_p99', which='min', **a))}-{us(closed(i, 'read_p99', which='max', **a))}")
    for best in ("sharded-mutex", "sharded-rwlock"):
        table(f"{best} throughput / this one's, paired by round (rounds where {best} was faster), {title}", cols,
              lambda i, a: "-" if i == best else ratio_text(best, i, "ops_per_s", **a))
        table(f"This one's lookup p99 / {best}'s, paired by round (rounds where {best} was lower), {title}", cols,
              lambda i, a: "-" if i == best else ratio_text(i, best, "read_p99", **a))

P = [(m, m) for m in ("reads_per_s", "get_p50", "get_p99", "get_p999", "get_max", "late_p50", "late_p99", "write_p50", "write_max")]
table("Paced: 500 lookups/s + 9 upserts/s, 12 reader threads; microseconds (reads_per_s: per second)", P,
      lambda i, m: f"{get(m, cmd='paced', impl=i):.1f}" if m == "reads_per_s" else us(get(m, cmd="paced", impl=i)))
table("Paced, worst single round", P[1:],
      lambda i, m: us(get(m, "max", cmd="paced", impl=i)))
loads = [float(p[5:]) for line in open(f"{OUT}/runs.txt") for p in line.split() if p.startswith("load=")]
out.append(f"\nLoad average before each run: median {statistics.median(loads):.1f}, min {min(loads):.1f}, max {max(loads):.1f}; {len(loads)} runs")

with open(f"{OUT}/tables.txt", "w") as f:
    f.write("\n".join(out).lstrip() + "\n")
print("wrote", OUT, len(cells), "cells")
