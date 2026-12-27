#!/usr/bin/env python3
"""agentq: a job queue for coding agents in one SQLite file. Standard library only.

    agentq.py add  './run-agent.sh issue-41'          # any shell command
    agentq.py work --name w1                          # run jobs until none are left
    agentq.py list

Three rules make it safe with several workers on one machine:
  1. claim is ONE statement, so two workers never get the same attempt;
  2. a claim is a lease that the worker renews, so a dead worker's job comes back;
  3. every later write names the attempt it belongs to, so a worker that lost its
     lease cannot overwrite the result of the worker that replaced it.
"""
import argparse
import datetime
import os
import signal
import sqlite3
import subprocess
import sys
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
  id           INTEGER PRIMARY KEY,
  cmd          TEXT    NOT NULL,
  state        TEXT    NOT NULL DEFAULT 'queued',  -- queued | running | done | failed
  attempt      INTEGER NOT NULL DEFAULT 0,         -- the fencing token: only ever grows
  max_attempts INTEGER NOT NULL DEFAULT 3,
  worker       TEXT,
  lease_until  REAL,
  exit_code    INTEGER
);
CREATE INDEX IF NOT EXISTS jobs_open ON jobs(state, id);
"""

CLAIM = """
UPDATE jobs
   SET state = 'running', attempt = attempt + 1, worker = :worker,
       lease_until = unixepoch('subsec') + :lease
 WHERE id = (SELECT id FROM jobs
              WHERE attempt < max_attempts
                AND (state = 'queued'
                     OR (state = 'running' AND lease_until < unixepoch('subsec')))
              ORDER BY id LIMIT 1)
RETURNING id, cmd, attempt
"""

RENEW = """
UPDATE jobs SET lease_until = unixepoch('subsec') + :lease
 WHERE id = :id AND attempt = :attempt AND state = 'running'
"""

FINISH = """
UPDATE jobs
   SET state = CASE WHEN :code = 0 THEN 'done'
                    WHEN attempt < max_attempts THEN 'queued' ELSE 'failed' END,
       exit_code = :code, lease_until = NULL
 WHERE id = :id AND attempt = :attempt AND state = 'running'
"""

# A job whose last allowed attempt died has nobody left to mark it.
GIVE_UP = """
UPDATE jobs SET state = 'failed', lease_until = NULL
 WHERE state = 'running' AND attempt >= max_attempts AND lease_until < unixepoch('subsec')
"""


def connect(path):
    # isolation_level=None: no hidden BEGIN from the driver, each statement is its own transaction.
    con = sqlite3.connect(path, timeout=10, isolation_level=None)
    con.execute("PRAGMA journal_mode = WAL")
    con.execute("PRAGMA synchronous = NORMAL")
    return con


def claim(con, worker, lease):
    # Read to the end: the write commits when the statement has finished, not at its first row.
    rows = con.execute(CLAIM, {"worker": worker, "lease": lease}).fetchall()
    return rows[0] if rows else None


def renew(con, job, attempt, lease):
    return con.execute(RENEW, {"id": job, "attempt": attempt, "lease": lease}).rowcount == 1


def finish(con, job, attempt, code):
    return con.execute(FINISH, {"id": job, "attempt": attempt, "code": code}).rowcount == 1


def poll(child, seconds):
    try:
        return child.wait(timeout=seconds)
    except subprocess.TimeoutExpired:
        return None


def stop(child):
    try:
        os.killpg(child.pid, signal.SIGKILL)  # the job and everything it started
    except ProcessLookupError:
        pass
    child.wait()


def run_one(con, worker, lease, say):
    con.execute(GIVE_UP)
    got = claim(con, worker, lease)
    if not got:
        return False
    job, cmd, attempt = got
    say(f"job {job} attempt {attempt}: start")
    env = dict(os.environ, AGENTQ_JOB=str(job), AGENTQ_ATTEMPT=str(attempt))
    child = subprocess.Popen(cmd, shell=True, env=env, start_new_session=True)
    try:
        while (code := poll(child, lease / 3)) is None:
            if not renew(con, job, attempt, lease):
                stop(child)
                say(f"job {job} attempt {attempt}: lease lost, stopped")
                return True
    except BaseException:  # Ctrl-C, SIGTERM, a locked database: never leave the job running alone
        stop(child)
        raise
    kept = finish(con, job, attempt, code)
    say(f"job {job} attempt {attempt}: exit {code}" + ("" if kept else ", REFUSED: a newer attempt owns this job"))
    return True


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--db", default=os.environ.get("AGENTQ_DB", "agentq.db"))
    sub = p.add_subparsers(dest="verb", required=True)
    a = sub.add_parser("add")
    a.add_argument("cmd")
    a.add_argument("--attempts", type=int, default=3)
    w = sub.add_parser("work")
    w.add_argument("--name", default=f"w{os.getpid()}")
    w.add_argument("--lease", type=float, default=60, help="seconds a silent worker keeps its job")
    w.add_argument("--forever", action="store_true", help="wait for new jobs instead of stopping")
    sub.add_parser("list")
    o = p.parse_args()

    con = connect(o.db)
    con.executescript(SCHEMA)
    if o.verb == "add":
        print("job", con.execute("INSERT INTO jobs(cmd, max_attempts) VALUES (?, ?)", (o.cmd, o.attempts)).lastrowid)
    elif o.verb == "list":
        print(f"{'id':>3} {'state':<8} {'try':>3} {'worker':<7} {'exit':>4}  cmd")
        for r in con.execute("SELECT id, state, attempt, worker, exit_code, cmd FROM jobs ORDER BY id"):
            print(f"{r[0]:>3} {r[1]:<8} {r[2]:>3} {r[3] or '-':<7} {'-' if r[4] is None else r[4]:>4}  {r[5]}")
    else:
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))

        def say(msg):
            print(f"[{datetime.datetime.now():%H:%M:%S.%f}"[:-5] + f" {o.name}] {msg}", flush=True)

        while True:
            if run_one(con, o.name, o.lease, say):
                continue
            # Nothing to claim now. A running job may still come back when its lease ends.
            busy = con.execute("SELECT count(*) FROM jobs WHERE state IN ('queued', 'running')").fetchone()[0]
            if not busy and not o.forever:
                return 0
            time.sleep(min(1.0, o.lease / 3))
    return 0


if __name__ == "__main__":
    sys.exit(main())
