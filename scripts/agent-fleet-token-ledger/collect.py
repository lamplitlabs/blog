#!/usr/bin/env python3
"""Export every agent run on this blog in a date window, with its tokens, to runs.json.

Usage (from the repository root, on the machine that runs Hive):
  python3 scripts/agent-fleet-token-ledger/collect.py [FROM] [TO] > scripts/agent-fleet-token-ledger/runs.json

FROM and TO are UTC dates (TO exclusive); the defaults are the window the post uses.
Hive's store (~/.hive/hive.sqlite) is opened read-only. Only numbers, ids, the job
kind and the pull request a run belongs to are kept: no titles, summaries, logs or paths.
Whether a merged pull request added a post comes from this repository's own merge commits.
"""
import json, os, re, sqlite3, subprocess, sys

FROM = sys.argv[1] if len(sys.argv) > 1 else "2026-11-09"
TO = sys.argv[2] if len(sys.argv) > 2 else "2026-12-10"
db = sqlite3.connect(f"file:{os.path.expanduser('~/.hive/hive.sqlite')}?mode=ro", uri=True)


def pr_adds_post():
    """PR number -> True when its merge commit added a file under _posts/."""
    out = {}
    log = subprocess.run(["git", "log", "--merges", "--format=%H %s"], capture_output=True, text=True, check=True).stdout
    for line in log.splitlines():
        sha, subj = line.split(" ", 1)
        m = re.match(r"Merge pull request #(\d+) ", subj)
        if not m:
            continue
        added = subprocess.run(["git", "diff", "--diff-filter=A", "--name-only", f"{sha}^1", sha, "--", "_posts"],
                               capture_output=True, text=True, check=True).stdout.split()
        out[int(m.group(1))] = bool(added)
    return out


def main():
    merged = {}  # job id -> (pr number, kind of landing, merged at)
    for (d,) in db.execute("select detail from events where action='land.merged' and json_valid(detail) "
                           "and json_extract(detail,'$.project')='blog'"):
        d = json.loads(d)
        for j in d.get("jobs") or []:
            merged[j] = (d.get("number"), d.get("kind"), d.get("merged_at"))
    models = {}
    for run_id, model, calls in db.execute("select run_id, max(model), sum(calls) from harness_sessions "
                                           "where project='blog' and run_id != '' group by run_id"):
        models[run_id] = (model, calls)
    adds = pr_adds_post()
    rows = []
    q = ("select r.id, r.job_id, j.kind, r.started_at, r.seconds, r.status, r.outcome, r.commits, "
         "r.prompt_tokens, r.completion_tokens, j.title from runs r join jobs j on j.id = r.job_id "
         "where r.project='blog' and r.started_at >= ? and r.started_at < ? order by r.started_at")
    for rid, job, kind, at, secs, status, outcome, commits, pt, ct, title in db.execute(q, (FROM, TO)):
        m = re.match(r"Review PR #(\d+):", title)
        pr, how, merged_at = merged.get(job, (None, None, None))
        model, calls = models.get(rid, ("", 0))
        rows.append({
            "run": rid, "job": job, "kind": kind, "started_at": at, "seconds": round(secs or 0, 1),
            "status": status, "outcome": outcome, "commits": commits,
            "prompt_tokens": pt, "completion_tokens": ct, "model_calls": calls, "model": model,
            "merged_pr": pr, "merged_as": how, "merged_at": merged_at,
            "pr_added_post": adds.get(pr) if pr else None,
            "reviews_pr": int(m.group(1)) if m else None,
        })
    json.dump({"window": [FROM, TO], "runs": rows}, sys.stdout, indent=0)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
