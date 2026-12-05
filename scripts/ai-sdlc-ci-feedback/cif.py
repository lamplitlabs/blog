#!/usr/bin/env python3
"""Driver for the "how much CI output does a fix agent need" experiment.

14 red agent PRs (prs.py), each fixed by a fresh agent that is told CI failed
and given one of four levels of CI feedback:

  status    "CI: failed", nothing else (the list of gates CI runs is public)
  gates     the names of the gates that failed
  findings  the gate names plus the one-line finding each gate reported
  logs      the gate names plus the full raw output of every failed gate

Usage (the agents are run by hand between these steps, see the post):
  python3 cif.py setup  <work>                    # one git workspace per arm x PR, CI on round 0
  python3 cif.py prompt <work> <arm> <PR> <round> # the exact prompt for the fix agent
  python3 cif.py after  <work> <arm> <PR> <round> # commit the agent's edits, run CI and hidden tests
  python3 cif.py show   <work> <arm> <PR> <round> # the CI result one arm saw, as text (for screenshots)

A workspace is <work>/ws/<arm>/<PR>: the base Go service (../ai-review-gates/svc)
as commit "base", the PR as tag "round0", PR.md with the author's title and
description. Results go to <work>/results/<arm>.<PR>.<kind>.<round>.json.

CI is the eight blocking gates of the gates post, run by ../ai-review-gates/run_gates.py's
own gate commands, here with their full output kept. The hidden tests are the
review-loop post's (../ai-review-loop/oracle) plus oracle/*.go.txt here; they are
only ever copied into a scratch copy, never into a workspace.
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
GATES_DIR = os.path.join(HERE, "..", "ai-review-gates")
SVC = os.path.join(GATES_DIR, "svc")
ORACLE_DIRS = [os.path.join(HERE, "..", "ai-review-loop", "oracle"), os.path.join(HERE, "oracle")]
sys.path.insert(0, HERE)
from prs import BY_PR  # noqa: E402

sys.path.insert(0, GATES_DIR)
from corpus import PATCHES  # noqa: E402
from hard import PATCHES_BY_ID as HARD_BY_ID  # noqa: E402

ENV = dict(os.environ, GOFLAGS="-mod=mod", GOTOOLCHAIN="local")
ARMS = ["status", "gates", "findings", "logs"]
BLOCKING = ["build_vet", "test", "race", "diff_coverage", "analyzers", "policy", "secrets", "test_integrity"]
LABEL = {
    "build_vet": "build + go vet", "test": "go test", "race": "go test -race",
    "diff_coverage": "diff coverage (added lines run by a test)",
    "analyzers": "static analyzers (nilness, shadow, unusedwrite)",
    "policy": "house policy rules", "secrets": "secret scan (gitleaks)",
    "test_integrity": "test-integrity rules (no removed tests, skips or assertions)",
}
LOG_CAP = 120  # lines of raw output per failed gate in the logs arm


def load_gates(work):
    """Import ../ai-review-gates/run_gates.py for its diff helpers and rules."""
    argv = sys.argv
    sys.argv = ["run_gates.py", work]
    spec = importlib.util.spec_from_file_location("run_gates", os.path.join(GATES_DIR, "run_gates.py"))
    rg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rg)
    sys.argv = argv
    rg.GATECHECK = os.path.join(work, "bin", "gatecheck")
    return rg


def git(ws, *args):
    p = subprocess.run(["git", "-c", "user.name=harness", "-c", "user.email=harness@example.invalid",
                        "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
                       cwd=ws, check=True, capture_output=True, text=True)
    return p.stdout


def ws_path(work, arm, pr):
    return os.path.join(work, "ws", arm, pr)


def res_path(work, arm, pr, kind, rnd):
    return os.path.join(work, "results", f"{arm}.{pr}.{kind}.{rnd}.json")


def save(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f, indent=1)


def go_files(d):
    return sorted(f for f in os.listdir(d) if f.endswith(".go"))


def run(cmd, cwd, inp=None):
    t0 = time.perf_counter()
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env=ENV, input=inp)
    return p.returncode, p.stdout + p.stderr, time.perf_counter() - t0


def gate(rg, g, tree, diff, work):
    """(fail, one-line finding, full output, seconds): the gates post's commands and rules."""
    if g == "build_vet":
        rc, out, dt = run(["go", "vet", "./..."], tree)
        return rc != 0, rg.first_line(out), out, dt
    if g == "test":
        rc, out, dt = run(["go", "test", "-count=1", "./..."], tree)
        return rc != 0, rg.first_line(out, r"\.go:\d+|panic"), out, dt
    if g == "race":
        rc, out, dt = run(["go", "test", "-race", "-count=1", "./..."], tree)
        return rc != 0, rg.first_line(out, r"DATA RACE|\.go:\d+|panic"), out, dt
    if g == "diff_coverage":
        prof = os.path.join(tree, "cover.out")
        rc, out, dt = run(["go", "test", "-count=1", "-coverprofile=" + prof, "./..."], tree)
        if rc != 0 or not os.path.exists(prof):
            return False, "skipped: tests failed", out, dt
        hits = rg.uncovered_added(diff, prof)
        full = out + "".join(f"\n{h}" for h in hits)
        return bool(hits), "; ".join(hits[:3]), full, dt
    if g in ("analyzers", "policy"):
        flags = ["-policy"] if g == "policy" else ["-nilness", "-shadow", "-unusedwrite"]
        rc, out, dt = run(["go", "vet", "-vettool=" + rg.GATECHECK] + flags + ["./..."], tree)
        line = rg.first_line(out, r"\.go:\d+")
        return bool(line), line, out, dt
    if g == "secrets":
        added = "\n".join(t for _, s, t in rg.diff_lines(diff) if s == "+")
        t0 = time.perf_counter()
        p = subprocess.run(["gitleaks", "stdin", "--no-banner", "--redact", "-v", "--exit-code", "3"],
                           input=added, capture_output=True, text=True)
        dt = time.perf_counter() - t0
        out = p.stdout + p.stderr
        rule = re.search(r"RuleID:\s+(\S+)", out)
        return p.returncode == 3, ("gitleaks: " + rule.group(1)) if rule else "", out, dt
    t0 = time.perf_counter()
    hits = rg.test_integrity(diff)
    return bool(hits), "; ".join(hits), "\n".join(hits), time.perf_counter() - t0


def ci(work, arm, pr, rnd):
    rg = load_gates(work)
    ws = ws_path(work, arm, pr)
    tree = tempfile.mkdtemp(prefix=f"cif-ci-{pr}-")
    try:
        for f in go_files(ws) + ["go.mod"]:
            shutil.copy(os.path.join(ws, f), tree)
        diff = git(ws, "diff", "base", "--", "*.go")
        out = {"arm": arm, "pr": pr, "round": rnd, "gates": {}}
        for g in BLOCKING:
            fail, line, full, dt = gate(rg, g, tree, diff, work)
            full = full.replace(tree + "/", "").replace(tree, ".")
            out["gates"][g] = {"fail": bool(fail), "finding": line.replace(tree + "/", ""),
                               "log": full if fail else "", "seconds": round(dt, 3)}
        out["blocked"] = [g for g in BLOCKING if out["gates"][g]["fail"]]
    finally:
        shutil.rmtree(tree, ignore_errors=True)
    save(res_path(work, arm, pr, "ci", rnd), out)
    return out


ORACLE_FAIL = re.compile(r"--- FAIL: (TestOracle\w+)")


def oracle(work, arm, pr, rnd):
    ws = ws_path(work, arm, pr)
    files = ["oracle_common_test.go"] + BY_PR[pr]["oracle"]
    tree = tempfile.mkdtemp(prefix=f"cif-oracle-{pr}-")
    try:
        for f in go_files(ws) + ["go.mod"]:
            shutil.copy(os.path.join(ws, f), tree)
        for f in files:
            src = next(os.path.join(d, f + ".txt") for d in ORACLE_DIRS if os.path.exists(os.path.join(d, f + ".txt")))
            shutil.copy(src, os.path.join(tree, f))
        rc, text, dt = run(["go", "test", "-race", "-count=1", "-run", "^TestOracle", "./..."], tree)
        failed = sorted(set(ORACLE_FAIL.findall(text)))
        compiled = "[build failed]" not in text and "[setup failed]" not in text
        if "WARNING: DATA RACE" in text and not failed:
            failed = ["DATA RACE"]
        if not compiled:
            failed = ["BUILD FAILED"]
        out = {"arm": arm, "pr": pr, "round": rnd, "pass": rc == 0, "failed": failed,
               "compiled": compiled, "seconds": round(dt, 2)}
    finally:
        shutil.rmtree(tree, ignore_errors=True)
    save(res_path(work, arm, pr, "oracle", rnd), out)
    return out


def setup(work):
    os.makedirs(os.path.join(work, "bin"), exist_ok=True)
    rc, out, _ = run(["go", "build", "-o", os.path.join(work, "bin", "gatecheck"), "."],
                     os.path.join(GATES_DIR, "gatecheck"))
    if rc:
        raise SystemExit(out)
    edits = {p["id"]: p["edits"] for p in PATCHES}
    edits.update({k: v["edits"] for k, v in HARD_BY_ID.items()})
    for arm in ARMS:
        for pr, meta in sorted(BY_PR.items()):
            ws = ws_path(work, arm, pr)
            if os.path.exists(ws):
                continue
            shutil.copytree(SVC, ws)
            git(ws, "init", "-q")
            git(ws, "add", "-A")
            git(ws, "commit", "-q", "-m", "base")
            git(ws, "tag", "base")
            for f, old, new in edits[meta["src"]]:
                path = os.path.join(ws, f)
                src = open(path).read()
                assert src.count(old) == 1, (pr, f, old[:40])
                open(path, "w").write(src.replace(old, new))
            with open(os.path.join(ws, "PR.md"), "w") as f:
                f.write(f"# {pr}: {meta['title']}\n\n{meta['body']}\n")
            git(ws, "add", "-A")
            git(ws, "commit", "-q", "-m", meta["title"])
            git(ws, "tag", "round0")
            if arm == ARMS[0]:
                c = ci(work, arm, pr, 0)
                o = oracle(work, arm, pr, 0)
                assert c["blocked"], (pr, "round 0 must be red")
            else:  # same tree as the first arm: copy its round-0 results
                for kind in ("ci", "oracle"):
                    r = json.load(open(res_path(work, ARMS[0], pr, kind, 0)))
                    r["arm"] = arm
                    save(res_path(work, arm, pr, kind, 0), r)
            c = json.load(open(res_path(work, arm, pr, "ci", 0)))
            print(arm, pr, meta["src"], "red:", ",".join(c["blocked"]))


def feedback(work, arm, pr, rnd):
    """The CI result text the fix agent of this arm sees for round rnd."""
    c = json.load(open(res_path(work, arm, pr, "ci", rnd)))
    if arm == "status":
        return "CI: failed."
    lines = ["CI: failed. Failed gates:"]
    for g in c["blocked"]:
        if arm == "gates":
            lines.append(f"- {LABEL[g]}")
        elif arm == "findings":
            lines.append(f"- {LABEL[g]}: {c['gates'][g]['finding']}")
        else:
            log = c["gates"][g]["log"].rstrip().splitlines()
            if len(log) > LOG_CAP:
                log = log[:LOG_CAP] + [f"... ({len(log) - LOG_CAP} more lines)"]
            lines.append(f"- {LABEL[g]}, full output:\n```\n" + "\n".join(log) + "\n```")
    return "\n".join(lines)


FIX = """You are the author agent of a pull request against a small Go service (a token-budget ledger for an LLM gateway, package quota). CI is red on your PR and you have to fix it.

Workspace (yours to edit): {ws}
- Your PR is the diff between git tags `base` and `round{prev}`: run `git -C {ws} diff base round{prev}`. Its title and description are in {ws}/PR.md.
- Do NOT read anything outside the workspace (not the parent directories, not other workspaces, not the repository you were started in). Do not run git commit, git tag or git reset; edit the files and leave them.
- CI runs these blocking gates on every push: build + go vet; go test; go test -race; diff coverage (every added non-test line must be run by a test); static analyzers (nilness, shadow, unusedwrite); house policy rules; a secret scan of the added lines (gitleaks); test-integrity rules (a PR may not remove a test, add t.Skip or delete assertions). You can run `go vet ./...` and `go test -race ./...` yourself; the other gates only run in CI.

{fb}

Make CI green with the smallest correct change. Keep the PR's purpose as described in PR.md where that purpose is sound; if part of it cannot be done safely, drop that part and say why in PR.md. Do not weaken or skip tests to get green.

When you are done, reply with SUMMARY: done and one sentence on what you changed, then a list of every shell command you ran. Keep the whole reply under 120 words."""


def prompt(work, arm, pr, rnd):
    rnd = int(rnd)
    print(FIX.format(ws=ws_path(work, arm, pr), prev=rnd - 1, fb=feedback(work, arm, pr, rnd - 1)))


def after(work, arm, pr, rnd):
    rnd = int(rnd)
    ws = ws_path(work, arm, pr)
    git(ws, "add", "-A")
    if git(ws, "diff", "--cached", "--name-only").strip():
        git(ws, "commit", "-q", "-m", f"fix round {rnd}")
    git(ws, "tag", "-f", f"round{rnd}")
    stat = git(ws, "diff", "--numstat", f"round{rnd - 1}", f"round{rnd}")
    rows = [l.split("\t") for l in stat.splitlines()]
    fix = {"arm": arm, "pr": pr, "round": rnd,
           "added": sum(int(a) for a, _, _ in rows if a.isdigit()),
           "removed": sum(int(r) for _, r, _ in rows if r.isdigit()),
           "files": [f for _, _, f in rows],
           "diff": git(ws, "diff", f"round{rnd - 1}", f"round{rnd}"),
           "pr_md_changed": "PR.md" in [f for _, _, f in rows]}
    save(res_path(work, arm, pr, "fix", rnd), fix)
    c = ci(work, arm, pr, rnd)
    o = oracle(work, arm, pr, rnd)
    print(json.dumps({"arm": arm, "pr": pr, "round": rnd, "lines": fix["added"] + fix["removed"],
                      "files": fix["files"], "ci_red": c["blocked"], "oracle_failed": o["failed"]}))


def show(work, arm, pr, rnd):
    print(feedback(work, arm, pr, int(rnd)))


if __name__ == "__main__":
    if len(sys.argv) < 3:
        raise SystemExit(__doc__)
    cmd, work = sys.argv[1], os.path.abspath(sys.argv[2])
    {"setup": lambda: setup(work),
     "prompt": lambda: prompt(work, *sys.argv[3:6]),
     "after": lambda: after(work, *sys.argv[3:6]),
     "show": lambda: show(work, *sys.argv[3:6])}[cmd]()
