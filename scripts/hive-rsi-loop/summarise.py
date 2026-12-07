#!/usr/bin/env python3
"""Summarise scripts/hive-rsi-loop/experiments.json -> scripts/data/hive-rsi-loop-blog.json."""
import collections, json, re, statistics, sys
from datetime import datetime

SRC = sys.argv[1] if len(sys.argv) > 1 else "scripts/hive-rsi-loop/experiments.json"
DST = sys.argv[2] if len(sys.argv) > 2 else "scripts/data/hive-rsi-loop-blog.json"
JUDGED = re.compile(r"^(starter-.*|H\d+)$")  # fixtures an LLM judge scores
CARD_FIXTURE_FROM = "2026-10-31"  # first experiment scored with its own card-check


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


rows = [r for r in json.load(open(SRC)) if r["hypothesis"] != "baseline"]
out = {"experiments": len(rows), "first": rows[0]["at"], "last": rows[-1]["at"]}
out["outcomes"] = dict(collections.Counter(r["outcome"] for r in rows))
out["kept"] = sum(r["kept"] for r in rows)
out["kept_by_outcome"] = {o: sum(1 for r in rows if r["outcome"] == o and r["kept"]) for o in out["outcomes"]}

by_month = collections.defaultdict(collections.Counter)
for r in rows:
    by_month[r["at"][:7]][r["outcome"]] += 1
out["by_month"] = {m: dict(c) for m, c in sorted(by_month.items())}

def era(r):
    return "with_card_check" if any(f["name"] == "card-check" for f in r["baseline"]) else "without_card_check"
eras = collections.defaultdict(collections.Counter)
for r in rows:
    eras[era(r)][r["outcome"]] += 1
out["by_era"] = {k: dict(v) for k, v in eras.items()}

decisive = []
for r in rows:
    if r["outcome"] == "neutral":
        continue
    b = {f["name"]: f["score"] for f in r["baseline"]}
    v = {f["name"]: f["score"] for f in r["variant"]}
    moved = sorted(n for n in b if n in v and b[n] != v[n])
    what = "judged fixture only" if moved and all(JUDGED.match(n) for n in moved) else "count or card check"
    decisive.append({"id": r["id"], "at": r["at"][:10], "outcome": r["outcome"], "moved": moved, "what": what,
                     "delta": round(r["variant_score"] - r["baseline_score"], 4)})
out["decisive"] = decisive
out["decisive_by_what"] = {w: dict(collections.Counter(d["outcome"] for d in decisive if d["what"] == w))
                           for w in sorted({d["what"] for d in decisive})}
t2 = [d for d in decisive if d["moved"] == ["starter-tier2-proposes-first"]]
out["tier2_fixture_alone"] = {"decided": len(t2), "outcomes": dict(collections.Counter(d["outcome"] for d in t2)),
                              "first": t2[0]["at"], "last": t2[-1]["at"]}

# Judge fixtures scored three times (from the first row that records runs)
sides = flaps = 0
flap_names = collections.Counter()
first_runs = None
for r in rows:
    for side in (r["baseline"], r["variant"]):
        for f in side:
            if "runs" in f:
                first_runs = first_runs or r["at"]
                sides += 1
                if len(set(f["runs"])) > 1:
                    flaps += 1
                    flap_names[f["name"]] += 1
out["judge_repeats"] = {"since": first_runs, "fixture_scorings": sides, "disagreed_within_3_runs": flaps,
                        "by_fixture": dict(flap_names),
                        "remeasured_before_discard": sum("hinged on" in r["note"] for r in rows),
                        "gain_confirmed_twice": sum("confirmed" in r["note"] for r in rows)}

secs = [r["run_seconds"] for r in rows if r["run_seconds"]]
lag = [(ts(r["at"]) - ts(r["suggested_at"])).total_seconds() / 3600 for r in rows if r["suggested_at"]]
q = lambda xs, p: sorted(xs)[min(len(xs) - 1, int(p * len(xs)))]
out["timing"] = {"run_minutes_median": round(statistics.median(secs) / 60, 1), "run_minutes_p90": round(q(secs, .9) / 60, 1),
                 "suggestion_to_decision_hours_median": round(statistics.median(lag), 1),
                 "suggestion_to_decision_hours_p90": round(q(lag, .9), 1), "n": len(lag)}
out["built_on_parent"] = sum(1 for r in rows if r["parent"])
out["fixture_count"] = {"first": len(rows[0]["baseline"]), "last": len(rows[-1]["baseline"])}
json.dump(out, open(DST, "w"), indent=1)
print(json.dumps({k: out[k] for k in ("experiments", "outcomes", "kept", "kept_by_outcome", "by_month", "by_era", "decisive_by_what", "tier2_fixture_alone", "judge_repeats", "timing", "built_on_parent", "fixture_count")}, indent=1))
