#!/usr/bin/env python3
"""Summarise a measure.sh work dir into scripts/data/go-generics-shapes-m2pro.json.

Usage: python3 scripts/go-generics-shapes/summarise.py <work-dir> [out.json]

Per cell (kind, variant, n): medians over the REPS interleaved runs of ns per
operation (timed window only: per element for scan, per sort call for sort),
and of instructions and cycles per operation from /usr/bin/time -l (whole
process, minus the median of the "none" cell of the same kind and n, which
does the same setup and no work). min and max of ns per op are kept so the
post can show the spread. Every non-baseline variant of one (kind, n) must
print the same checksum or the script fails: a variant that finds a
different maximum or sorts wrongly is a bug, not a speed-up. Nothing is
typed in by hand.
"""
import csv
import json
import os
import statistics as st
import sys

work = sys.argv[1]
out = sys.argv[2] if len(sys.argv) > 2 else "scripts/data/go-generics-shapes-m2pro.json"

with open(os.path.join(work, "runs.tsv")) as fh:
    runs = list(csv.DictReader(fh, delimiter="\t"))
if not runs:
    sys.exit("no runs")

groups = {}
for r in runs:
    if r["variant"] != "none":
        groups.setdefault((r["kind"], r["n"], r["reps"]), set()).add(r["checksum"])
for k, s in groups.items():
    if len(s) != 1:
        sys.exit(f"checksum mismatch for {k}: {s}")

cells = {}
for r in runs:
    cells.setdefault(f"{r['kind']}/{r['variant']}/{r['n']}", []).append(r)


def ops_of(r):
    n, reps = int(r["n"]), int(r["reps"])
    return n * reps if r["kind"] == "scan" else reps


baseline = {}
for key, rs in cells.items():
    kind, variant, n = key.split("/")
    if variant == "none":
        baseline[(kind, n)] = (st.median(float(r["instructions"]) for r in rs),
                               st.median(float(r["cycles"]) for r in rs))

summary = {}
for key, rs in sorted(cells.items()):
    kind, variant, n = key.split("/")
    ops = ops_of(rs[0])
    b_ins, b_cyc = baseline[(kind, n)]
    ns = [float(r["ns_per_op"]) for r in rs]
    ins = [(float(r["instructions"]) - b_ins) / ops for r in rs]
    cyc = [(float(r["cycles"]) - b_cyc) / ops for r in rs]
    summary[key] = {
        "kind": kind,
        "variant": variant,
        "n": int(n),
        "reps": int(rs[0]["reps"]),
        "runs": len(rs),
        "ns_per_op_median": round(st.median(ns), 4),
        "ns_per_op_min": round(min(ns), 4),
        "ns_per_op_max": round(max(ns), 4),
        "instructions_per_op_median": round(st.median(ins), 3),
        "cycles_per_op_median": round(st.median(cyc), 3),
        "cycles_per_op_min": round(min(cyc), 3),
        "cycles_per_op_max": round(max(cyc), 3),
        "instructions_per_op_min": round(min(ins), 3),
        "instructions_per_op_max": round(max(ins), 3),
        "maxrss_mb_median": round(st.median(float(r["maxrss"]) for r in rs) / 1048576, 1),
        "loadavg1_median": round(st.median(float(r["loadavg1"]) for r in rs), 2),
    }


def c(kind, variant, n):
    return summary[f"{kind}/{variant}/{n}"]


scan_n = next(r["n"] for r in runs if r["kind"] == "scan")
sort_ns = sorted({r["n"] for r in runs if r["kind"] == "sort"}, key=int)

ratios = {}
base = c("scan", "concrete", scan_n)
for v in ("gen-method", "gen-func", "gen-func-noinl", "gen-lessof", "gen-key", "iface"):
    x = c("scan", v, scan_n)
    ratios[f"scan/{v}_vs_concrete_ns"] = round(x["ns_per_op_median"] / base["ns_per_op_median"], 2)
    ratios[f"scan/{v}_vs_concrete_cycles"] = round(x["cycles_per_op_median"] / base["cycles_per_op_median"], 2)
    ratios[f"scan/{v}_vs_concrete_instructions"] = round(
        x["instructions_per_op_median"] / base["instructions_per_op_median"], 2)
basep = c("scan", "concrete-ptr", scan_n)
for v in ("gen-method-ptr", "gen-func-ptr"):
    x = c("scan", v, scan_n)
    ratios[f"scan/{v}_vs_concrete-ptr_ns"] = round(x["ns_per_op_median"] / basep["ns_per_op_median"], 2)
    ratios[f"scan/{v}_vs_concrete-ptr_cycles"] = round(x["cycles_per_op_median"] / basep["cycles_per_op_median"], 2)
    ratios[f"scan/{v}_vs_concrete-ptr_instructions"] = round(
        x["instructions_per_op_median"] / basep["instructions_per_op_median"], 2)
ratios["scan/ordered-u64_vs_concrete-u64_ns"] = round(
    c("scan", "ordered-u64", scan_n)["ns_per_op_median"] / c("scan", "concrete-u64", scan_n)["ns_per_op_median"], 2)
for n in sort_ns:
    b = c("sort", "slices-func", n)
    for v in ("sort-interface", "sort-slice", "slices-func-ptr", "slices-u64"):
        x = c("sort", v, n)
        ratios[f"sort/{n}/{v}_vs_slices-func_ns"] = round(x["ns_per_op_median"] / b["ns_per_op_median"], 2)
        ratios[f"sort/{n}/{v}_vs_slices-func_cycles"] = round(x["cycles_per_op_median"] / b["cycles_per_op_median"], 2)
        ratios[f"sort/{n}/{v}_vs_slices-func_instructions"] = round(
            x["instructions_per_op_median"] / b["instructions_per_op_median"], 2)


def kv(path):
    d = {}
    if os.path.exists(path):
        for line in open(path):
            if "=" in line:
                k, v = line.rstrip("\n").split("=", 1)
                d[k] = v
    return d


def lines(name):
    p = os.path.join(work, name)
    return open(p).read().splitlines() if os.path.exists(p) else []


data = {
    "post": "go-generics-gc-shape-stenciling-performance-measured",
    "machine": kv(os.path.join(work, "machine.txt")),
    "reps": max(int(r["rep"]) for r in runs),
    "scan_n": int(scan_n),
    "sort_n": [int(n) for n in sort_ns],
    "loadavg1_range": [min(float(r["loadavg1"]) for r in runs), max(float(r["loadavg1"]) for r in runs)],
    "shapes": lines("shapes.txt"),
    "inline": lines("inline.txt"),
    "cells": summary,
    "ratios": ratios,
}
os.makedirs(os.path.dirname(out), exist_ok=True)
with open(out, "w") as fh:
    json.dump(data, fh, indent=1, sort_keys=True)
    fh.write("\n")
print("wrote", out, len(summary), "cells")
for key, v in summary.items():
    print(f"  {key:32s} {v['ns_per_op_median']:>14} ns  [{v['ns_per_op_min']}..{v['ns_per_op_max']}]"
          f"  ins {v['instructions_per_op_median']:>12}  cyc {v['cycles_per_op_median']:>12} [{v['cycles_per_op_min']}..{v['cycles_per_op_max']}]")
for k, v in ratios.items():
    print(f"  {k}: {v}")
