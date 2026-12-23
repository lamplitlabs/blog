#!/usr/bin/env python3
"""Time the ways an agent job can get its own checkout of a repository.

    python3 scripts/agent-clone-strategies/measure.py <work-dir> [--reps N] [--repos blog,brew]

<work-dir> holds the mirrors setup.sh made (blog.git, brew.git). Every round
gives each strategy a fresh checkout of agent-base (main~10), then runs the
git work an agent job does after the clone:

  clone     get the checkout (clone, or `git worktree add` for worktree)
  log_path  git log -- FILE           (how many commits touched the file)
  blame     git blame --porcelain FILE (which commit wrote each line)
  lastmod   blog only: the git log the site's posts-lastmod-hook.rb runs at
            build time, and how many posts would get "last updated"
  describe  brew only: git describe --tags (what `brew --version` prints)
  sync      commit an edit, git fetch origin main, git merge FETCH_HEAD

Strategies (--branch agent-base everywhere):

  full          git clone
  depth1        git clone --depth 1
  blobless      git clone --filter=blob:none
  blobless_bf   blobless, then `git backfill` before the work (git 2.49+)
  treeless      git clone --filter=tree:0
  reference     git clone --reference <cache>  (objects borrowed from a
                local full clone the machine keeps; not --dissociate)
  worktree      git worktree add on that same local full clone

The cache clone for reference/worktree is made once per repo before the
rounds and is not timed: it is what a machine keeps between jobs.

An op that runs longer than --op-timeout seconds (default 120) is killed
and recorded with rc -9: a treeless clone's `git log -- FILE` on Homebrew
was still fetching trees after 600 s (1,502 on-demand fetches) in a trial.

Every git call runs with GIT_CONFIG_GLOBAL set to a small file in the work
dir (no signing, no LFS filter, no credential helper of this Mac) and
GIT_TRACE2_EVENT, so each op also records how many on-demand ("promisor")
fetches a partial clone made. Results are compared with the same command
run in the mirror itself, the full history.

Appends one JSON object per op to <work-dir>/runs.jsonl and the
environment to env.jsonl. Then: summarise.py <work-dir>.
"""
import argparse
import json
import os
import platform
import shutil
import subprocess
import time

FILES = {"blog": "tools/test.sh", "brew": "Library/Homebrew/dev-cmd/bump.rb"}
STRATS = ["full", "depth1", "blobless", "blobless_bf", "treeless", "reference", "worktree"]
OP_TIMEOUT = 120  # --op-timeout; a timed-out op is recorded with rc -9


def env_for(work, trace=None):
    e = dict(os.environ)
    e["GIT_CONFIG_GLOBAL"] = os.path.join(work, "gitconfig")
    e["GIT_CONFIG_NOSYSTEM"] = "1"
    e["GIT_AUTHOR_NAME"] = e["GIT_COMMITTER_NAME"] = "bench"
    e["GIT_AUTHOR_EMAIL"] = e["GIT_COMMITTER_EMAIL"] = "bench@example.invalid"
    e["GIT_TERMINAL_PROMPT"] = "0"
    if trace:
        e["GIT_TRACE2_EVENT"] = trace
    else:
        e.pop("GIT_TRACE2_EVENT", None)
    return e


def run(work, args, cwd=None, trace=None):
    """Run one command; return (seconds, rc, stdout, promisor_fetches)."""
    if trace and os.path.exists(trace):
        os.remove(trace)
    t0 = time.perf_counter()
    try:
        p = subprocess.run(args, cwd=cwd, env=env_for(work, trace), capture_output=True,
                           text=True, timeout=OP_TIMEOUT)
        rc, out = p.returncode, p.stdout
        if rc != 0:
            out = out + p.stderr
    except subprocess.TimeoutExpired:
        rc, out = -9, ""
    secs = time.perf_counter() - t0
    fetches = 0
    if trace and os.path.exists(trace):
        for line in open(trace, errors="replace"):
            if '"child_start"' not in line:
                continue
            ev = json.loads(line)
            argv = ev.get("argv", [])
            # A promisor fetch is a `git fetch ... --filter=... --stdin` child.
            if "fetch" in argv and "--stdin" in argv:
                fetches += 1
        os.remove(trace)
    return secs, rc, out, fetches


def du_kb(path):
    out = subprocess.run(["du", "-sk", path], capture_output=True, text=True).stdout
    return int(out.split()[0]) if out else 0


def blame_shas(porcelain):
    """Commit id per final line from `git blame --porcelain`."""
    shas = []
    for line in porcelain.splitlines():
        parts = line.split(" ")
        if len(parts) >= 3 and len(parts[0]) == 40 and all(c in "0123456789abcdef" for c in parts[0]):
            # header line: <sha> <orig line> <final line> [<group size>]
            shas.append(parts[0])
    return shas


def lastmod_count(out):
    seen = {}
    for line in out.splitlines():
        if not line or line.startswith("\0"):
            continue
        seen[line] = seen.get(line, 0) + 1
    return len(seen), sum(1 for v in seen.values() if v > 1)


def reference_answers(work, repo):
    mirror = os.path.join(work, f"{repo}.git")
    f = FILES[repo]
    ans = {}
    _, _, out, _ = run(work, ["git", "log", "--format=%H", "agent-base", "--", f], cwd=mirror)
    ans["log_path"] = len(out.split())
    _, _, out, _ = run(work, ["git", "blame", "--porcelain", "agent-base", "--", f], cwd=mirror)
    ans["blame"] = blame_shas(out)
    if repo == "blog":
        _, _, out, _ = run(work, ["git", "log", "agent-base", "--name-only",
                                  "--pretty=format:%x00%ad", "--date=iso", "--", "_posts"], cwd=mirror)
        ans["lastmod"] = lastmod_count(out)
    else:
        _, _, out, _ = run(work, ["git", "describe", "--tags", "agent-base"], cwd=mirror)
        ans["describe"] = out.strip()
    return ans


def one_job(work, repo, strat, rep, ref, emit):
    mirror = os.path.join(work, f"{repo}.git")
    url = "file://" + mirror
    jobs = os.path.join(work, "jobs")
    os.makedirs(jobs, exist_ok=True)
    co = os.path.join(jobs, f"{repo}-{strat}-{rep}")
    trace = os.path.join(work, "trace.json")
    cache = os.path.join(work, f"{repo}-cache")
    f = FILES[repo]
    base = {"repo": repo, "strategy": strat, "rep": rep}

    def rec(op, secs, rc, fetches, **kw):
        emit({**base, "op": op, "seconds": round(secs, 4), "rc": rc, "fetches": fetches, **kw})

    clone_args = {
        "full": [],
        "depth1": ["--depth", "1"],
        "blobless": ["--filter=blob:none"],
        "blobless_bf": ["--filter=blob:none"],
        "treeless": ["--filter=tree:0"],
        "reference": ["--reference", cache],
    }
    if strat == "worktree":
        args = ["git", "-C", cache, "worktree", "add", "-q", "-b", f"job-{strat}-{rep}", co, "origin/agent-base"]
    else:
        args = ["git", "clone", "-q", "--no-local", "--branch", "agent-base"] + clone_args[strat] + [url, co]
    secs, rc, out, fx = run(work, args, trace=trace)
    git_dir = os.path.join(co, ".git")
    kb = du_kb(git_dir) if os.path.isdir(git_dir) else 0
    rec("clone", secs, rc, fx, git_kb=kb, tree_kb=du_kb(co))
    if rc != 0:
        print("clone failed", repo, strat, out[-400:])
        return

    if strat == "blobless_bf":
        secs, rc, out, fx = run(work, ["git", "backfill"], cwd=co, trace=trace)
        rec("backfill", secs, rc, fx, git_kb=du_kb(git_dir))

    secs, rc, out, fx = run(work, ["git", "log", "--format=%H", "--", f], cwd=co, trace=trace)
    n = len(out.split()) if rc == 0 else 0
    rec("log_path", secs, rc, fx, value=n, expected=ref["log_path"])

    secs, rc, out, fx = run(work, ["git", "blame", "--porcelain", "--", f], cwd=co, trace=trace)
    shas = blame_shas(out) if rc == 0 else []
    same = sum(1 for a, b in zip(shas, ref["blame"]) if a == b)
    rec("blame", secs, rc, fx, lines=len(shas), lines_expected=len(ref["blame"]),
        same_commit=same, distinct_commits=len(set(shas)),
        distinct_expected=len(set(ref["blame"])))

    if repo == "blog":
        secs, rc, out, fx = run(work, ["git", "log", "--name-only", "--pretty=format:%x00%ad",
                                       "--date=iso", "--", "_posts"], cwd=co, trace=trace)
        posts, multi = lastmod_count(out) if rc == 0 else (0, 0)
        rec("lastmod", secs, rc, fx, posts=posts, multi=multi,
            posts_expected=ref["lastmod"][0], multi_expected=ref["lastmod"][1])
    else:
        secs, rc, out, fx = run(work, ["git", "describe", "--tags"], cwd=co, trace=trace)
        rec("describe", secs, rc, fx, value=out.strip().splitlines()[-1] if out.strip() else "",
            expected=ref["describe"])

    # The job's own change, then catch up with main, which moved 10 merges on.
    with open(os.path.join(co, f), "a") as fh:
        fh.write("\n# agent edit\n")
    run(work, ["git", "commit", "-q", "-am", "agent edit"], cwd=co)
    remote = "origin"
    secs, rc, out, fx = run(work, ["git", "fetch", "-q", remote, "main"], cwd=co, trace=trace)
    secs2, rc2, out2, fx2 = run(work, ["git", "merge", "-q", "--no-edit", "FETCH_HEAD"], cwd=co, trace=trace)
    _, _, shallow, _ = run(work, ["git", "rev-parse", "--is-shallow-repository"], cwd=co)
    _, _, ncommits, _ = run(work, ["git", "rev-list", "--count", "HEAD"], cwd=co)
    rec("sync", secs + secs2, rc2 if rc == 0 else rc, fx + fx2,
        fetch_seconds=round(secs, 4), merged=(rc == 0 and rc2 == 0),
        message=(out + out2).strip()[-200:], shallow_after=shallow.strip(),
        commits_after=int(ncommits.strip() or 0),
        git_kb_after=du_kb(git_dir) if os.path.isdir(git_dir) else 0)

    if strat == "worktree":
        run(work, ["git", "-C", cache, "worktree", "remove", "--force", co])
        run(work, ["git", "-C", cache, "branch", "-D", f"job-{strat}-{rep}"])
    shutil.rmtree(co, ignore_errors=True)


def main():
    global OP_TIMEOUT
    ap = argparse.ArgumentParser()
    ap.add_argument("work")
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--repos", default="blog,brew")
    ap.add_argument("--strategies", default=",".join(STRATS))
    ap.add_argument("--op-timeout", type=int, default=OP_TIMEOUT)
    a = ap.parse_args()
    OP_TIMEOUT = a.op_timeout
    work = os.path.abspath(a.work)
    with open(os.path.join(work, "gitconfig"), "w") as fh:
        fh.write("[commit]\n\tgpgsign = false\n[maintenance]\n\tauto = false\n[gc]\n\tauto = 0\n")
    repos = a.repos.split(",")
    strats = a.strategies.split(",")
    gv = subprocess.run(["git", "--version"], capture_output=True, text=True).stdout.strip()
    load = os.getloadavg()
    with open(os.path.join(work, "env.jsonl"), "a") as fh:
        fh.write(json.dumps({"git": gv, "machine": platform.machine(), "os": platform.platform(),
                             "cpus": os.cpu_count(), "load_start": [round(x, 1) for x in load],
                             "reps": a.reps, "op_timeout": OP_TIMEOUT, "repos": repos, "strategies": strats,
                             "started": time.strftime("%Y-%m-%dT%H:%M:%S%z")}) + "\n")
    refs = {}
    for repo in repos:
        refs[repo] = reference_answers(work, repo)
        cache = os.path.join(work, f"{repo}-cache")
        if not os.path.isdir(cache):
            run(work, ["git", "clone", "-q", "--no-local", "file://" + os.path.join(work, f"{repo}.git"), cache])
        else:
            run(work, ["git", "-C", cache, "fetch", "-q", "origin"])
        run(work, ["git", "-C", cache, "fetch", "-q", "origin", "agent-base:refs/remotes/origin/agent-base"])
    with open(os.path.join(work, "reference.json"), "w") as fh:
        json.dump({r: {k: (v if k != "blame" else {"lines": len(v), "distinct": len(set(v))})
                       for k, v in refs[r].items()} for r in refs}, fh, indent=1)
    out = open(os.path.join(work, "runs.jsonl"), "a")

    def emit(row):
        row["load"] = round(os.getloadavg()[0], 1)
        out.write(json.dumps(row) + "\n")
        out.flush()
        print(row["repo"], row["strategy"], row["rep"], row["op"], row["seconds"], row["fetches"], flush=True)

    for rep in range(a.reps):
        for repo in repos:
            # rotate the order each round so no strategy always runs first
            order = strats[rep % len(strats):] + strats[:rep % len(strats)]
            for strat in order:
                one_job(work, repo, strat, rep, refs[repo], emit)


if __name__ == "__main__":
    main()
