#!/usr/bin/env python3
"""Kill and freeze queue workers mid-job and count what each version of the queue gets wrong.

    python3 scripts/agent-job-queue/chaos.py --out chaos.json

Four versions of agentq.py run the same jobs under the same kind of faults:
  claim-only    atomic claim, no lease
  lease         a lease that is never renewed, results written by job id
  lease+renew   a renewed lease, results written by job id
  agentq        a renewed lease, renewals and results must name the current attempt

Faults hit a random busy worker: SIGKILL to the worker alone (its job keeps running as an
orphan, as after an OOM kill), or SIGSTOP to the worker and its job for longer than the
lease, then SIGCONT (as after `docker pause`). A killed worker is replaced at once.
What happened is read from the workers' and the jobs' own logs, not from the queue's state.
"""
import argparse
import json
import os
import random
import signal
import statistics
import subprocess
import sys
import tempfile
import time

import agentq

HERE = os.path.dirname(os.path.abspath(__file__))
BY_ID = """UPDATE jobs SET state = CASE WHEN :code = 0 THEN 'done' ELSE 'queued' END, exit_code = :code
            WHERE id = :id AND :attempt = :attempt"""
RENEW_BY_ID = "UPDATE jobs SET lease_until = unixepoch('subsec') + :lease WHERE id = :id AND :attempt = :attempt"
RENEW_NEVER = "UPDATE jobs SET id = id WHERE id = :id AND :attempt = :attempt AND :lease = :lease"
VARIANTS = {"claim-only": (RENEW_NEVER, BY_ID, 1e9), "lease": (RENEW_NEVER, BY_ID, None),
            "lease+renew": (RENEW_BY_ID, BY_ID, None), "agentq": (agentq.RENEW, agentq.FINISH, None)}


def worker(db, variant, lease, log):
    """One worker process: agentq's own loop with the variant's SQL and every write logged."""
    renew_sql, finish_sql, fixed = VARIANTS[variant]
    agentq.RENEW, agentq.FINISH = renew_sql, finish_sql
    poll = lease / 3
    out = open(log, "a", buffering=1)

    def logged(kind, fn):
        def call(con, *a):
            r = fn(con, *a)
            if kind == "claim":
                if r:
                    out.write(json.dumps([time.time(), "claim", r[0], r[2], True, os.getpid()]) + "\n")
            elif kind == "finish" or not r:
                out.write(json.dumps([time.time(), kind, a[0], a[1], r, os.getpid()]) + "\n")
            return r
        return call

    agentq.claim, agentq.renew, agentq.finish = (logged("claim", agentq.claim), logged("renew", agentq.renew),
                                                 logged("finish", agentq.finish))
    con = agentq.connect(db)
    while True:
        if not agentq.run_one(con, str(os.getpid()), fixed or lease, lambda m: None):
            time.sleep(poll)


def children(pid):
    try:
        return [int(x) for x in open(f"/proc/{pid}/task/{pid}/children").read().split()]
    except OSError:
        return []


def send(pid, sig):
    """Signal a process, or with -pid its whole group: a job is a group of its own (shell, sleep, date)."""
    try:
        os.kill(pid, sig)
    except ProcessLookupError:
        pass  # it ended in the meantime


def run(variant, seed, o):
    rng = random.Random(seed)
    with tempfile.TemporaryDirectory(dir=o.dir) as d:
        db, wlog, jlog = (os.path.join(d, n) for n in ("q.db", "workers.log", "jobs.log"))
        con = agentq.connect(db)
        con.executescript(agentq.SCHEMA)
        for _ in range(o.jobs):
            secs = round(rng.uniform(0.3, 2 * o.lease), 2)
            con.execute("INSERT INTO jobs(cmd, max_attempts) VALUES (?, 99)", (
                f'echo "$AGENTQ_JOB $AGENTQ_ATTEMPT start $(date +%s.%N)" >> {jlog}; sleep {secs}; '
                f'echo "$AGENTQ_JOB $AGENTQ_ATTEMPT end $(date +%s.%N)" >> {jlog}',))
        spawn = lambda: subprocess.Popen([sys.executable, os.path.abspath(__file__), "--worker", db, variant, str(o.lease), wlog])
        procs = [spawn() for _ in range(o.workers)]
        faults = ["kill"] * o.kills + ["pause"] * o.pauses
        rng.shuffle(faults)
        # Faults are spread over the time the jobs need at full speed.
        span = o.jobs * (0.3 + 2 * o.lease) / 2 / o.workers
        when = sorted(rng.uniform(0.5, span) for _ in faults)
        t0, resume, killed = time.time(), [], []
        while time.time() - t0 < o.deadline:
            now = time.time() - t0
            for r in [r for r in resume if r[0] <= now]:
                resume.remove(r)
                for pid in reversed(r[1]):
                    send(pid, signal.SIGCONT)
            if when and when[0] <= now:
                frozen = {p for r in resume for p in r[1]}
                busy = [p for p in procs if p.pid not in frozen and children(p.pid)]
                if busy:
                    when.pop(0)
                    victim = rng.choice(busy)
                    if faults.pop(0) == "kill":
                        victim.kill()
                        victim.wait()
                        killed.append((time.time(), victim.pid))
                        procs[procs.index(victim)] = spawn()
                    else:
                        send(victim.pid, signal.SIGSTOP)
                        pids = [victim.pid] + [-k for k in children(victim.pid)]
                        for pid in pids[1:]:
                            send(pid, signal.SIGSTOP)
                        resume.append((now + o.pause, pids))
            left = con.execute("SELECT count(*) FROM jobs WHERE state != 'done'").fetchone()[0]
            if not left and not when and not resume and not any(children(p.pid) for p in procs):
                break
            time.sleep(0.02)
        wall = time.time() - t0
        stuck = con.execute("SELECT count(*) FROM jobs WHERE state != 'done'").fetchone()[0]
        for p in procs:
            p.kill()
            p.wait()
        events = sorted(json.loads(x) for x in open(wlog))
        starts, ends = {}, {}
        for line in open(jlog):
            j, a, kind, t = line.split()
            (starts if kind == "start" else ends)[(int(j), int(a))] = float(t)
    claims = {(e[2], e[3]): e for e in events if e[1] == "claim"}
    latest = lambda job, t: max(a for (j, a), e in claims.items() if j == job and e[0] <= t)
    finishes = [e for e in events if e[1] == "finish"]
    stale = [e for e in finishes if latest(e[2], e[0]) > e[3]]
    overlap = 0
    for (j, a), t in starts.items():
        prev = (j, a - 1)
        if prev in starts:
            gave_up = [e[0] for e in events if e[1] == "renew" and (e[2], e[3]) == prev]
            overlap += ends.get(prev, gave_up[0] if gave_up else float("inf")) > t
    back = []
    for t, pid in killed:
        mine = [k for k, e in claims.items() if e[5] == pid and e[0] <= t
                and not any(f[1] == "finish" and (f[2], f[3]) == k for f in events)]
        for j, a in mine:
            # Skip a job that another worker had already taken over before the kill.
            if (j, a + 1) in claims and claims[(j, a + 1)][0] >= t:
                back.append(round(claims[(j, a + 1)][0] - t, 3))
    return {"variant": variant, "seed": seed, "jobs": o.jobs, "never_done": stuck, "executions": len(starts),
            "extra_executions": len(starts) - len({j for j, _ in starts}), "overlapping_attempts": overlap,
            "stale_results_accepted": sum(1 for e in stale if e[4]), "stale_results_refused": sum(1 for e in stale if not e[4]),
            "stopped_after_lost_lease": sum(1 for e in events if e[1] == "renew"),
            "kills": o.kills - faults.count("kill"), "pauses": o.pauses - faults.count("pause"),
            "seconds_to_reclaim": back, "wall_s": round(wall, 2)}


def main():
    if sys.argv[1:2] == ["--worker"]:
        return worker(sys.argv[2], sys.argv[3], float(sys.argv[4]), sys.argv[5])
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--seeds", type=int, default=10)
    ap.add_argument("--jobs", type=int, default=40)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--lease", type=float, default=1.5)
    ap.add_argument("--kills", type=int, default=5)
    ap.add_argument("--pauses", type=int, default=5)
    ap.add_argument("--pause", type=float, default=3.0, help="seconds a paused worker is frozen")
    ap.add_argument("--deadline", type=float, default=40)
    ap.add_argument("--dir")
    o = ap.parse_args()
    trials = []
    for seed in range(1, o.seeds + 1):
        for v in VARIANTS:
            trials.append(run(v, seed, o))
            print(json.dumps(trials[-1]), flush=True)
    summary = []
    for v in VARIANTS:
        t = [x for x in trials if x["variant"] == v]
        back = sorted(b for x in t for b in x["seconds_to_reclaim"])
        summary.append({"variant": v, "runs": len(t), "median_wall_s": statistics.median(x["wall_s"] for x in t),
                        **{k: sum(x[k] for x in t) for k in (
                            "jobs", "kills", "pauses", "never_done", "executions", "extra_executions", "overlapping_attempts",
                            "stale_results_accepted", "stale_results_refused", "stopped_after_lost_lease")},
                        "reclaims_after_kill": len(back), "reclaim_median_s": statistics.median(back) if back else None,
                        "reclaim_max_s": back[-1] if back else None})
    settings = {k: v for k, v in vars(o).items() if k not in ("out", "dir")}
    json.dump({"settings": settings, "summary": summary, "trials": trials}, open(o.out, "w"), indent=1)
    for s in summary:
        print(json.dumps(s))


if __name__ == "__main__":
    main()
