#!/usr/bin/env python3
"""Summarise a scripts/rust-hashdos/measure.sh work dir into one JSON file.

Usage:
  python3 scripts/rust-hashdos/summarise.py <work-dir> [out.json]

Default output: scripts/data/rust-hashdos-m2pro.json. Every number is the
median over the REPS interleaved rounds of measure.sh; min and max are kept
so the spread can be quoted next to the median.
"""
import json
import statistics
import sys
from collections import defaultdict

WORK = sys.argv[1]
OUT = sys.argv[2] if len(sys.argv) > 2 else "scripts/data/rust-hashdos-m2pro.json"
METRICS = ("insert_ns_per_key", "lookup_ns_per_key", "insert_ms", "miss_lookup_ns", "parse_ms", "body_bytes")


def stat(vals):
    return {"median": round(statistics.median(vals), 3), "min": min(vals), "max": max(vals), "n": len(vals)}


env = {}
for line in open(f"{WORK}/env.txt"):
    k, _, v = line.rstrip("\n").partition("\t")
    env[k] = v

cells = defaultdict(lambda: defaultdict(list))
for line in open(f"{WORK}/runs.txt"):
    kv = dict(p.split("=", 1) for p in line.split())
    key = (kv["cmd"], kv["hasher"], kv["keys"], int(kv["n"]))
    for m in METRICS:
        if m in kv:
            cells[key][m].append(float(kv[m]))

out = {"env": env, "keys": open(f"{WORK}/keys.txt").read().splitlines(), "cells": []}
for (cmd, hasher, keys, n), ms in sorted(cells.items()):
    out["cells"].append({"cmd": cmd, "hasher": hasher, "keys": keys, "n": n,
                         **{m: stat(v) for m, v in ms.items()}})

# Samples per leaf frame of the two flame graphs, for the profile paragraph.
prof = {}
for h in ("fx", "foldhash"):
    total, by_leaf = 0, defaultdict(int)
    for line in open(f"{WORK}/{h}.folded"):
        stack, _, c = line.rstrip().rpartition(" ")
        if "hashdos::main" not in stack:
            continue
        total += int(c)
        leaf = stack.split(";")[-1]
        by_leaf[leaf] += int(c)
    prof[h] = {"samples": total, "leaf": dict(sorted(by_leaf.items(), key=lambda x: -x[1])[:4])}
out["profile"] = prof

with open(OUT, "w") as f:
    json.dump(out, f, indent=1)
    f.write("\n")
print("wrote", OUT, len(out["cells"]), "cells")
