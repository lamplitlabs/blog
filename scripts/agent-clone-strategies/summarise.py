#!/usr/bin/env python3
"""Summarise measure.py's runs.jsonl into scripts/data/agent-clone-strategies.json.

    python3 scripts/agent-clone-strategies/summarise.py <work-dir> [--build <build_compare.json>]

Per repo, strategy and op: median seconds with min and max (the host is
shared and its load varies), median on-demand fetches, the result checks
(right answer or not) and the clone's .git size. --build adds the output of
build_compare.sh as "site_build".
"""
import json
import os
import statistics
import sys

work = sys.argv[1]
OUT = "scripts/data/agent-clone-strategies.json"
rows = [json.loads(l) for l in open(os.path.join(work, "runs.jsonl"))]
envs = [json.loads(l) for l in open(os.path.join(work, "env.jsonl"))]
ref = json.load(open(os.path.join(work, "reference.json")))


def med(xs):
    return round(statistics.median(xs), 3) if xs else None


def correct(r):
    op = r["op"]
    if r["rc"] != 0:
        return False
    if op == "log_path":
        return r["value"] == r["expected"]
    if op == "blame":
        return r["same_commit"] == r["lines_expected"] == r["lines"]
    if op == "lastmod":
        return r["posts"] == r["posts_expected"] and r["multi"] == r["multi_expected"]
    if op == "describe":
        return r["value"] == r["expected"]
    if op == "sync":
        return bool(r["merged"])
    return True


out = {"env": envs, "reference": ref, "repos": {}}
for repo in sorted({r["repo"] for r in rows}):
    R = out["repos"][repo] = {}
    for strat in dict.fromkeys(r["strategy"] for r in rows if r["repo"] == repo):
        S = R[strat] = {}
        for op in dict.fromkeys(r["op"] for r in rows if r["repo"] == repo and r["strategy"] == strat):
            xs = [r for r in rows if r["repo"] == repo and r["strategy"] == strat and r["op"] == op]
            secs = [x["seconds"] for x in xs]
            o = {
                "n": len(xs),
                "median_s": med(secs),
                "min_s": round(min(secs), 3),
                "max_s": round(max(secs), 3),
                "timeouts": sum(1 for x in xs if x["rc"] == -9),
                "fetches_median": med([x["fetches"] for x in xs]),
                "correct": sum(1 for x in xs if correct(x)),
            }
            last = xs[-1]
            for k in ("git_kb", "tree_kb", "git_kb_after", "value", "expected", "posts", "multi",
                      "posts_expected", "multi_expected", "distinct_commits", "distinct_expected",
                      "same_commit", "lines", "shallow_after", "commits_after", "fetch_seconds"):
                if k in last:
                    o[k] = last[k]
            if op == "sync":
                o["fetch_median_s"] = med([x.get("fetch_seconds", 0) for x in xs])
            S[op] = o
        # what an agent job pays end to end: clone (+backfill) + every op after it
        per_rep = {}
        for x in rows:
            if x["repo"] == repo and x["strategy"] == strat:
                per_rep[x["rep"]] = per_rep.get(x["rep"], 0) + x["seconds"]
        S["total"] = {"median_s": med(list(per_rep.values())), "n": len(per_rep),
                      "min_s": round(min(per_rep.values()), 3), "max_s": round(max(per_rep.values()), 3)}

if "--build" in sys.argv:
    out["site_build"] = json.load(open(sys.argv[sys.argv.index("--build") + 1]))

os.makedirs(os.path.dirname(OUT), exist_ok=True)
with open(OUT, "w") as fh:
    json.dump(out, fh, indent=1)
print("wrote", OUT)
for repo, R in out["repos"].items():
    print(f"\n{repo}")
    for strat, S in R.items():
        cells = []
        for op, o in S.items():
            if op == "total":
                continue
            ok = f"{o['correct']}/{o['n']}"
            to = f" TO{o['timeouts']}" if o["timeouts"] else ""
            cells.append(f"{op}={o['median_s']}s f{o['fetches_median']} ok{ok}{to}")
        print(f"  {strat:12} total={S['total']['median_s']}s  " + "  ".join(cells))
