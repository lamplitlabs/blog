#!/usr/bin/env python3
"""How do five ways to claim a job behave when several processes claim at once?

    python3 scripts/agent-job-queue/claim_bench.py --out claims.json

Every worker is its own process with its own connection. All start at a barrier and
claim until the queue is empty. A job handed out twice is counted from the workers'
own lists, not from the database. Only claiming is timed; no job does any work.
"""
import argparse
import json
import multiprocessing as mp
import os
import platform
import sqlite3
import statistics
import sys
import tempfile
import time

PICK = "SELECT id FROM jobs WHERE state='queued' ORDER BY id LIMIT 1"
TAKE = "UPDATE jobs SET state='running', worker=? WHERE id=?"
BUSY = ("SQLITE_BUSY", "SQLITE_BUSY_SNAPSHOT")


def naive(con, me):
    """What `with con:` around a SELECT and an UPDATE does with the driver's defaults."""
    with con:
        row = con.execute(PICK).fetchone()
        if row:
            con.execute(TAKE, (me, row[0]))
    return row and row[0]


def explicit(begin):
    def claim(con, me):
        con.execute(begin)
        try:
            row = con.execute(PICK).fetchone()
            if row:
                con.execute(TAKE, (me, row[0]))
            con.execute("COMMIT")
            return row and row[0]
        except sqlite3.OperationalError:
            con.execute("ROLLBACK")
            raise
    return claim


def compare_and_set(con, me):
    while True:
        row = con.execute(PICK).fetchone()
        if not row:
            return None
        if con.execute(TAKE + " AND state='queued'", (me, row[0])).rowcount == 1:
            return row[0]


def one_statement(con, me):
    rows = con.execute(f"UPDATE jobs SET state='running', worker=? WHERE id=({PICK}) RETURNING id", (me,)).fetchall()
    return rows[0][0] if rows else None


# name -> (claim function, isolation_level for sqlite3.connect)
STRATEGIES = {
    "naive": (naive, "DEFERRED"),
    "begin-deferred": (explicit("BEGIN"), None),
    "begin-immediate": (explicit("BEGIN IMMEDIATE"), None),
    "compare-and-set": (compare_and_set, None),
    "one-statement": (one_statement, None),
}


def open_db(path, isolation, mode):
    con = sqlite3.connect(path, timeout=10, isolation_level=isolation)
    if mode == "wal":
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA synchronous=NORMAL")
    return con


def worker(path, name, mode, me, barrier, out):
    fn, isolation = STRATEGIES[name]
    con = open_db(path, isolation, mode)
    got, waits, busy = [], [], {}
    barrier.wait()
    start = time.monotonic()
    while True:
        t = time.perf_counter()
        while True:
            try:
                job = fn(con, me)
                break
            except sqlite3.OperationalError as e:
                if e.sqlite_errorname not in BUSY:
                    raise
                busy[e.sqlite_errorname] = busy.get(e.sqlite_errorname, 0) + 1
        if job is None:
            break
        waits.append(time.perf_counter() - t)
        got.append(job)
    out.put((got, waits, busy, start, time.monotonic()))


def trial(dirname, name, mode, workers, jobs):
    path = os.path.join(dirname, "q.db")
    for suffix in ("", "-wal", "-shm", "-journal"):
        if os.path.exists(path + suffix):
            os.remove(path + suffix)
    con = open_db(path, None, mode)
    con.executescript("CREATE TABLE jobs(id INTEGER PRIMARY KEY, state TEXT NOT NULL DEFAULT 'queued', worker INTEGER);"
                      "CREATE INDEX jobs_open ON jobs(state, id);")
    con.execute("BEGIN")
    con.executemany("INSERT INTO jobs(id) VALUES (?)", [(i,) for i in range(1, jobs + 1)])
    con.execute("COMMIT")
    con.close()
    barrier, out = mp.Barrier(workers), mp.Queue()
    ps = [mp.Process(target=worker, args=(path, name, mode, i, barrier, out)) for i in range(workers)]
    for p in ps:
        p.start()
    res = [out.get() for _ in ps]
    for p in ps:
        p.join()
    claims = [j for r in res for j in r[0]]
    waits = sorted(w for r in res for w in r[1])
    busy = {}
    for r in res:
        for k, v in r[2].items():
            busy[k] = busy.get(k, 0) + v
    seconds = max(r[4] for r in res) - min(r[3] for r in res)
    assert set(claims) == set(range(1, jobs + 1)), "a job was never handed out"
    return {"strategy": name, "mode": mode, "workers": workers, "jobs": jobs, "claims": len(claims),
            "jobs_claimed_twice_or_more": sum(1 for j in set(claims) if claims.count(j) > 1),
            "extra_claims": len(claims) - jobs, "busy_errors": busy, "seconds": round(seconds, 4),
            "claims_per_s": round(len(claims) / seconds, 1),
            "p50_ms": round(1000 * waits[len(waits) // 2], 4),
            "p99_ms": round(1000 * waits[int(len(waits) * 0.99)], 4), "max_ms": round(1000 * waits[-1], 4)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--jobs", type=int, default=1000)
    ap.add_argument("--repeats", type=int, default=10)
    ap.add_argument("--workers", default="1,2,4,8,16")
    ap.add_argument("--dir", help="directory for the test database (default: a temporary one)")
    o = ap.parse_args()
    plans = [(s, "wal", int(w)) for w in o.workers.split(",") for s in STRATEGIES]
    plans += [("one-statement", "default", int(w)) for w in o.workers.split(",")]
    trials = []
    with tempfile.TemporaryDirectory(dir=o.dir) as d:
        for r in range(o.repeats):
            for s, m, w in plans:   # interleaved: every repeat runs every arm once
                trials.append(dict(trial(d, s, m, w, o.jobs), repeat=r))
            print("repeat", r + 1, "of", o.repeats, file=sys.stderr, flush=True)
    summary = []
    for s, m, w in plans:
        t = [x for x in trials if (x["strategy"], x["mode"], x["workers"]) == (s, m, w)]
        summary.append({"strategy": s, "mode": m, "workers": w, "trials": len(t), "jobs": o.jobs * len(t),
                        "extra_claims": sum(x["extra_claims"] for x in t),
                        "jobs_claimed_twice_or_more": sum(x["jobs_claimed_twice_or_more"] for x in t),
                        "trials_with_duplicates": sum(1 for x in t if x["extra_claims"]),
                        "busy_errors": sum(sum(x["busy_errors"].values()) for x in t),
                        "busy_snapshot_errors": sum(x["busy_errors"].get("SQLITE_BUSY_SNAPSHOT", 0) for x in t),
                        **{k: statistics.median(x[k] for x in t) for k in ("claims_per_s", "p50_ms", "p99_ms", "max_ms")}})
    json.dump({"env": {"sqlite": sqlite3.sqlite_version, "python": platform.python_version(),
                       "kernel": platform.release(), "cpus": os.cpu_count()},
               "summary": summary, "trials": trials}, open(o.out, "w"), indent=1)
    for x in summary:
        print(f"{x['strategy']:<16} {x['mode']:<8} w={x['workers']:<3} extra={x['extra_claims']:<6} busy={x['busy_errors']:<6}"
              f" {x['claims_per_s']:>9.0f}/s p50={x['p50_ms']:.3f} p99={x['p99_ms']:.3f} max={x['max_ms']:.1f} ms")


if __name__ == "__main__":
    main()
