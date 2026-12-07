#!/usr/bin/env python3
"""Export one project's Hive self-improvement (RSI) experiments, redacted.

Reads the JSON that `hive evolve archive --json` and `hive evolve lineage --json`
print, plus (optionally) the Hive store read-only for each experiment's run
time and the time its suggestion was posted. Writes one row per experiment
with no local paths (no sandbox, patch or repo path), so the file can be
committed.

    hive evolve archive --project blog --json > /tmp/archive.json
    hive evolve lineage --project blog --json > /tmp/lineage.json
    python3 scripts/hive-rsi-loop/collect.py /tmp/archive.json /tmp/lineage.json \
        --store ~/.hive/hive.sqlite > scripts/hive-rsi-loop/experiments.json
"""
import argparse, json, re, sqlite3, sys


def fixtures(side):
    out = []
    for f in (side or {}).get("fixtures", []):
        row = {"name": f["name"], "kind": f.get("kind", ""), "score": f.get("score"), "weight": f.get("weight", 1)}
        if "runs" in f:
            row["runs"] = f["runs"]
        out.append(row)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("archive")
    ap.add_argument("lineage")
    ap.add_argument("--store", help="Hive's sqlite store, opened read-only")
    a = ap.parse_args()
    arch = {r["id"]: r for r in json.load(open(a.archive))["archive"]}
    lin = json.load(open(a.lineage))["lineage"]
    db = None
    if a.store:
        db = sqlite3.connect(f"file:{a.store}?mode=ro", uri=True)
    rows = []
    for x in lin:
        r = arch[x["id"]]
        fj = r.get("fixtures") or {}
        if isinstance(fj, str):
            try:
                fj = json.loads(fj)
            except ValueError:
                fj = {}
        run_s = sugg_at = None
        if db is not None:
            got = db.execute("select seconds from runs where id=?", (r.get("run_id", ""),)).fetchone()
            run_s = got and got[0]
            got = db.execute("select date from posts where id=?", (r.get("suggestion_post", ""),)).fetchone()
            sugg_at = got and got[0]
        note = re.sub(r"/Users/[^\s;,)]+", "<path>", r.get("note", ""))
        rows.append({
            "id": r["id"], "at": r["at"], "parent": r.get("parent", ""),
            "hypothesis": r.get("hypothesis", ""), "branch": r.get("branch", ""),
            "baseline_score": r["baseline_score"], "variant_score": r["variant_score"],
            "tolerance": r["tolerance"], "kept": bool(r["kept"]), "outcome": x["outcome"],
            "suggested_at": sugg_at, "run_seconds": run_s,
            "baseline": fixtures(fj.get("baseline") if isinstance(fj, dict) else None),
            "variant": fixtures(fj.get("variant") if isinstance(fj, dict) else None),
            "note": note[:600],
        })
    rows.sort(key=lambda r: r["at"])
    json.dump(rows, sys.stdout, indent=1)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
