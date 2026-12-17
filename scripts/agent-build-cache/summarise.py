#!/usr/bin/env python3
"""Summarise measure.py's runs.jsonl into scripts/data/agent-build-cache.json.

    python3 scripts/agent-build-cache/summarise.py <work-dir>

Medians over the rounds (the host is shared and its load varies), with the
min and max next to them so the spread stays visible.
"""
import json
import os
import statistics
import sys

work = sys.argv[1]
OUT = "scripts/data/agent-build-cache.json"
rows = [json.loads(l) for l in open(os.path.join(work, "runs.jsonl"))]
envs = [json.loads(l) for l in open(os.path.join(work, "env.jsonl"))]
env = {**envs[0], "invocations": envs}

SCEN = ["cold", "rerun", "warm_same", "warm_edit", "fleet4_cold", "fleet4_warm", "release_cold", "release_warm_edit"]
out = {"env": env, "timing": {}, "race": {}, "cache_mb": {}}
for lang in ("rust", "go"):
    t = {}
    for s in SCEN:
        r = [x for x in rows if x["lang"] == lang and x["scenario"] == s]
        if not r:
            continue
        w = [x["wall_s"] for x in r]
        t[s] = {
            "n": len(w),
            "median_s": round(statistics.median(w), 2),
            "min_s": round(min(w), 2),
            "max_s": round(max(w), 2),
            "all_rc_zero": all(x["rc"] == 0 for x in r),
        }
        if "tag_ok" in r[0]:
            t[s]["tag_ok"] = sum(1 for x in r if x["tag_ok"])
        if "load1" in r[0]:
            t[s]["load1_median"] = round(statistics.median(x["load1"] for x in r), 1)
    out["timing"][lang] = t
    c = {}
    for s in ("cold", "warm_edit", "fleet4_cold", "release_cold"):
        r = [x["cache_kb"] for x in rows if x["lang"] == lang and x["scenario"] == s]
        if r:
            c[s] = round(statistics.median(r) / 1024)
    out["cache_mb"][lang] = c
    rc = {}
    for order in ("race", "control", "race_touch"):
        r = [x for x in rows if x["lang"] == lang and x["scenario"] == order]
        rc[order] = {
            "trials": len(r),
            "b_tests_failed": sum(1 for x in r if x["b_tests_failed"]),
            "b_program_tag_b": sum(1 for x in r if x["b_program_tag"] == "b"),
            "b_program_tag_a": sum(1 for x in r if x["b_program_tag"] == "a"),
        }
    out["race"][lang] = rc

for lang in ("rust", "go"):
    t = out["timing"][lang]
    out["timing"][lang]["speedup_cold_over_warm_edit"] = round(t["cold"]["median_s"] / t["warm_edit"]["median_s"], 1)
    out["timing"][lang]["fleet4_cold_over_single_cold"] = round(t["fleet4_cold"]["median_s"] / t["cold"]["median_s"], 2)
    if "release_cold" in t and "release_warm_edit" in t:
        t["speedup_release_cold_over_release_warm_edit"] = round(t["release_cold"]["median_s"] / t["release_warm_edit"]["median_s"], 1)

os.makedirs(os.path.dirname(OUT), exist_ok=True)
json.dump(out, open(OUT, "w"), indent=1)
print(json.dumps(out, indent=1))
