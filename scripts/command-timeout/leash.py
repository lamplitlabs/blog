#!/usr/bin/env python3
"""Run one command with a time limit and leave none of its processes behind. Linux only.

    python3 leash.py 600 -- sh -c 'npm start & npm test'

Exit code: the command's own, 124 if the limit was reached, 125 if something could not be killed.
"""
import ctypes
import os
import signal
import subprocess
import sys
import time

PR_SET_CHILD_SUBREAPER = 36
GRACE = 2.0  # seconds between SIGTERM and SIGKILL


def descendants():
    """Every living process below this one, found through the parent ids in /proc."""
    children = {}
    for name in os.listdir("/proc"):
        if name.isdigit():
            try:
                with open(f"/proc/{name}/stat") as f:
                    state, ppid = f.read().rpartition(")")[2].split()[:2]
            except OSError:
                continue  # it ended while we were looking
            children.setdefault(int(ppid), []).append((int(name), state))
    found, todo = [], [os.getpid()]
    while todo:
        for pid, state in children.get(todo.pop(), []):
            todo.append(pid)
            if state != "Z":
                found.append(pid)
    return found


def all_gone():
    """Collect ended children. True once the kernel says there are none, living or dead."""
    try:
        while os.waitpid(-1, os.WNOHANG)[0]:
            pass
    except ChildProcessError:
        return True
    return False


def sweep():
    """SIGTERM everything, then SIGKILL until nothing is left. Returns (found, not killed)."""
    found = set()
    for sig, seconds in ((signal.SIGTERM, GRACE), (signal.SIGKILL, 5.0)):
        end, signalled = time.monotonic() + seconds, set()
        while not all_gone() and time.monotonic() < end:
            for pid in descendants():
                found.add(pid)
                if sig == signal.SIGKILL or pid not in signalled:
                    signalled.add(pid)
                    try:
                        os.kill(pid, sig)
                    except (ProcessLookupError, PermissionError):
                        pass
            time.sleep(0.02)
    return len(found), 0 if all_gone() else max(1, len(descendants()))


def stop(number, _frame):
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, signal.SIG_IGN)  # a second signal must not cut the sweep short
    sys.exit(128 + number)


def main():
    if len(sys.argv) < 4 or sys.argv[2] != "--":
        sys.exit(__doc__)
    # From here on, a process whose parent dies becomes our child, not init's.
    if ctypes.CDLL(None, use_errno=True).prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0):
        sys.exit("leash: prctl failed: " + os.strerror(ctypes.get_errno()))
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, stop)
    code = 124
    try:
        child = subprocess.Popen(sys.argv[3:])
        try:
            code = child.wait(timeout=float(sys.argv[1]))
            code = 128 - code if code < 0 else code
        except subprocess.TimeoutExpired:
            print(f"leash: limit of {sys.argv[1]} s reached", file=sys.stderr)
    finally:
        found, left = sweep()
        if found:
            print(f"leash: ended {found - left} leftover process(es)", file=sys.stderr)
        if left:
            print(f"leash: {left} process(es) could not be killed", file=sys.stderr)
            code = 125
    sys.exit(code)


if __name__ == "__main__":
    main()
