#!/usr/bin/env python3
"""Read main's first-parent merge history and describe every agent pull request.

For each merge on main: the branch name, the job id (its UTC start stamp is in the
name), first and last commit times on the branch, the merge time, the commits, the
files and lines it changed, and what kind of change it was (new post, gate, fix).
Writes scripts/data/ai-native-sdlc-history.json (pass --out to change it).
Only git and the Python standard library are needed.
"""
import argparse, datetime as dt, json, re, statistics, subprocess, sys
from pathlib import Path

ROOT = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip())


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], text=True)


def ts(iso):
    return dt.datetime.fromisoformat(iso).astimezone(dt.timezone.utc)


def kind_of(files, subjects):
    new_posts = [f for s, f in files if s == "A" and f.startswith("_posts/") and f.endswith(".md")]
    if new_posts:
        return "new post"
    if any(f == "tools/test.sh" for _, f in files):
        return "gate (tools/test.sh)"
    if any(f.startswith("_posts/") for _, f in files):
        return "post fix"
    return "site/tooling fix"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rev", default="HEAD")
    ap.add_argument("--out", default=str(ROOT / "scripts/data/ai-native-sdlc-history.json"))
    ap.add_argument("--gates", help="TSV from replay_gates.sh (PR tips)")
    ap.add_argument("--full", help="TSV from replay_full.sh (each merge's own tools/test.sh)")
    ap.add_argument("--gates-merge", help="TSV from REPLAY_ON=merge replay_gates.sh (main after each merge)")
    a = ap.parse_args()

    prs = []
    for line in git("log", "--first-parent", "--merges", "--format=%H|%P|%cI|%s", a.rev).splitlines():
        merge, parents, merged_at, subject = line.split("|", 3)
        base, tip = parents.split()[:2]
        m = re.search(r"from \S+?/((?:hive|pulse|evolve)/\S+)$", subject) or re.search(r"Merge (\S+) ", subject)
        branch = m.group(1) if m else subject
        commits = []
        for c in git("log", "--no-merges", "--format=%H|%an|%cI|%s", f"{base}..{tip}").splitlines():
            h, an, ci, s = c.split("|", 3)
            commits.append({"sha": h[:7], "author": an, "at": ci, "subject": s})
        files = []
        for f in git("diff", "--name-status", "-M", base, merge).splitlines():
            parts = f.split("\t"); st, path = parts[0][0], parts[-1]
            files.append((st, path))
        num = git("diff", "--numstat", base, merge).splitlines()
        added = sum(int(x.split("\t")[0]) for x in num if x.split("\t")[0].isdigit())
        deleted = sum(int(x.split("\t")[1]) for x in num if x.split("\t")[1].isdigit())
        jm = re.search(r"job-(\d{8}T\d{6}Z)", branch)
        job_start = dt.datetime.strptime(jm.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=dt.timezone.utc) if jm else None
        times = sorted(ts(c["at"]) for c in commits)
        merged = ts(merged_at)
        rec = {
            "merge": merge[:7],
            "branch": branch,
            "merged_at": merged.isoformat(),
            "commits": len(commits),
            "authors": sorted({c["author"] for c in commits}),
            "files": len(files),
            "lines_added": added,
            "lines_deleted": deleted,
            "kind": kind_of(files, [c["subject"] for c in commits]),
            "new_posts": [p for s, p in files if s == "A" and p.startswith("_posts/") and p.endswith(".md")],
            "new_images": sum(1 for s, p in files if s == "A" and p.startswith("assets/img/") and p.endswith((".webp", ".png", ".jpg", ".svg"))),
            "test_sh_changed": any(p == "tools/test.sh" for _, p in files),
            "agent_hours": round((times[-1] - job_start).total_seconds() / 3600, 2) if job_start and times else None,
            "review_wait_hours": round((merged - times[-1]).total_seconds() / 3600, 2) if times else None,
            "lead_hours": round((merged - job_start).total_seconds() / 3600, 2) if job_start else None,
            "tip": tip[:7],
        }
        prs.append(rec)
    prs.reverse()

    def read_gates(path, field):
        gates = {}
        for line in Path(path).read_text().splitlines():
            merge, tip, check, rc, secs = line.split("\t")
            g = gates.setdefault(merge[:7], {"fail": [], "seconds": 0.0})
            if rc != "0":
                g["fail"].append(check)
            g["seconds"] += float(secs)
        for p in prs:
            if p["merge"] in gates:
                p[field + "_failed"] = gates[p["merge"]]["fail"]
                p[field + "_seconds"] = round(gates[p["merge"]]["seconds"], 1)
        return gates

    gate_sets = []
    if a.gates:
        read_gates(a.gates, "gates_tip")
        gate_sets.append("gates_tip")
    if a.gates_merge:
        read_gates(a.gates_merge, "gates_merge")
        gate_sets.append("gates_merge")

    def stats(key, sel=lambda p: True):
        v = [p[key] for p in prs if sel(p) and p.get(key) is not None]
        if not v:
            return None
        v.sort()
        return {"n": len(v), "median": round(statistics.median(v), 2),
                "p90": round(v[min(len(v) - 1, int(0.9 * len(v)))], 2), "max": round(v[-1], 2)}

    kinds = {}
    for p in prs:
        kinds[p["kind"]] = kinds.get(p["kind"], 0) + 1
    first, last = ts(prs[0]["merged_at"]), ts(prs[-1]["merged_at"])
    summary = {
        "prs": len(prs),
        "window_days": round((last - first).total_seconds() / 86400, 1),
        "first_merge": prs[0]["merged_at"], "last_merge": prs[-1]["merged_at"],
        "kinds": kinds,
        "agents": len({x for p in prs for x in p["authors"] if " " not in x}),  # agent names have no space; the owner's does
        "new_posts": sum(len(p["new_posts"]) for p in prs),
        "new_images": sum(p["new_images"] for p in prs),
        "agent_hours": stats("agent_hours"),
        "review_wait_hours": stats("review_wait_hours"),
        "lead_hours": stats("lead_hours"),
        "agent_hours_new_post": stats("agent_hours", lambda p: p["kind"] == "new post"),
        "commits_per_pr": stats("commits"),
        "lines_added": stats("lines_added"),
        "files": stats("files"),
    }
    for f in gate_sets:
        by = {}
        for p in prs:
            for c in p.get(f + "_failed", []):
                by[c] = by.get(c, 0) + 1
        summary[f] = {"checked": sum(1 for p in prs if f + "_failed" in p),
                      "failed_prs": sum(1 for p in prs if p.get(f + "_failed")),
                      "failed_prs_excluding_rename": sum(1 for p in prs if set(p.get(f + "_failed", [])) - {"check_old_product_name"}),
                      "failed_by_check": by,
                      "seconds_per_tree": stats(f + "_seconds")}

    if a.full:
        full = {}
        for line in Path(a.full).read_text().splitlines():
            merge, rc, secs, err = (line.split("\t") + [""])[:4]
            full[merge[:7]] = (int(rc), float(secs), err)
        for p in prs:
            if p["merge"] in full:
                rc, secs, err = full[p["merge"]]
                p["own_rules_rc"], p["own_rules_seconds"], p["own_rules_error"] = rc, secs, err
        summary["own_rules"] = {"checked": sum(1 for p in prs if "own_rules_rc" in p),
                                "red": sum(1 for p in prs if p.get("own_rules_rc", 0) != 0),
                                "seconds_green_run": stats("own_rules_seconds", lambda p: p.get("own_rules_rc") == 0)}
        # Red windows: from the merge that turned main red to the next merge that made it green.
        windows, start = [], None
        for p in prs:
            if "own_rules_rc" not in p:
                continue
            if p["own_rules_rc"] != 0 and start is None:
                start = p
            elif p["own_rules_rc"] == 0 and start is not None:
                windows.append({"red_from": start["merge"], "branch": start["branch"], "error": start["own_rules_error"],
                                "green_again": p["merge"], "fixed_by": p["branch"],
                                "hours": round((ts(p["merged_at"]) - ts(start["merged_at"])).total_seconds() / 3600, 1)})
                start = None
        summary["own_rules"]["red_windows"] = windows

    # How the gate script grew: every commit that touched tools/test.sh, with the
    # number of check_/report_ calls in main() and the script's length.
    growth = []
    for line in git("log", "--reverse", "--format=%h|%cI|%an|%s", a.rev, "--", "tools/test.sh").splitlines():
        h, at, an, subj = line.split("|", 3)
        body = git("show", f"{h}:tools/test.sh")
        main_body = body[body.index("main() {"):]
        main_body = main_body[:main_body.index("\n}\n")]
        calls = [l.strip() for l in main_body.splitlines() if re.match(r"\s*(check|report)_\w+\s*$", l)]
        growth.append({"sha": h, "at": at, "author": an, "subject": subj, "gates": len(calls), "lines": body.count("\n")})
    summary["gate_growth"] = growth
    out = {"generated_from": git("rev-parse", "--short", a.rev).strip(), "summary": summary, "prs": prs}
    Path(a.out).write_text(json.dumps(out, indent=1) + "\n")
    json.dump(summary, sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    main()
