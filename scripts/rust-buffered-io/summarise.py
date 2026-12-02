#!/usr/bin/env python3
"""Summarise a scripts/rust-buffered-io/measure.sh work dir into one JSON file.

Usage:
  python3 scripts/rust-buffered-io/summarise.py <work-dir> [out.json]

Default output: scripts/data/rust-buffered-io-m2pro.json. Every number is a
median over the REPS interleaved runs of measure.sh; min and max are kept so
the spread can be quoted next to the median.
"""
import csv
import json
import statistics
import sys

WORK = sys.argv[1]
OUT = sys.argv[2] if len(sys.argv) > 2 else "scripts/data/rust-buffered-io-m2pro.json"


def tsv(name):
    with open(f"{WORK}/{name}") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def med(rows, key):
    vals = [float(r[key]) for r in rows if r[key] not in ("", None)]
    return {"median": statistics.median(vals), "min": min(vals), "max": max(vals), "n": len(vals)}


env = {}
for line in open(f"{WORK}/env.txt"):
    k, _, v = line.rstrip("\n").partition("\t")
    env[k] = v

writes = tsv("writes.tsv")
write_cells = []
for sink in dict.fromkeys(r["sink"] for r in writes):
    for v in dict.fromkeys(r["variant"] for r in writes):
        rows = [r for r in writes if r["sink"] == sink and r["variant"] == v]
        if not rows:
            continue
        write_cells.append({
            "sink": sink,
            "variant": v,
            "lines": int(rows[0]["lines"]),
            "ns_per_line": med(rows, "ns_per_line"),
            "sys_s": med(rows, "sys_s"),
            "user_s": med(rows, "user_s"),
            "instructions": med(rows, "instructions"),
            "cycles": med(rows, "cycles"),
        })

write_calls = [
    {"sink": r["sink"], "variant": r["variant"], "lines": int(r["lines"]),
     "writes": int(r["writes"]), "write_bytes": int(r["write_bytes"])}
    for r in tsv("write-calls.tsv")
]

reads = tsv("reads.tsv")
read_cells = []
for v in dict.fromkeys(r["variant"] for r in reads if r["run"] != "small"):
    rows = [r for r in reads if r["variant"] == v and r["run"] != "small"]
    read_cells.append({
        "variant": v, "input": "in.log", "lines": int(rows[0]["lines"]),
        "checksums": sorted(set(r["checksum"] for r in rows)),
        "ns_per_line": med(rows, "ns_per_line"), "instructions": med(rows, "instructions"),
        "sys_s": med(rows, "sys_s"), "user_s": med(rows, "user_s"),
        "peak_bytes": med(rows, "peak_bytes"),
    })
for r in reads:
    if r["run"] == "small":
        read_cells.append({
            "variant": r["variant"], "input": "in-20k.log", "lines": int(r["lines"]),
            "checksums": [r["checksum"]],
            "ns_per_line": {"median": float(r["ns_per_line"]), "n": 1},
            "instructions": {"median": float(r["instructions"]), "n": 1},
            "sys_s": {"median": float(r["sys_s"]), "n": 1},
            "user_s": {"median": float(r["user_s"]), "n": 1},
            "peak_bytes": {"median": float(r["peak_bytes"]), "n": 1},
        })

read_calls = [
    {"input": r["input"], "variant": r["variant"], "reads": int(r["reads"]), "read_bytes": int(r["read_bytes"])}
    for r in tsv("read-calls.tsv")
]
allocs = [
    {"mode": r["mode"], "variant": r["variant"], "lines": int(r["lines"]),
     "allocs": int(r["allocs"]), "allocs_per_line": float(r["allocs_per_line"])}
    for r in tsv("allocs.tsv")
]

exit_info = {}
for line in open(f"{WORK}/exit.txt"):
    if line.startswith("---"):
        break
    k, _, v = line.rstrip("\n").partition("\t")
    exit_info[k] = int(v)

def profile_shares(v):
    """Share of 1 ms samples under iobench::main by leaf: write(2) vs formatting."""
    path = f"{WORK}/{v}.folded"
    try:
        lines = open(path).read().splitlines()
    except FileNotFoundError:
        return None
    tot = sys_w = fmt = 0
    for ln in lines:
        stack, _, n = ln.rpartition(" ")
        if "iobench::main" not in stack:
            continue
        n = int(n)
        tot += n
        leaf = stack.split(";")[-1]
        if leaf in ("write", "writev"):
            sys_w += n
        elif "core::fmt" in stack:
            fmt += n
    return {"samples": tot, "write_syscall": sys_w / tot, "formatting": fmt / tot,
            "other": (tot - sys_w - fmt) / tot}


write_sizes = {}
for line in open(f"{WORK}/write-sizes.txt"):
    v, _, sizes = line.strip().partition(" ")
    write_sizes[v] = [int(x) for x in sizes.strip().split(",") if x]

exit_sweep = [{k: int(v) for k, v in row.items()} for row in tsv("exit-sweep.tsv")]

out = {
    "post": "rust-stdout-line-buffered-bufwriter-measured",
    "method": "measure.sh: write runs interleaved over sink x variant, REPS runs each; "
              "ns_per_line from the in-process monotonic clock (write loop incl. final flush); "
              "sys_s and instructions from /usr/bin/time -l; write/read calls from an interposed "
              "syscount.dylib (one run). Medians over runs.",
    "env": env,
    "writes": write_cells,
    "write_calls": write_calls,
    "reads": read_cells,
    "read_calls": read_calls,
    "allocs": allocs,
    "bufwriter_exit": exit_info,
    "first_write_sizes": write_sizes,
    "bufwriter_exit_sweep": exit_sweep,
    "profiles_pipe": {v: profile_shares(v) for v in ("println", "bufwriter")},
}
with open(OUT, "w") as f:
    json.dump(out, f, indent=1)
    f.write("\n")
print(f"wrote {OUT}")
