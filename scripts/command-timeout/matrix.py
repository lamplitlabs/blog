#!/usr/bin/env python3
"""Six ways to put a time limit on a command, nine commands: what is still running afterwards?

    python3 matrix.py --out matrix.json --trials 10     # Linux with a systemd user session, node, tmux

Every process a command starts carries a random token in its environment or its command line, so
survivors are found (and then ended, by pid) without touching anything else on the machine.
"""
import argparse
import json
import os
import platform
import signal
import statistics
import subprocess
import sys
import time
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
LIMIT, LIFE, SETTLE = 1.0, 30, 1.5
PY = sys.executable

# {t} is the token. Every helper sleeps LIFE seconds, far longer than the limit.
COMMANDS = {
    "child": f"sleep {LIFE}; true",
    "background": f"sleep {LIFE} & sleep {LIFE}; true",
    "ignores-term": f"(trap '' TERM; sleep {LIFE}; sleep {LIFE}) & sleep {LIFE}; true",
    "setsid": f"setsid sleep {LIFE} & sleep {LIFE}; true",
    "tmux": f"tmux -L {{t}} new-session -d 'sleep {LIFE}'; sleep {LIFE}; true",
    "tmux-ignores-hup": f"tmux -L {{t}} new-session -d \"trap '' HUP; sleep {LIFE}; : {{t}}\"; sleep {LIFE}; true",
    "finishes-early": f"sleep {LIFE} & echo tests passed",
    "supervisor-killed": f"sleep {LIFE} & sleep {LIFE}; true",
    "other-manager": f"systemd-run --user -q --collect sh -c ': {{t}}; sleep {LIFE}; true'; sleep {LIFE}; true",
}


def limiter(name, cmd, token):
    limit = f"{LIMIT:g}"
    return {
        "python-run": [PY, f"{HERE}/py_run.py", "run", limit, cmd],
        "node-exec": ["node", f"{HERE}/node_exec.js", limit, cmd],
        "coreutils": ["timeout", "-k", "1", limit, "sh", "-c", cmd],
        "killpg": [PY, f"{HERE}/py_run.py", "killpg", limit, cmd],
        "leash": [PY, f"{HERE}/leash.py", limit, "--", "sh", "-c", cmd],
        "systemd": ["systemd-run", "--user", "--wait", "--pipe", "--collect", "-q", "-E", f"LEFTOVER={token}",
                    "-p", f"RuntimeMaxSec={limit}", "-p", "TimeoutStopSec=1", "sh", "-c", cmd],
    }[name]


LIMITERS = ["python-run", "node-exec", "coreutils", "killpg", "leash", "systemd"]


def survivors(token):
    out = []
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{pid}/stat") as f:
                if f.read().rpartition(")")[2].split()[0] == "Z":
                    continue
            blob = b""
            for part in ("environ", "cmdline"):
                with open(f"/proc/{pid}/{part}", "rb") as f:
                    blob += f.read()
        except OSError:
            continue
        if token.encode() in blob:
            out.append(int(pid))
    return out


def trial(lim, name):
    token = "t" + uuid.uuid4().hex[:12]
    argv = limiter(lim, COMMANDS[name].format(t=token), token)
    env = dict(os.environ, LEFTOVER=token)
    start = time.monotonic()
    p = subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if name == "supervisor-killed":
        time.sleep(LIMIT / 2)
        started = len(survivors(token))
        p.kill()
        p.wait()
        returned = None
        time.sleep(LIMIT / 2 + 1)  # past the limit and the grace period
    else:
        time.sleep(0.5)
        started = len(survivors(token))
        try:
            p.wait(timeout=LIFE + 10)
            returned = round(time.monotonic() - start, 3)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
            returned = None
    time.sleep(SETTLE)
    left = survivors(token)
    for pid in left:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    return {"limiter": lim, "command": name, "seen_at_half_second": started, "survivors": len(left), "returned_s": returned}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--trials", type=int, default=10)
    a = ap.parse_args()
    rows = []
    for i in range(a.trials):
        for name in COMMANDS:
            for lim in LIMITERS:
                rows.append({"trial": i, **trial(lim, name)})
        print("round", i + 1, flush=True)
    summary = []
    for name in COMMANDS:
        for lim in LIMITERS:
            r = [x for x in rows if (x["limiter"], x["command"]) == (lim, name)]
            t = [x["returned_s"] for x in r if x["returned_s"] is not None]
            summary.append({"limiter": lim, "command": name, "trials": len(r), "leaked": sum(x["survivors"] > 0 for x in r),
                            "median_returned_s": round(statistics.median(t), 2) if t else None,
                            "max_returned_s": max(t) if t else None})
    first = lambda *c: subprocess.run(c, capture_output=True, text=True).stdout.split("\n")[0]
    env = {"kernel": platform.release(), "python": platform.python_version(), "node": first("node", "--version"),
           "coreutils": first("timeout", "--version"), "systemd": first("systemctl", "--version"), "tmux": first("tmux", "-V")}
    with open(a.out, "w") as f:
        json.dump({"env": env, "limit_s": LIMIT, "commands": COMMANDS, "summary": summary, "trials": rows}, f, indent=1)
    for name in COMMANDS:
        print(f"{name:18}", *(f"{s['limiter']}={s['leaked']}/{s['trials']} {s['median_returned_s']}s" for s in summary if s["command"] == name), sep="  ")


if __name__ == "__main__":
    main()
