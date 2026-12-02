#!/usr/bin/env python3
"""Summarise a measure.sh work dir into scripts/data/go-false-sharing-m2pro.json.

Usage: python3 scripts/go-false-sharing/summarise.py <work-dir> [out.json]

Per cell (kind, layout, workers, work): medians over the REPS interleaved runs
of ns per operation (timed window only), and of cycles and instructions per
operation from /usr/bin/time -l (whole process, all threads). min and max of
ns per op are kept so the post can show the spread. Every layout of one
(workers, work) must print the same checksum or the script fails: a layout
that loses or double-counts updates is a bug, not a speed-up. Nothing is
typed in by hand.
"""
import csv
import json
import os
import statistics as st
import sys

work = sys.argv[1]
out = sys.argv[2] if len(sys.argv) > 2 else "scripts/data/go-false-sharing-m2pro.json"

with open(os.path.join(work, "runs.tsv")) as fh:
    runs = list(csv.DictReader(fh, delimiter="\t"))
if not runs:
    sys.exit("no runs")

# Checksums agree across layouts of the same (kind, workers, work, ops).
groups = {}
for r in runs:
    groups.setdefault((r["kind"], r["workers"], r["work"], r["ops"]), set()).add(r["checksum"])
for k, s in groups.items():
    if len(s) != 1:
        sys.exit(f"checksum mismatch for {k}: {s}")

# Padded layouts must start on a cache-line boundary, or the padding proves nothing.
for r in runs:
    if r["layout"] in ("pad128", "pad128-plain", "local", "padded", "cached") and r["base_mod128"] != "0":
        sys.exit(f"{r['layout']} block not 128-byte aligned: {r['base_mod128']}")

cells = {}
for r in runs:
    key = f"{r['kind']}/{r['layout']}/{r['workers']}/{r['work']}"
    cells.setdefault(key, []).append(r)

summary = {}
for key, rs in sorted(cells.items()):
    kind, layout, workers, wk = key.split("/")
    ops_total = int(rs[0]["ops"]) * (int(workers) if kind == "counters" else 1)
    ns = [float(r["ns_per_op"]) for r in rs]
    cyc = [float(r["cycles"]) / ops_total for r in rs]
    ins = [float(r["instructions"]) / ops_total for r in rs]
    summary[key] = {
        "kind": kind,
        "layout": layout,
        "workers": int(workers),
        "work": wk,
        "ops_total": ops_total,
        "runs": len(rs),
        "ns_per_op_median": round(st.median(ns), 3),
        "ns_per_op_min": round(min(ns), 3),
        "ns_per_op_max": round(max(ns), 3),
        "mops_median": round(1e3 / st.median(ns), 1),
        "cycles_per_op_median": round(st.median(cyc), 2),
        "instructions_per_op_median": round(st.median(ins), 2),
        "base_mod128": sorted({int(r["base_mod128"]) for r in rs}),
        "loadavg1_median": round(st.median(float(r["loadavg1"]) for r in rs), 2),
    }

# Ratios the post quotes, computed here so the text never does arithmetic by hand.
def c(key):
    return summary[key]


ratios = {}
for w in (1, 2, 4, 8):
    base = c(f"counters/pad128/{w}/tight")["ns_per_op_median"]
    for l in ("shared", "packed", "packed-plain", "pad64", "local"):
        ratios[f"tight/{w}/{l}_vs_pad128"] = round(c(f"counters/{l}/{w}/tight")["ns_per_op_median"] / base, 2)
    ratios[f"tight/{w}/packed-plain_vs_pad128-plain"] = round(
        c(f"counters/packed-plain/{w}/tight")["ns_per_op_median"] / c(f"counters/pad128-plain/{w}/tight")["ns_per_op_median"], 2)
base = c("counters/pad128/8/hash")
for l in ("shared", "packed", "packed-plain", "pad128-plain", "pad64", "local"):
    x = c(f"counters/{l}/8/hash")
    ratios[f"hash/8/{l}_vs_pad128_ns"] = round(x["ns_per_op_median"] / base["ns_per_op_median"], 2)
    ratios[f"hash/8/{l}_vs_pad128_cycles"] = round(x["cycles_per_op_median"] / base["cycles_per_op_median"], 2)
    ratios[f"hash/8/{l}_vs_pad128_instructions"] = round(x["instructions_per_op_median"] / base["instructions_per_op_median"], 3)
ratios["hash/8/packed-plain_vs_pad128-plain"] = round(
    c("counters/packed-plain/8/hash")["ns_per_op_median"] / c("counters/pad128-plain/8/hash")["ns_per_op_median"], 2)
ring = {v: c(f"ring/{v}/2/spsc") for v in ("packed", "padded", "cached")}
ratios["ring/padded_vs_packed"] = round(ring["padded"]["ns_per_op_median"] / ring["packed"]["ns_per_op_median"], 2)
ratios["ring/cached_vs_packed"] = round(ring["cached"]["ns_per_op_median"] / ring["packed"]["ns_per_op_median"], 2)


def kv(path):
    d = {}
    if os.path.exists(path):
        for line in open(path):
            if "=" in line:
                k, v = line.rstrip("\n").split("=", 1)
                d[k] = v
    return d


data = {
    "post": "go-false-sharing-cache-line-padding-measured",
    "machine": kv(os.path.join(work, "machine.txt")),
    "layout": open(os.path.join(work, "layout.txt")).read().splitlines(),
    "reps": max(int(r["rep"]) for r in runs),
    "ops_per_worker": {"tight": int(next(r["ops"] for r in runs if r["work"] == "tight")),
                       "hash": int(next(r["ops"] for r in runs if r["work"] == "hash"))},
    "ring_items": int(next(r["ops"] for r in runs if r["kind"] == "ring")),
    "loadavg1_range": [min(float(r["loadavg1"]) for r in runs), max(float(r["loadavg1"]) for r in runs)],
    "cells": summary,
    "ratios": ratios,
}
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "w") as fh:
    json.dump(data, fh, indent=1, sort_keys=True)
    fh.write("\n")
print("wrote", out, len(summary), "cells")
for k, v in ratios.items():
    print(f"  {k}: {v}")
