#!/usr/bin/env python3
"""Summarise runs.json -> scripts/data/agent-fleet-token-ledger.json (the numbers in the post)."""
import collections, json, statistics, sys

SRC = sys.argv[1] if len(sys.argv) > 1 else "scripts/agent-fleet-token-ledger/runs.json"
DST = sys.argv[2] if len(sys.argv) > 2 else "scripts/data/agent-fleet-token-ledger.json"
KINDS = ["improve", "experiment", "task", "lead", "review", "reflect", "ballot"]
BUILD = {"improve", "experiment", "task"}  # kinds whose job writes the change itself
LOOP_PR = 96  # the pull request whose review was re-queued 505 times on 2 December

D = json.load(open(SRC))
R = D["runs"]
tok = lambda r: r["prompt_tokens"] + r["completion_tokens"]
total = sum(tok(r) for r in R)
out = {"window": D["window"], "runs": len(R), "days": 31,
       "tokens": total,
       "prompt_tokens": sum(r["prompt_tokens"] for r in R),
       "completion_tokens": sum(r["completion_tokens"] for r in R),
       "model_calls": sum(r["model_calls"] for r in R),
       "runs_without_tokens": sum(1 for r in R if r["prompt_tokens"] == 0),
       "hours": round(sum(r["seconds"] for r in R) / 3600, 1)}
out["prompt_share"] = round(out["prompt_tokens"] / total, 4)
out["models"] = dict(collections.Counter(r["model"] for r in R if r["model"]))

by = {}
for k in KINDS:
    rs = [r for r in R if r["kind"] == k]
    t = sorted(tok(r) for r in rs if r["prompt_tokens"] > 0)
    calls = sum(r["model_calls"] for r in rs)
    by[k] = {"runs": len(rs), "tokens": sum(t), "share": round(sum(t) / total, 4),
             "hours": round(sum(r["seconds"] for r in rs) / 3600, 2),
             "median_tokens_per_run": int(statistics.median(t)) if t else 0,
             "model_calls": calls,
             "prompt_tokens_per_call": int(sum(r["prompt_tokens"] for r in rs) / calls) if calls else 0,
             "commits": sum(r["commits"] for r in rs)}
out["by_kind"] = by

# Which tokens ended up in a merged pull request?
merged = [r for r in R if r["merged_pr"]]
prs = collections.defaultdict(lambda: {"tokens": 0, "runs": 0, "post": None, "as": None, "kinds": set()})
for r in merged:
    p = prs[r["merged_pr"]]
    p["tokens"] += tok(r); p["runs"] += 1; p["post"] = r["pr_added_post"]; p["as"] = r["merged_as"]; p["kinds"].add(r["kind"])
# A merge that adds a post counts as a post PR only when a writing job built it: lead and
# reflect PRs that stacked on another branch carried that branch's post in (26 Nov duplicates).
carried = sorted(n for n, p in prs.items() if p["post"] and not (p["kinds"] & BUILD))
for n in carried:
    prs[n]["post"] = False
out["merged_prs"] = len(prs)
out["tokens_in_merged_jobs"] = sum(p["tokens"] for p in prs.values())
out["share_in_merged_jobs"] = round(out["tokens_in_merged_jobs"] / total, 4)
posts = sorted(p["tokens"] for p in prs.values() if p["post"])
other = sorted(p["tokens"] for p in prs.values() if not p["post"])
q = lambda xs, f: xs[min(len(xs) - 1, int(f * len(xs)))]
out["post_carried_by_stacked_prs"] = carried
out["per_merged_pr"] = {
    "post": {"n": len(posts), "median": int(statistics.median(posts)), "p10": q(posts, .1), "p90": q(posts, .9), "max": posts[-1]},
    "other": {"n": len(other), "median": int(statistics.median(other)), "p10": q(other, .1), "p90": q(other, .9), "max": other[-1]},
    "post_tokens_sorted": posts, "other_tokens_sorted": other}

# The build jobs whose tokens never reached main, by what happened to them.
lost = collections.Counter()
for r in R:
    if r["kind"] in BUILD and not r["merged_pr"]:
        lost[f'{r["status"]}/{r["outcome"] or "-"}'] += tok(r)
out["build_tokens_not_merged"] = dict(lost)
out["build_tokens_not_merged_total"] = sum(lost.values())

# Review: one PR per review run; the 2 December loop.
rev = [r for r in R if r["kind"] == "review"]
loop = [r for r in rev if r["reviews_pr"] == LOOP_PR]
normal = sorted(tok(r) for r in rev if r["reviews_pr"] != LOOP_PR)
per_pr = collections.Counter(r["reviews_pr"] for r in rev)
out["review"] = {"runs": len(rev), "tokens": sum(tok(r) for r in rev), "prs_reviewed": len(per_pr),
                 "runs_per_pr": dict(collections.Counter(per_pr.values())),
                 "loop_pr": LOOP_PR, "loop_runs": len(loop), "loop_tokens": sum(tok(r) for r in loop),
                 "loop_share_of_review": round(sum(tok(r) for r in loop) / sum(tok(r) for r in rev), 4),
                 "loop_share_of_all": round(sum(tok(r) for r in loop) / total, 4),
                 "loop_first": min(r["started_at"] for r in loop), "loop_last": max(r["started_at"] for r in loop),
                 "loop_hours": round(sum(r["seconds"] for r in loop) / 3600, 2),
                 "normal_runs": len(normal), "normal_median_tokens": int(statistics.median(normal)),
                 "normal_tokens": sum(normal)}

# Context growth: tokens per model call of improve runs, by how many calls the run made.
buckets = []
for lo, hi in [(1, 20), (20, 50), (50, 100), (100, 200), (200, 10000)]:
    xs = [r for r in R if r["kind"] == "improve" and lo <= r["model_calls"] < hi]
    if xs:
        buckets.append({"calls": [lo, hi], "runs": len(xs),
                        "median_tokens_per_call": int(statistics.median(tok(r) / r["model_calls"] for r in xs)),
                        "median_tokens_per_run": int(statistics.median(tok(r) for r in xs))})
out["improve_by_run_length"] = buckets
calls = sorted(r["model_calls"] for r in R if r["kind"] == "improve")
out["improve_calls"] = {"median": statistics.median(calls), "max": calls[-1], "over_60": sum(c > 60 for c in calls)}

# Daily tokens by kind, for the timeline chart.
daily = collections.defaultdict(collections.Counter)
for r in R:
    daily[r["started_at"][:10]][r["kind"]] += tok(r)
out["daily"] = {d: dict(c) for d, c in sorted(daily.items())}
out["daily_review_runs"] = dict(sorted(collections.Counter(r["started_at"][:10] for r in rev).items()))

json.dump(out, open(DST, "w"), indent=1)
print(json.dumps({k: v for k, v in out.items() if k not in ("daily", "per_merged_pr", "daily_review_runs")}, indent=1))
print("per_merged_pr", {k: {a: b for a, b in v.items() if a != "x"} for k, v in out["per_merged_pr"].items() if not k.endswith("sorted")})
