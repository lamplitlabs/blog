#!/usr/bin/env python3
"""Find the commit that broke a test, when the test is flaky.

    flakebisect.py GOOD BAD -- COMMAND [ARG...]

COMMAND follows the rules of `git bisect run`: exit 0 is a pass, 1-124 a fail,
125 means "this commit cannot be tested". It runs in a temporary worktree, with
the commit in $COMMIT. Your own checkout is not touched.

Exit status: 0 a commit was found, 1 could not start, 2 not sure enough.
"""
import argparse
import json
import math
import os
import subprocess
import sys
import tempfile


def entropy(p):
    return 0.0 if p <= 0 or p >= 1 else -p * math.log2(p) - (1 - p) * math.log2(1 - p)


def update(belief, i, failed, false_fail, false_pass):
    """Bayes' rule. belief[k] is the probability that commit k is the first bad one."""
    if_bad = 1 - false_pass if failed else false_pass
    if_good = false_fail if failed else 1 - false_fail
    new = [b * (if_bad if k <= i else if_good) for k, b in enumerate(belief)]
    total = sum(new)
    return [b / total for b in new]


def next_commit(belief, false_fail, false_pass, skip=()):
    """The commit whose next result is expected to tell us most, or None."""
    best, best_gain, is_bad = None, 1e-9, 0.0
    for i, b in enumerate(belief):
        is_bad += b
        fails = is_bad * (1 - false_pass) + (1 - is_bad) * false_fail
        gain = entropy(fails) - is_bad * entropy(false_pass) - (1 - is_bad) * entropy(false_fail)
        if gain > best_gain and i not in skip:
            best, best_gain = i, gain
    return best


def search(count, test, false_fail, false_pass, sure=0.99, max_runs=500):
    """test(i) returns True for a fail, False for a pass, None for "cannot test"."""
    belief, runs, skip = [1 / count] * count, 0, set()
    while max(belief) < sure and runs < max_runs:
        i = next_commit(belief, false_fail, false_pass, skip)
        if i is None:
            break
        runs += 1
        failed = test(i)
        if failed is None:
            skip.add(i)
        else:
            belief = update(belief, i, failed, false_fail, false_pass)
    return belief, runs


def rate(hits, runs):
    """A rate from a few runs. Never 0 or 1: twenty passes do not prove "never fails"."""
    return (hits + 1) / (runs + 2)


def known(p):
    """A rate the caller is sure of, kept off 0 and 1 so that one surprise cannot rule a commit out."""
    return min(max(p, 0.001), 0.999)


def git(*args, cwd=None):
    return subprocess.run(["git", *args], cwd=cwd, check=True, text=True, stdout=subprocess.PIPE).stdout.strip()


def main():
    ap = argparse.ArgumentParser(usage="flakebisect.py [options] GOOD BAD -- COMMAND [ARG...]")
    ap.add_argument("good")
    ap.add_argument("bad")
    ap.add_argument("command", nargs="+")
    ap.add_argument("--sure", type=float, default=0.99, help="stop at this probability (default 0.99)")
    ap.add_argument("--calibrate", type=int, default=20, help="runs on GOOD and on BAD to measure the flake (default 20)")
    ap.add_argument("--rates", metavar="F,P", help="skip that and use known rates: F = how often a good commit fails, "
                    "P = how often a bad one passes, e.g. 0.2,0")
    ap.add_argument("--max-runs", type=int, default=500, help="give up after this many runs of the search")
    ap.add_argument("--all-commits", action="store_true", help="also search inside merged branches' commits (default: first parents)")
    ap.add_argument("--no-checkout", action="store_true", help="make no worktree; COMMAND reads $COMMIT itself")
    ap.add_argument("--json", action="store_true", help="print the result as JSON on stdout")
    a = ap.parse_args()
    say = lambda *text: print(*text, file=sys.stderr, flush=True)

    first_parent = [] if a.all_commits else ["--first-parent"]
    good, bad = git("rev-parse", a.good + "^{commit}"), git("rev-parse", a.bad + "^{commit}")
    commits = git("rev-list", "--reverse", "--topo-order", *first_parent, f"{good}..{bad}").split()
    if not commits or subprocess.run(["git", "merge-base", "--is-ancestor", good, bad]).returncode:
        sys.exit("GOOD must be an ancestor of BAD")
    if a.all_commits and git("rev-list", "--merges", "-1", f"{good}..{bad}"):
        sys.exit("--all-commits needs a history without merges between GOOD and BAD")

    tree = None
    if not a.no_checkout:
        tree = os.path.join(tempfile.mkdtemp(prefix="flakebisect-"), "tree")
        git("worktree", "add", "-q", "--detach", tree, bad)

    def test(commit):
        if tree:
            git("checkout", "-q", "--detach", "--force", commit, cwd=tree)
        code = subprocess.run(a.command, cwd=tree, env={**os.environ, "COMMIT": commit},
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
        if code < 0 or code > 125:
            sys.exit(f"the command itself is broken (exit {code}) at {commit[:9]}")
        return None if code == 125 else code != 0

    try:
        n = 0 if a.rates else a.calibrate
        if a.rates:
            false_fail, false_pass = (known(float(p)) for p in a.rates.split(","))
        else:
            on_good, on_bad = [test(good) for _ in range(n)], [test(bad) for _ in range(n)]
            if None in on_good + on_bad:
                sys.exit("GOOD and BAD must both be testable (the command returned 125)")
            say(f"fails on GOOD {sum(on_good)}/{n}, fails on BAD {sum(on_bad)}/{n}")
            false_fail, false_pass = rate(sum(on_good), n), rate(n - sum(on_bad), n)
        if false_fail + false_pass >= 1:
            sys.exit("BAD does not fail more often than GOOD: there is nothing to search for")

        log = []

        def step(i):
            failed = test(commits[i])
            log.append([commits[i], {True: "fail", False: "pass", None: "skip"}[failed]])
            return failed

        belief, runs = search(len(commits), step, false_fail, false_pass, a.sure, a.max_runs)
    finally:
        if tree:
            git("worktree", "remove", "--force", tree)
            os.rmdir(os.path.dirname(tree))

    order = sorted(range(len(commits)), key=lambda k: -belief[k])
    found = belief[order[0]] >= a.sure
    say(f"{len(commits)} commits, {2 * n} runs to measure the flake, {runs} runs to search")
    if not found:
        say("not sure enough; the most likely commits:")
    for k in order[: 1 if found else 5]:
        say(f"{belief[k]:6.1%}  " + git("log", "-1", "--format=%h %s", commits[k]))
    if a.json:
        print(json.dumps({"found": found, "commit": commits[order[0]], "probability": round(belief[order[0]], 4),
                          "calibration_runs": 2 * n, "search_runs": runs, "log": log}))
    sys.exit(0 if found else 2)


if __name__ == "__main__":
    main()
