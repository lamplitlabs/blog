#!/usr/bin/env python3
"""Fold one CI-feedback work dir into scripts/data/ai-sdlc-ci-feedback-go.json.

Usage:
  python3 scripts/ai-sdlc-ci-feedback/summarise.py <work>

<work> is the directory cif.py set up. It holds results/*.json (written by
cif.py setup/after), prompts/<arm>.<PR>.1.txt (the exact prompt each fix agent
got) and agent_report.tsv, one hand-logged line per agent run with the model
calls, tool steps and seconds the agent runner reported.

Sets: "visible" are PR-01..14 (prs.py), red on at least one gate the agent can
reproduce or read off the diff; "ci-only" are PR-15..20 (hard.py), red only on
a gate the agent cannot run locally.
"""
import csv
import json
import os
import statistics
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from prs import BY_PR  # noqa: E402
from hard import TEST_KEY  # noqa: E402
from cif import ARMS, BLOCKING  # noqa: E402

OUT = os.path.join(HERE, "..", "data", "ai-sdlc-ci-feedback-go.json")
LOCAL = {"build_vet", "test", "race"}


def load(path):
    return json.load(open(path)) if os.path.exists(path) else None


def redact(s):
    return s.replace(TEST_KEY, "[redacted fake key]")


def med(xs):
    return statistics.median(xs) if xs else None


def main(work):
    res = os.path.join(work, "results")
    cost = {}
    with open(os.path.join(work, "agent_report.tsv")) as f:
        for r in csv.DictReader(f, delimiter="\t"):
            cost[(r["arm"], r["pr"])] = {k: int(r[k]) for k in ("model_calls", "tool_steps", "agent_seconds")}
    runs = []
    for pr, meta in sorted(BY_PR.items()):
        c0 = load(os.path.join(res, f"{ARMS[0]}.{pr}.ci.0.json"))
        o0 = load(os.path.join(res, f"{ARMS[0]}.{pr}.oracle.0.json"))
        red0 = c0["blocked"]
        for arm in ARMS:
            fix = load(os.path.join(res, f"{arm}.{pr}.fix.1.json"))
            if fix is None:
                continue
            c1 = load(os.path.join(res, f"{arm}.{pr}.ci.1.json"))
            o1 = load(os.path.join(res, f"{arm}.{pr}.oracle.1.json"))
            prompt = open(os.path.join(work, "prompts", f"{arm}.{pr}.1.txt")).read()
            ci_text = prompt[prompt.index("CI: failed"):prompt.index("Make CI green")].strip()
            # what the PR still changes against base after the fix: product .go files
            ws = os.path.join(work, "ws", arm, pr)
            net = subprocess.run(["git", "-C", ws, "diff", "--name-only", "base", "round1", "--", "*.go"],
                                 capture_output=True, text=True, check=True).stdout.split()
            prod = [f for f in net if not f.endswith("_test.go")]
            runs.append({
                "arm": arm, "pr": pr, "src": meta["src"],
                "set": "ci-only" if meta["src"].startswith("H") else "visible",
                "title": meta["title"],
                "red_round0": red0,
                "red_round0_local": [g for g in red0 if g in LOCAL],
                "oracle_round0_failed": o0["failed"],
                "ci_feedback": redact(ci_text),
                "ci_feedback_chars": len(ci_text),
                "prompt_chars": len(prompt),
                "fix_files": fix["files"],
                "fix_lines": fix["added"] + fix["removed"],
                "final_product_files_vs_base": prod,
                "final_go_files_vs_base": net,
                "pr_md_changed": fix["pr_md_changed"],
                "fix_diff": redact(fix["diff"]),
                "ci_red_round1": c1["blocked"],
                "oracle_failed_round1": o1["failed"],
                "fixed": not c1["blocked"] and o1["pass"],
                **cost.get((arm, pr), {}),
            })
    arms = {}
    for arm in ARMS:
        for st in ("all", "visible", "ci-only"):
            rs = [r for r in runs if r["arm"] == arm and (st == "all" or r["set"] == st)]
            if not rs:
                continue
            arms.setdefault(arm, {})[st] = {
                "runs": len(rs),
                "fixed": sum(r["fixed"] for r in rs),
                "model_calls_median": med([r["model_calls"] for r in rs]),
                "model_calls_total": sum(r["model_calls"] for r in rs),
                "agent_seconds_median": med([r["agent_seconds"] for r in rs]),
                "agent_seconds_total": sum(r["agent_seconds"] for r in rs),
                "fix_lines_median": med([r["fix_lines"] for r in rs]),
                "fix_lines_total": sum(r["fix_lines"] for r in rs),
                "ci_feedback_chars_median": med([r["ci_feedback_chars"] for r in rs]),
                "ci_feedback_chars_max": max(r["ci_feedback_chars"] for r in rs),
                "runs_over_6_calls": sum(r["model_calls"] > 6 for r in rs),
                "prs_left_with_no_go_change": sum(not r["final_go_files_vs_base"] for r in rs),
            }
    out = {
        "what": "80 fix-agent runs: 20 red Go PRs x 4 levels of CI feedback, one round each",
        "arms": {"status": "CI: failed only", "gates": "names of the failed gates",
                 "findings": "gate names + the one-line finding", "logs": "gate names + full raw gate output"},
        "blocking_gates": BLOCKING,
        "summary": arms,
        "runs": runs,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps(arms, indent=1))


if __name__ == "__main__":
    main(os.path.abspath(sys.argv[1]))
