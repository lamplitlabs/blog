#!/usr/bin/env python3
"""Summarise a scripts/rust-dyn-dispatch/measure.sh work dir into one JSON file.

Usage:
  python3 scripts/rust-dyn-dispatch/summarise.py <work-dir> [out.json]

Default output: scripts/data/rust-dyn-dispatch-m2pro.json. Every number is
the median over the REPS interleaved rounds of measure.sh (each run itself
keeps the fastest of its repetitions); min and max are kept so the spread can
be quoted next to the median.
"""
import json
import statistics
import sys
from collections import defaultdict

WORK = sys.argv[1]
OUT = sys.argv[2] if len(sys.argv) > 2 else "scripts/data/rust-dyn-dispatch-m2pro.json"
METRICS = ("ns_per_item", "ns_per_logit", "us_per_pass")


def stat(vals):
    return {"median": round(statistics.median(vals), 4), "min": min(vals), "max": max(vals), "n": len(vals)}


env = {}
for line in open(f"{WORK}/env.txt"):
    k, _, v = line.rstrip("\n").partition("\t")
    env[k] = v

cells = defaultdict(lambda: defaultdict(list))
checks = defaultdict(set)
for line in open(f"{WORK}/runs.txt"):
    kv = dict(p.split("=", 1) for p in line.split())
    shape = kv.get("order") or kv.get("gran")
    key = (kv["cmd"], kv["impl"], shape, int(kv["n"]))
    for m in METRICS:
        if m in kv:
            cells[key][m].append(float(kv[m]))
    checks[(kv["cmd"], shape, int(kv["n"]))].add(kv["checksum"])

out = {"env": env, "cells": [], "sizes": [], "checksums": {}}
for (cmd, imp, shape, n), ms in sorted(cells.items()):
    out["cells"].append({"cmd": cmd, "impl": imp, "shape": shape, "n": n,
                         **{m: stat(v) for m, v in ms.items()}})
# Every implementation of one cell must compute the same answer (split sums
# type by type, so its float total may differ in the last digits).
for (cmd, shape, n), vals in sorted(checks.items()):
    out["checksums"][f"{cmd} {shape} {n}"] = sorted(vals)

for line in open(f"{WORK}/sizes.txt"):
    size, name = line.split(None, 1)
    out["sizes"].append({"bytes": int(size), "symbol": name.strip()})

with open(OUT, "w") as f:
    json.dump(out, f, indent=1)
    f.write("\n")
print("wrote", OUT, len(out["cells"]), "cells")
