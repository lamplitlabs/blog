#!/usr/bin/env python3
"""Which everyday programs leave the process group they were started in?

    python3 real_programs.py --out real.json [--playwright DIR]    # DIR: a playwright-core package

Starts each one under `sh`, kills that shell's whole process group with SIGKILL and looks again after
three seconds. This script makes itself a subreaper, so everything a program starts stays below it in
the process tree. (Looking for a token in /proc/PID/environ misses ssh-agent, which hides that file.)
"""
import argparse
import ctypes
import json
import os
import signal
import subprocess
import tempfile
import time

from leash import PR_SET_CHILD_SUBREAPER, all_gone, descendants


def names(pids):
    out = []
    for p in pids:
        try:
            with open(f"/proc/{p}/comm") as f:
                out.append((f.read().strip(), os.getpgid(p), os.getsid(p)))
        except (OSError, ProcessLookupError):
            pass
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--playwright")
    a = ap.parse_args()
    if ctypes.CDLL(None).prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0):
        raise SystemExit('prctl failed')
    tmp = tempfile.mkdtemp()
    cmds = {
        "nohup sleep": "nohup sleep 60 >/dev/null 2>&1 &",
        "python3 -m http.server": "python3 -m http.server 8124 --bind 127.0.0.1 >/dev/null 2>&1 &",
        "setsid sleep": "setsid sleep 60 &",
        "tmux": "tmux -S $T/tmux new-session -d 'sleep 60'",
        "screen": "SCREENDIR=$T/screen screen -dmS x sleep 60",
        "ssh-agent": "ssh-agent -a $T/ssh.sock >/dev/null",
        "gpg-agent": "mkdir -m 700 $T/gpg; gpg-agent --homedir $T/gpg --daemon >/dev/null 2>&1",
    }
    if a.playwright:
        with open(f"{tmp}/b.js", "w") as f:
            f.write(f"require({json.dumps(os.path.abspath(a.playwright))}).chromium.launch().then(() => setTimeout(() => {{}}, 60000));")
        cmds["Playwright + Chromium"] = "node $T/b.js &"
    rows = []
    for name, cmd in cmds.items():
        p = subprocess.Popen(["sh", "-c", cmd + "\nsleep 60; true"], env=dict(os.environ, T=tmp), start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(4)
        before = names(descendants())
        outside = sorted({n for n, g, _ in before if g != p.pid})
        os.killpg(p.pid, signal.SIGKILL)
        p.wait()
        time.sleep(3)
        left = descendants()
        after = sorted({n for n, _, _ in names(left)})
        for pid in left:
            os.kill(pid, signal.SIGKILL)
        while not all_gone():
            time.sleep(0.02)
        rows.append({"program": name, "processes": len(before), "outside_the_group": outside, "alive_after_group_kill": after})
        print(rows[-1], flush=True)
    subprocess.run(["rm", "-rf", tmp])
    with open(a.out, "w") as f:
        json.dump(rows, f, indent=1)


if __name__ == "__main__":
    main()
