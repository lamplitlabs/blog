#!/usr/bin/env python3
"""Measure what a build cache does for agents that verify in throwaway clones.

    python3 scripts/agent-build-cache/measure.py <work-dir> [--reps N] [--release]

Every "agent" gets a fresh copy of rustsvc/ or gosvc/ (new paths, new file
times, like a git clone) and runs the project's verify command:

    Rust: cargo test --offline -q        (CARGO_TARGET_DIR = the cache)
    Go:   go test ./...                  (GOCACHE = the cache, GOPROXY=off)

Scenarios, per language, REPS interleaved rounds:

  cold        new clone, empty cache (what a throwaway clone pays by default)
  rerun       the same clone verifies again with no change
  warm_same   new clone, cache already built by a sibling clone of the same code
  warm_edit   new clone, a one-line edit in the core package, warm cache
  fleet4_cold four clones verify at once, each with its own empty cache
  fleet4_warm four clones verify at once, each in its own warm lane

With --release, every Rust round is followed by a release round on the same
host load: the same clone, edit and cache steps (release_cold, release_rerun,
release_warm_same, release_warm_edit), with `cargo build --release --offline
-q` in place of `cargo test` and a cache of its own. Go has no release
profile, so Go rounds are unchanged.

Plus the correctness trial `race`, run TRIALS times per language: clone B is
copied and edited (its CLONE_TAG changes and its score function is broken,
so its tests must fail), then clone A, copied earlier, builds into the same
shared cache, then B verifies. A correct cache fails B's tests and B's
program prints B's tag. The control order (A builds first, then B is copied
and edited) and the mitigation `race_touch` (as `race`, but B sets every
source file's time to now before it verifies) run the same number of times.

Appends to <work-dir>/runs.jsonl (one JSON object per measurement) and
env.jsonl (one line per invocation). --reps 0 runs only the trials.
Then: python3 scripts/agent-build-cache/summarise.py <work-dir>
"""
import argparse
import json
import os
import platform
import re
import resource
import shutil
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = {"rust": os.path.join(HERE, "rustsvc"), "go": os.path.join(HERE, "gosvc")}
CORE = {"rust": "crates/core/src/lib.rs", "go": "internal/core/core.go"}
TAG_LINE = {
    "rust": ('pub const CLONE_TAG: &str = "base";', 'pub const CLONE_TAG: &str = "{tag}";'),
    "go": ('const CloneTag = "base"', 'const CloneTag = "{tag}"'),
}
# The bug clone B carries in the race trial: every run's tokens are doubled,
# so the score test (1750) must fail.
BREAK = {
    "rust": ("spent as f64 / done", "2.0 * spent as f64 / done"),
    "go": ("return float64(spent) / float64(done)", "return 2 * float64(spent) / float64(done)"),
}


def copy_clone(lang, dest):
    """A fresh 'clone': new path, every file written now (no mtime copy)."""
    shutil.copytree(
        SRC[lang],
        dest,
        copy_function=shutil.copyfile,
        ignore=shutil.ignore_patterns("target", "*.orig"),
    )
    return dest


def edit(lang, clone, tag, broken=False):
    path = os.path.join(clone, CORE[lang])
    text = open(path).read()
    old, new = TAG_LINE[lang]
    assert old in text, (path, old)
    text = text.replace(old, new.format(tag=tag))
    if broken:
        b_old, b_new = BREAK[lang]
        assert b_old in text, (path, b_old)
        text = text.replace(b_old, b_new)
    with open(path, "w") as f:
        f.write(text)


def env_for(lang, cache):
    env = dict(os.environ)
    if lang == "rust":
        env["CARGO_TARGET_DIR"] = cache
        env.pop("RUSTC_WRAPPER", None)
    else:
        env["GOCACHE"] = cache
        env["GOFLAGS"] = "-mod=readonly"
        env["GOPROXY"] = "off"
        env["GOTOOLCHAIN"] = "local"
    return env


VERIFY = {
    "rust": ["cargo", "test", "--offline", "-q"],
    "go": ["go", "test", "./..."],
}
RUN = {
    "rust": ["cargo", "run", "--offline", "-q", "-p", "ledger-cli"],
    "go": ["go", "run", "./cmd/ledger"],
}
# --release: Rust only (Go has no release profile).
VERIFY_RELEASE = ["cargo", "build", "--release", "--offline", "-q"]
RUN_RELEASE = ["cargo", "run", "--release", "--offline", "-q", "-p", "ledger-cli"]


def du_kb(path):
    if not os.path.exists(path):
        return 0
    out = subprocess.run(["du", "-sk", path], capture_output=True, text=True).stdout
    return int(out.split()[0])


def verify(lang, clone, cache, cmd=None):
    """Run the verify command; return wall seconds, exit code, output."""
    t0 = time.perf_counter()
    p = subprocess.run(cmd or VERIFY[lang], cwd=clone, env=env_for(lang, cache), capture_output=True, text=True)
    wall = time.perf_counter() - t0
    out = p.stdout + p.stderr
    return wall, p.returncode, out


def compiled_units(lang, out):
    if lang == "go":
        return len(re.findall(r"\(cached\)", out))
    return None


def program_tag(lang, clone, cache, cmd=None):
    p = subprocess.run(cmd or RUN[lang], cwd=clone, env=env_for(lang, cache), capture_output=True, text=True)
    try:
        return json.loads(p.stdout.strip().splitlines()[-1])["clone_tag"]
    except Exception:
        return "error: " + (p.stdout + p.stderr)[-200:]


def log(fh, rec):
    rec["load1"] = os.getloadavg()[0]
    rec["at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    fh.write(json.dumps(rec) + "\n")
    fh.flush()
    print(json.dumps(rec), flush=True)


def fresh(path):
    shutil.rmtree(path, ignore_errors=True)
    return path


def one_round(lang, work, rnd, fh):
    base = os.path.join(work, lang, f"r{rnd}")
    fresh(base)
    os.makedirs(base)

    # cold: new clone, empty cache.
    cache = os.path.join(base, "cache-shared")
    c1 = copy_clone(lang, os.path.join(base, "clone-1"))
    wall, rc, out = verify(lang, c1, cache)
    log(fh, {"lang": lang, "round": rnd, "scenario": "cold", "wall_s": wall, "rc": rc, "cache_kb": du_kb(cache)})

    # rerun: same clone, no change.
    wall, rc, out = verify(lang, c1, cache)
    log(fh, {"lang": lang, "round": rnd, "scenario": "rerun", "wall_s": wall, "rc": rc, "go_cached_tests": compiled_units(lang, out)})

    # warm_same: a sibling clone of the same code, same cache.
    c2 = copy_clone(lang, os.path.join(base, "clone-2"))
    wall, rc, out = verify(lang, c2, cache)
    log(fh, {"lang": lang, "round": rnd, "scenario": "warm_same", "wall_s": wall, "rc": rc, "go_cached_tests": compiled_units(lang, out), "cache_kb": du_kb(cache)})

    # warm_edit: a sibling clone with a one-line edit in core.
    c3 = copy_clone(lang, os.path.join(base, "clone-3"))
    edit(lang, c3, f"edit-{rnd}")
    wall, rc, out = verify(lang, c3, cache)
    tag = program_tag(lang, c3, cache)
    log(fh, {"lang": lang, "round": rnd, "scenario": "warm_edit", "wall_s": wall, "rc": rc, "tag_ok": tag == f"edit-{rnd}", "cache_kb": du_kb(cache)})

    # fleet4_cold: four clones at once, each with its own empty cache.
    clones = [copy_clone(lang, os.path.join(base, f"fleet-{i}")) for i in range(4)]
    lanes = [os.path.join(base, f"lane-{i}") for i in range(4)]
    for i, c in enumerate(clones):
        edit(lang, c, f"fleet-{i}")
    res = [None] * 4

    def go(i):
        res[i] = verify(lang, clones[i], lanes[i])

    t0 = time.perf_counter()
    ths = [threading.Thread(target=go, args=(i,)) for i in range(4)]
    [t.start() for t in ths]
    [t.join() for t in ths]
    wall = time.perf_counter() - t0
    log(fh, {"lang": lang, "round": rnd, "scenario": "fleet4_cold", "wall_s": wall, "each_s": [r[0] for r in res], "rc": max(r[1] for r in res), "cache_kb": sum(du_kb(l) for l in lanes)})

    # fleet4_warm: four NEW clones with edits, each in one of the now-warm lanes.
    for c in clones:
        shutil.rmtree(c)
    clones = [copy_clone(lang, os.path.join(base, f"fleet2-{i}")) for i in range(4)]
    for i, c in enumerate(clones):
        edit(lang, c, f"fleet2-{i}")
    t0 = time.perf_counter()
    ths = [threading.Thread(target=go, args=(i,)) for i in range(4)]
    [t.start() for t in ths]
    [t.join() for t in ths]
    wall = time.perf_counter() - t0
    tags_ok = all(program_tag(lang, clones[i], lanes[i]) == f"fleet2-{i}" for i in range(4))
    log(fh, {"lang": lang, "round": rnd, "scenario": "fleet4_warm", "wall_s": wall, "each_s": [r[0] for r in res], "rc": max(r[1] for r in res), "tag_ok": tags_ok, "cache_kb": sum(du_kb(l) for l in lanes)})

    shutil.rmtree(base)


def release_round(work, rnd, fh):
    """The cold/rerun/warm_same/warm_edit steps of one_round for Rust, with
    `cargo build --release` and a cache of its own."""
    lang = "rust"
    base = os.path.join(work, lang, f"release-r{rnd}")
    fresh(base)
    os.makedirs(base)
    cache = os.path.join(base, "cache-shared")
    common = {"lang": lang, "round": rnd, "profile": "release"}

    c1 = copy_clone(lang, os.path.join(base, "clone-1"))
    wall, rc, out = verify(lang, c1, cache, VERIFY_RELEASE)
    log(fh, {**common, "scenario": "release_cold", "wall_s": wall, "rc": rc, "cache_kb": du_kb(cache)})

    wall, rc, out = verify(lang, c1, cache, VERIFY_RELEASE)
    log(fh, {**common, "scenario": "release_rerun", "wall_s": wall, "rc": rc})

    c2 = copy_clone(lang, os.path.join(base, "clone-2"))
    wall, rc, out = verify(lang, c2, cache, VERIFY_RELEASE)
    log(fh, {**common, "scenario": "release_warm_same", "wall_s": wall, "rc": rc, "cache_kb": du_kb(cache)})

    c3 = copy_clone(lang, os.path.join(base, "clone-3"))
    edit(lang, c3, f"edit-{rnd}")
    wall, rc, out = verify(lang, c3, cache, VERIFY_RELEASE)
    tag = program_tag(lang, c3, cache, RUN_RELEASE)
    log(fh, {**common, "scenario": "release_warm_edit", "wall_s": wall, "rc": rc, "tag_ok": tag == f"edit-{rnd}", "cache_kb": du_kb(cache)})

    shutil.rmtree(base)


def touch_sources(clone):
    """The mitigation: give every source file of the clone the time now."""
    now = time.time()
    for root, dirs, files in os.walk(clone):
        dirs[:] = [d for d in dirs if d != "target"]
        for f in files:
            os.utime(os.path.join(root, f), (now, now))


def race_trial(lang, work, i, order, fh):
    """order 'race': B copied+edited before A builds. 'control': after.
    'race_touch': as 'race', but B touches its sources before verifying."""
    base = fresh(os.path.join(work, lang, f"race-{order}-{i}"))
    os.makedirs(base)
    cache = os.path.join(base, "cache-shared")
    a = copy_clone(lang, os.path.join(base, "clone-a"))
    edit(lang, a, "a")
    if order in ("race", "race_touch"):
        b = copy_clone(lang, os.path.join(base, "clone-b"))
        edit(lang, b, "b", broken=True)
        time.sleep(1.1)  # A's build finishes after B's edit, as with two agents in flight
        verify(lang, a, cache)
        if order == "race_touch":
            touch_sources(b)
    else:
        verify(lang, a, cache)
        time.sleep(1.1)
        b = copy_clone(lang, os.path.join(base, "clone-b"))
        edit(lang, b, "b", broken=True)
    wall, rc, out = verify(lang, b, cache)
    tag = program_tag(lang, b, cache)
    log(fh, {"lang": lang, "scenario": f"{order}", "trial": i, "wall_s": wall, "b_tests_rc": rc, "b_tests_failed": rc != 0, "b_program_tag": tag})
    shutil.rmtree(base)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("work")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--trials", type=int, default=5)
    ap.add_argument("--langs", default="rust,go")
    ap.add_argument("--orders", default="race,control,race_touch")
    ap.add_argument("--release", action="store_true",
                    help="after each Rust round, run the same steps with cargo build --release --offline -q")
    a = ap.parse_args()
    work = os.path.abspath(a.work)
    os.makedirs(work, exist_ok=True)
    langs = a.langs.split(",")

    def ver(cmd):
        return subprocess.run(cmd, capture_output=True, text=True).stdout.strip().splitlines()[0]

    env = {
        "date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "cpu": subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True).stdout.strip(),
        "ncpu": os.cpu_count(),
        "os": f"macOS {platform.mac_ver()[0]}",
        "rustc": ver(["rustc", "--version"]),
        "cargo": ver(["cargo", "--version"]),
        "go": ver(["go", "version"]),
        "cargo_build_jobs": os.environ.get("CARGO_BUILD_JOBS", ""),
        "load_start": os.getloadavg(),
        "reps": a.reps,
        "trials": a.trials,
        "release": a.release,
        "langs": langs,
    }
    with open(os.path.join(work, "runs.jsonl"), "a") as fh:
        for rnd in range(1, a.reps + 1):
            for lang in langs:
                one_round(lang, work, rnd, fh)
                if a.release and lang == "rust":
                    release_round(work, rnd, fh)
        for i in range(1, a.trials + 1):
            for lang in langs:
                for order in a.orders.split(","):
                    race_trial(lang, work, i, order, fh)
    env["load_end"] = os.getloadavg()
    with open(os.path.join(work, "env.jsonl"), "a") as fh:
        fh.write(json.dumps(env) + "\n")


if __name__ == "__main__":
    main()
