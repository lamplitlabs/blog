#!/usr/bin/env python3
"""Measure `jekyll build` of this blog with and without YJIT (macOS).

Usage: python3 scripts/jekyll-yjit/bench.py WORKDIR [EXPERIMENT ...]

WORKDIR must be outside the repository: Jekyll would read a nested copy's
_posts. The script clones HEAD into WORKDIR/site and builds there. Every run is
one row in scripts/data/jekyll-yjit/<experiment>.tsv; the arms of a round run
back to back in shuffled order (fixed seed), so host load hits all of them.

`/usr/bin/time -l` supplies wall time, CPU time, peak RSS, instructions and
cycles. Within one experiment all arms get the same Jekyll command line: a
different one makes Jekyll clear .jekyll-cache and build cold (that effect is
the `trap` experiment).
"""
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time

REPO = os.getcwd()
WORK = os.path.abspath(sys.argv[1])
SITE = os.path.join(WORK, "site")
DATA = os.path.join(REPO, "scripts/data/jekyll-yjit")
RUBY = subprocess.check_output(["mise", "where", "ruby@3.3.5"], text=True).strip()
BASE_ENV = {k: v for k, v in os.environ.items() if not k.startswith(("RUBY", "BUNDLE", "BENCH_"))}
BASE_ENV.update(PATH=RUBY + "/bin:" + os.environ["PATH"], JEKYLL_ENV="production", LC_ALL="en_US.UTF-8")
YJIT = {"RUBY_YJIT_ENABLE": "1"}
COLS = ["round", "arm", "state", "wall_s", "user_s", "sys_s", "rss_mb", "ginstr", "gcycles", "load1", "extra"]
rng = random.Random(20261226)


def timed(cmd, env, cwd=SITE, gate=True):
    if gate:
        wait_for_quiet()
    load = os.getloadavg()[0]
    out = os.path.join(WORK, "bench.json")
    if os.path.exists(out):
        os.remove(out)
    p = subprocess.run(["/usr/bin/time", "-l"] + cmd, cwd=cwd, env={**BASE_ENV, "BENCH_OUT": out, **env},
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if p.returncode:
        sys.exit(f"{cmd} failed:\n{p.stderr[-3000:]}")

    def num(pat):
        return float(re.search(pat, p.stderr).group(1))
    extra = json.load(open(out)) if os.path.exists(out) else {}
    if extra:
        want = bool(env.get("RUBY_YJIT_ENABLE") or env.get("BENCH_ENABLE") or "--yjit" in env.get("RUBYOPT", ""))
        assert extra["yjit"] == want, (env, extra)
    return [num(r"([\d.]+) real"), num(r"([\d.]+) user"), num(r"([\d.]+) sys"),
            round(num(r"(\d+)  maximum resident") / 1e6, 1), round(num(r"(\d+)  instructions") / 1e9, 3),
            round(num(r"(\d+)  cycles") / 1e9, 3), round(load, 1), json.dumps(extra, separators=(",", ":"))]


class Table:
    def __init__(self, name):
        self.f = open(os.path.join(DATA, name + ".tsv"), "w")
        print(*COLS, sep="\t", file=self.f, flush=True)
        self.name = name

    def add(self, *row):
        print(*row, sep="\t", file=self.f, flush=True)
        print(self.name, *row[:-1], flush=True)


def wipe(site=SITE):
    for d in (".jekyll-cache", "_site"):
        shutil.rmtree(os.path.join(site, d), ignore_errors=True)


def build(env, args=(), cwd=SITE, gate=True):
    return timed(["bundle", "exec", "jekyll", "build", "-q", *args], env, cwd, gate)


def shuffled(d):
    keys = list(d)
    rng.shuffle(keys)
    return keys


def wait_for_quiet(limit=7.0, patience=6 * 3600):
    """Hold the next build until the 1-minute load is under `limit` (12 cores,
    single-threaded build). Every timed build of every arm waits here; a row is never
    dropped, whatever the load does once its build has started."""
    end = time.monotonic() + patience
    while os.getloadavg()[0] >= limit:
        if time.monotonic() > end:
            sys.exit("the machine never got quiet enough")
        time.sleep(5)


def main_exp(rounds=8):
    """Cold and warm builds, interpreter against RUBY_YJIT_ENABLE=1."""
    t, arms = Table("build"), {"interp": {}, "yjit": YJIT}
    for r in range(1, rounds + 1):
        for a in shuffled(arms):
            wipe()
            t.add(r, a, "cold", *build(arms[a]))
            t.add(r, a, "warm", *build(arms[a]))


def when_exp(rounds=8):
    """The same warm build with YJIT switched on at boot, plugin load or render."""
    t = Table("when")
    arms = {"interp": {}, "boot": YJIT, "plugin": {"BENCH_ENABLE": "plugin"}, "render": {"BENCH_ENABLE": "render"}}
    build({})
    for r in range(1, rounds + 1):
        for a in shuffled(arms):
            t.add(r, a, "warm", *build(arms[a]))


def threshold_exp(rounds=6):
    """--yjit-call-threshold on a warm build (default 30)."""
    t = Table("threshold")
    arms = {str(n): {"RUBYOPT": f"--yjit-call-threshold={n}"} for n in (2, 5, 10, 30, 60, 120, 500)}
    build({})
    for r in range(1, rounds + 1):
        for a in shuffled(arms):
            t.add(r, a, "warm", *build(arms[a]))


def scale_exp(rounds=6):
    """Cold builds of the newest N posts, to find where YJIT starts to pay."""
    t = Table("scale")
    small = os.path.join(WORK, "site-scale")
    shutil.rmtree(small, ignore_errors=True)
    subprocess.check_call(["git", "clone", "-q", SITE, small])
    shutil.copy(os.path.join(REPO, "scripts/jekyll-yjit/bench_plugin.rb"), small + "/_plugins/")
    # post_url to a post left out by --limit_posts is a build error; the
    # replacement renders the same kind of link for every N.
    for root, _, files in [*os.walk(small + "/_posts"), *os.walk(small + "/_tabs")]:
        for f in files:
            p = os.path.join(root, f)
            s = open(p, encoding="utf-8").read()
            open(p, "w", encoding="utf-8").write(re.sub(r"\{%-?\s*post_url\s+\S+\s*-?%\}", "/posts/x/", s))
    total = sum(f.endswith(".md") and f[:2] == "20" for _, _, fs in os.walk(small + "/_posts") for f in fs)
    for r in range(1, rounds + 1):
        for n in shuffled({1: 0, 5: 0, 15: 0, 40: 0, 100: 0, total: 0}):
            for a in shuffled({"interp": 0, "yjit": 0}):
                wipe(small)
                t.add(r, f"{a}:{n}", "cold", *build(YJIT if a == "yjit" else {}, ["--limit_posts", str(n)], small))


def trap_exp(rounds=5):
    """One changed flag clears the cache for that build and for the next one."""
    t = Table("trap")
    seq = [("1 plain", []), ("2 --future", ["--future"]), ("3 --future", ["--future"]), ("4 plain", [])]
    build(YJIT)
    build(YJIT)
    for r in range(1, rounds + 1):
        for name, args in seq:
            t.add(r, name, "warm", *build(YJIT, args))


def proofer_exp(rounds=8):
    """html-proofer over the built site, as tools/test.sh runs it."""
    t, arms = Table("proofer"), {"interp": {}, "yjit": YJIT}
    build({})
    for r in range(1, rounds + 1):
        for a in shuffled(arms):
            t.add(r, a, "-", *timed(["bundle", "exec", "htmlproofer", "_site", "--disable-external", "--ignore-urls",
                                    "/^http:\\/\\/127.0.0.1/,/^http:\\/\\/0.0.0.0/,/^http:\\/\\/localhost/"], arms[a]))


def stats_exp():
    """One cold and one warm build with --yjit-stats=quiet (slower; not timed)."""
    t = Table("stats")
    env = {"RUBYOPT": "--yjit --yjit-stats=quiet"}
    wipe()
    t.add(1, "yjit-stats", "cold", *build(env, gate=False))
    t.add(1, "yjit-stats", "warm", *build(env, gate=False))


def same_exp():
    """Compare the two arms' _site, raw and with the build timestamp masked."""
    stamp = re.compile(rb"20\d\d-\d\d-\d\dT\d\d:\d\d:\d\d")
    raw, masked = {}, {}
    for a, env in (("interp-1", {}), ("interp-2", {}), ("yjit", YJIT)):
        wipe()
        start = time.strftime("%Y-%m-%dT%H:%M:%S").encode()
        build(env, gate=False)
        end = time.strftime("%Y-%m-%dT%H:%M:%S").encode()

        def mask(m):  # only stamps taken while this build ran
            return b"BUILD-TIME" if start <= m[0] <= end else m[0]
        raw[a], masked[a] = {}, {}
        for root, _, files in os.walk(SITE + "/_site"):
            for f in files:
                p = os.path.join(root, f)
                data = open(p, "rb").read()
                rel = os.path.relpath(p, SITE + "/_site")
                raw[a][rel] = hashlib.sha256(data).hexdigest()
                masked[a][rel] = hashlib.sha256(stamp.sub(mask, data)).hexdigest()
    lines = [f"files\t{len(raw['yjit'])}"]
    for x, y in (("interp-1", "interp-2"), ("interp-1", "yjit")):
        for label, h in (("raw", raw), ("build time masked", masked)):
            bad = sorted(k for k in set(h[x]) | set(h[y]) if h[x].get(k) != h[y].get(k))
            lines.append(f"{x} vs {y}, {label}\t{len(bad)} files differ\t{' '.join(bad)}")
    open(os.path.join(DATA, "same-output.txt"), "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))


def env_file():
    def sh(c, cwd=SITE):
        return subprocess.run(c, shell=True, cwd=cwd, env=BASE_ENV, stdout=subprocess.PIPE, text=True).stdout.strip()
    info = {
        "cpu": sh("sysctl -n machdep.cpu.brand_string"), "memory_gb": int(sh("sysctl -n hw.memsize")) // 2**30,
        "os": "macOS " + sh("sw_vers -productVersion"), "ruby": sh("ruby --yjit -v"),
        "jekyll": sh("bundle exec jekyll --version"), "site_commit": sh("git rev-parse HEAD"),
        "posts": int(sh("find _posts -name '20*.md' | wc -l")),
    }
    json.dump(info, open(os.path.join(DATA, "env.json"), "w"), indent=1)
    print(info)


if __name__ == "__main__":
    if WORK.startswith(REPO + "/"):
        sys.exit("WORKDIR must be outside the repository")
    os.makedirs(DATA, exist_ok=True)
    os.makedirs(WORK, exist_ok=True)
    if not os.path.isdir(SITE):
        subprocess.check_call(["git", "clone", "-q", REPO, SITE])
    shutil.copy(os.path.join(REPO, "scripts/jekyll-yjit/bench_plugin.rb"), SITE + "/_plugins/")
    EXP = {"env": env_file, "build": main_exp, "when": when_exp, "threshold": threshold_exp, "scale": scale_exp,
           "trap": trap_exp, "proofer": proofer_exp, "stats": stats_exp, "same": same_exp}
    for name in sys.argv[2:] or EXP:
        EXP[name]()
