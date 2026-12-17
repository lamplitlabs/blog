#!/usr/bin/env python3
"""Summarise measure.py's runs.jsonl into scripts/data/agent-build-cache.json.

    python3 scripts/agent-build-cache/summarise.py <work-dir> [--out PATH]

--out defaults to scripts/data/agent-build-cache.json; the release run
(measure.py --release-reps N --langs rust) goes to
scripts/data/agent-build-cache-release.json instead, so the Go rows of the
main file stay as they are.

Medians over the rounds (the host is shared and its load varies), with the
min and max next to them so the spread stays visible.
"""
import json
import os
import statistics
import sys

work = sys.argv[1]
OUT = "scripts/data/agent-build-cache.json"
if "--out" in sys.argv:
    OUT = sys.argv[sys.argv.index("--out") + 1]
rows = [json.loads(l) for l in open(os.path.join(work, "runs.jsonl"))]
envs = [json.loads(l) for l in open(os.path.join(work, "env.jsonl"))]
env = {**envs[0], "invocations": envs}

SCEN = ["cold", "rerun", "warm_same", "warm_edit", "fleet4_cold", "fleet4_warm",
        "release_cold", "release_rerun", "release_warm_same", "release_warm_edit"]
out = {"env": env, "timing": {}, "race": {}, "cache_mb": {}}
langs = [l for l in ("rust", "go") if any(x["lang"] == l for x in rows)]
for lang in langs:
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
    for s in ("cold", "warm_edit", "fleet4_cold", "release_cold", "release_warm_edit"):
        r = [x["cache_kb"] for x in rows if x["lang"] == lang and x["scenario"] == s]
        if r:
            c[s] = round(statistics.median(r) / 1024)
    out["cache_mb"][lang] = c
    rc = {}
    for order in ("race", "control", "race_touch"):
        r = [x for x in rows if x["lang"] == lang and x["scenario"] == order]
        if not r:
            continue
        rc[order] = {
            "trials": len(r),
            "b_tests_failed": sum(1 for x in r if x["b_tests_failed"]),
            "b_program_tag_b": sum(1 for x in r if x["b_program_tag"] == "b"),
            "b_program_tag_a": sum(1 for x in r if x["b_program_tag"] == "a"),
        }
    if rc:
        out["race"][lang] = rc


def med(t, s):
    return t[s]["median_s"] if s in t else None


for lang in langs:
    t = out["timing"][lang]
    if med(t, "cold") and med(t, "warm_edit"):
        t["speedup_cold_over_warm_edit"] = round(t["cold"]["median_s"] / t["warm_edit"]["median_s"], 1)
    if med(t, "cold") and med(t, "fleet4_cold"):
        t["fleet4_cold_over_single_cold"] = round(t["fleet4_cold"]["median_s"] / t["cold"]["median_s"], 2)
    if med(t, "release_cold") and med(t, "release_warm_edit"):
        t["release_speedup_cold_over_warm_edit"] = round(t["release_cold"]["median_s"] / t["release_warm_edit"]["median_s"], 1)
    if med(t, "release_cold") and med(t, "cold"):
        t["release_cold_over_debug_cold"] = round(t["release_cold"]["median_s"] / t["cold"]["median_s"], 2)

os.makedirs(os.path.dirname(OUT), exist_ok=True)
json.dump(out, open(OUT, "w"), indent=1)
print(json.dumps(out, indent=1))
