---
layout: post
title: "AI-Native SDLC, Hands-On: A Job Queue for Coding Agents in One SQLite File"
date: 2026-12-27 06:00:00 +0000
categories: ai
tags: [ai, ai-sdlc, sdlc, agents, automation, python, sqlite, benchmark]
author: manishtiwari25
description: "Build a crash-safe job queue for coding agents with Python and SQLite. We killed 50 workers and froze 50 more to see which rules a queue really needs."
image:
  path: /assets/img/headers/ai/agent-job-queue-sqlite-leases-fencing-measured.webp
  alt: "Header graphic titled A job queue for coding agents in one SQLite file. For 400 jobs per version with 50 workers killed and 50 frozen, a claim with no lease never finished 50 jobs, adding a lease accepted 185 late results, adding renewal accepted 44, and adding an attempt check had 0 of both."
---

One coding agent in a terminal needs no queue. Three agents working through
twenty tasks overnight do. Two of them must not take the same task, and a
task must not vanish because its worker ran out of memory at 3 a.m.

You can build that queue with Python's standard library and one SQLite file.
This post builds it, then attacks it: 50 workers killed with `SIGKILL` and 50
frozen for longer than their lease, for each of four versions of the queue.

The short version:

- **Claim a job in one SQL statement.** A `SELECT` followed by an `UPDATE`
  handed out jobs twice in every run with two or more workers.
- **Make the claim a lease, and renew it.** Without a lease, each killed
  worker took one job with it for good: 50 of 400.
- **Put the attempt number in every later write.** With a lease but no such
  check, the queue accepted 44 results from workers that had already been
  replaced. With the check it accepted none.
- **A lease does not stop two attempts from overlapping.** It happened 57
  times in the finished version too. Give each attempt its own directory and
  branch.

## The queue

The whole tool is
[`agentq.py`](https://github.com/lamplitlabs/blog/blob/main/scripts/agent-job-queue/agentq.py),
169 lines with no dependencies. It needs SQLite 3.42 or newer, for
`RETURNING` and for `unixepoch('subsec')`. Check yours with
`python3 -c "import sqlite3; print(sqlite3.sqlite_version)"`.

```sh
python3 agentq.py add './run-agent.sh "fix issue 41"'   # any shell command
python3 agentq.py add './run-agent.sh "fix issue 42"'
python3 agentq.py work --name w1 &
python3 agentq.py work --name w2 &
wait
python3 agentq.py list
```

A job is a row: a command, a state (`queued`, `running`, `done`, `failed`), an
attempt counter and the time its lease ends. Three statements do the work.

**Claim.** Take the oldest job that is queued, or that is running with an
expired lease:

```sql
UPDATE jobs
   SET state = 'running', attempt = attempt + 1, worker = :worker,
       lease_until = unixepoch('subsec') + :lease
 WHERE id = (SELECT id FROM jobs
              WHERE attempt < max_attempts
                AND (state = 'queued'
                     OR (state = 'running' AND lease_until < unixepoch('subsec')))
              ORDER BY id LIMIT 1)
RETURNING id, cmd, attempt
```

**Renew.** While the command runs, the worker extends its lease three times
per lease period:

```sql
UPDATE jobs SET lease_until = unixepoch('subsec') + :lease
 WHERE id = :id AND attempt = :attempt AND state = 'running'
```

**Finish.** Exit code 0 is done. Anything else goes back in the queue until
the attempts run out:

```sql
UPDATE jobs
   SET state = CASE WHEN :code = 0 THEN 'done'
                    WHEN attempt < max_attempts THEN 'queued' ELSE 'failed' END,
       exit_code = :code, lease_until = NULL
 WHERE id = :id AND attempt = :attempt AND state = 'running'
```

If a renewal changes no row, the worker has lost the job. It kills the
command's process group and moves on. If a finish changes no row, the result
is refused.

## Watch it survive a kill

[`demo.sh`](https://github.com/lamplitlabs/blog/blob/main/scripts/agent-job-queue/demo.sh)
starts two workers with a 3-second lease on five jobs, and runs `kill -9` on
one of them in the middle of job 2.

![Terminal output of demo.sh. Workers w1 and w2 start jobs 1 and 2. After w2 is killed with kill -9 in the middle of job 2, w1 finishes jobs 3, 4 and 5, retries the failing job 4 once, then starts job 2 as attempt 2 and finishes it with exit 0. The final list shows jobs 1, 2, 3 and 5 done and job 4 failed after 2 attempts. The files include both job-2.1.log and job-2.2.log.](/assets/img/posts/ai/agent-job-queue-sqlite-leases-fencing-measured-demo.webp){: width="1500" height="1106" }

Job 2 came back as attempt 2 and finished. Job 4 always fails, so it stopped
after the two attempts it was allowed.

Now look at the last lines: there is a `job-2.1.log` *and* a `job-2.2.log`.
The kill hit the worker, not the command it had started. Attempt 1 carried on
as an orphan and wrote its file. We come back to that below.

## Rule 1: claim in one statement

The natural first version reads a job, then marks it:

```python
with con:
    row = con.execute("SELECT id FROM jobs WHERE state='queued' ORDER BY id LIMIT 1").fetchone()
    con.execute("UPDATE jobs SET state='running', worker=? WHERE id=?", (me, row[0]))
```

It looks like a transaction, but by default Python's `sqlite3` module opens
one only before a statement that writes. The `SELECT` runs outside it, and
another worker can read the same row before the `UPDATE`.

We ran this and four alternatives with 1 to 16 worker processes, each
emptying a queue of 1,000 jobs, ten times per cell.

![Two tables for five ways to claim a job with 1, 2, 4, 8 and 16 workers. Extra hand-outs in 10,000 jobs: SELECT then UPDATE gave 0, 12, 42, 184 and 366; the other four gave 0 everywhere. 99th percentile claim time: BEGIN rose from 0.07 ms with 1 worker to 73 ms with 16, SELECT then UPDATE to 36 ms, compare-and-set to 11 ms, while BEGIN IMMEDIATE stayed at 0.18 ms and one UPDATE with RETURNING at 0.38 ms.](/assets/img/posts/ai/agent-job-queue-sqlite-leases-fencing-measured-claims.webp){: width="1500" height="900" }

- **`SELECT`, then `UPDATE`** gave a job to a second worker 12 times in 10,000
  jobs with two workers and 366 times with sixteen. No error was raised.
- **The same inside a plain `BEGIN`** was correct but slow under load. SQLite
  lets both workers read, then refuses to upgrade the second one to a writer
  and returns
  [`SQLITE_BUSY`](https://sqlite.org/lang_transaction.html). With sixteen
  workers that meant 346,473 busy errors for 10,000 jobs. Our loop retries at
  once; a pause between tries would lower that count.
- **`BEGIN IMMEDIATE`**, **compare-and-set** (`UPDATE ... AND state='queued'`,
  then check the row count) and **one `UPDATE ... RETURNING`** gave out no
  job twice and raised no busy errors.

We use the single statement because there is nothing to forget. `BEGIN
IMMEDIATE` is just as good, and the better choice when a claim has to touch
two tables.

Speed does not decide between those three. All of them claimed thousands of
jobs per second, and repeats of the same test could differ by a factor of two
or more on this shared machine. An agent job takes minutes.

One setting did matter. With SQLite's defaults instead of WAL mode and
`synchronous=NORMAL`, the same statement managed 72 to 73 claims per second.
With two or more workers some claims waited for seconds, and the worst took
13.5 s. The price of the faster setting: after a power cut, the
[last few commits may be lost](https://sqlite.org/pragma.html#pragma_synchronous).
A crash of the worker does not lose them.

## Rules 2 and 3: leases, renewal and the attempt number

Next we ran four versions of the queue, each adding one rule to the one
before. Every run had 40 jobs of 0.3 to 3 seconds, six workers and a
1.5-second lease. During the run a script sent `SIGKILL` to five busy workers
and froze five others, together with their jobs, for 3 seconds. A frozen
worker stands in for a paused container or a laptop that slept. Ten runs per
version gives 400 jobs, 50 kills and 50 freezes.

![Table of what each version gets wrong over 400 jobs, 50 kills and 50 freezes. Claim with no lease: 50 jobs never finished. Adding a lease: 0 unfinished, 219 extra runs, 198 overlapping attempts, 185 late results accepted. Adding renewal: 89 extra runs, 54 overlaps, 44 late results accepted. Adding the attempt check: 99 extra runs, 57 overlaps, 0 late results accepted, 1 refused and 48 stopped after losing the lease.](/assets/img/posts/ai/agent-job-queue-sqlite-leases-fencing-measured-chaos.webp){: width="1500" height="640" }

**No lease: 50 jobs lost, one per kill.** Their rows say `running` for ever.

**A lease without renewal** brings every job back, but also takes jobs from
healthy workers whose work outlasts the lease. That caused 219 extra runs. If
each run is an agent session, you pay for each of them. A lease long enough
for the slowest job avoids this, but then a dead worker's job waits that long
too.

**With renewal** the lease can be short while the job is long. Extra runs
fell to 89. In the finished version a killed worker's job started again after
1.5 s in the median and 3.5 s at worst, with this 1.5 s lease.

**The attempt check** closes the last hole. Without it, 44 results came from
an attempt that had already been replaced, and the queue wrote them down as
the job's result. All our test jobs exit with 0, so this did no visible harm
here. With real jobs, a stale success marks a job done while its replacement
is still working, and a stale failure puts a running job back in the queue.

With the check, 48 workers found out at their next renewal and stopped, and
one had its finished result refused. The 99 extra runs are those 49 plus the
50 kills: at most one new run per fault.

[`demo_pause.sh`](https://github.com/lamplitlabs/blog/blob/main/scripts/agent-job-queue/demo_pause.sh)
shows the refusal on its own. It freezes only the worker, so the job ends
while nobody is watching:

![Timeline of demo_pause.sh. Worker w2 starts attempt 1 at 0 s and is frozen from 1.5 s to 6.5 s while its job runs on and ends at 4 s. The lease runs out and w1 claims attempt 2 at 4.5 s. At 6.5 s w2 wakes and reports exit 0 for attempt 1, which is refused. Attempt 2 finishes at 8.5 s and is accepted.](/assets/img/posts/ai/agent-job-queue-sqlite-leases-fencing-measured-frozen-worker.webp){: width="1500" height="620" }

A number that only grows and travels with every write is called a *fencing
token*. Martin Kleppmann's
[article on distributed locking](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html)
explains why a lock with a timeout needs one. Here the attempt counter does
the job, so it costs no extra column.

## What the queue cannot do: stop the overlap

Two attempts of the same job ran at the same time 57 times in the finished
version. An orphan keeps going after its worker dies, and a frozen worker
does not know that it lost the lease until it wakes.

The check protects the queue's row. It does not protect your files, your
branch or your pull request. Hosted queues have the same limit: Amazon SQS
[documents at-least-once delivery](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-visibility-timeout.html)
and recommends a heartbeat to extend the visibility timeout, its name for
this lease.

So keep attempts apart. `agentq.py` passes `AGENTQ_JOB` and `AGENTQ_ATTEMPT`
to the command, and
[`run-agent.sh`](https://github.com/lamplitlabs/blog/blob/main/scripts/agent-job-queue/run-agent.sh)
turns them into a Git worktree and a branch:

```sh
#!/bin/sh
set -eu
b="job-$AGENTQ_JOB.$AGENTQ_ATTEMPT"
git worktree add -q -b "$b" "../$b"
cd "../$b"
$AGENT "$1"
```

Copy it into your repository, set `AGENT` to your agent's non-interactive
command and start the workers from the repository's root. We tested the script with a stand-in agent that fails
on its first attempt: attempt 2 got a clean worktree, and the files of
attempt 1 were still there to read. Remove old worktrees yourself with
`git worktree remove`. We compared worktrees with six other ways to give a
job its checkout in
[Which Git Clone Should an Agent Job Get?]({% post_url AI/2026-12-23-ai-native-sdlc-git-clone-strategies-agent-jobs-measured %})

Then push, open the pull request or deploy in a separate step, and only for
the attempt that the queue recorded as `done`. An action the outside world
can see should not happen inside an attempt that may run twice.

## Before you rely on it

- **One machine only.** WAL mode
  [does not work over a network filesystem](https://sqlite.org/wal.html). For
  workers on several machines use a server: PostgreSQL has
  [`FOR UPDATE SKIP LOCKED`](https://www.postgresql.org/docs/current/sql-select.html)
  for queue-like tables. The lease and the attempt check carry over.
- **Update SQLite.** Versions 3.7.0 to 3.51.2 probably all have a
  [rare WAL bug](https://sqlite.org/wal.html) that can corrupt a database when
  two connections write or checkpoint at the same instant. It is fixed in
  3.51.3, with backports in 3.44.6 and 3.50.7. Our tests ran on Ubuntu's
  3.45.1, which falls in the affected range. We saw no corruption, but we did
  not look for this bug.
- **Leases use the system clock.** If the clock jumps forward, leases end
  early. The attempt check still holds; you pay for an extra run.
- **A crash uses up an attempt.** The default is three. That is deliberate: a
  job that kills its worker every time should stop.
- **Commands can escape.** The worker kills the command's process group. A
  program that starts its own session survives that.
- **Commands run with your rights.** Anyone who can write to the database file
  can run a command as you. Do not put untrusted text into a job.
- **The test is small.** The machine is a virtual one with 2 vCPUs (Xeon Platinum
  8272CL, Linux 7.0, Python 3.12.3), the jobs were `sleep`, and the lease was
  1.5 s to keep the runs short. For agents, start with the default of 60 s.
  The counts will differ on your machine.

## Run it yourself

```sh
git clone https://github.com/lamplitlabs/blog && cd blog
sh scripts/agent-job-queue/demo.sh
sh scripts/agent-job-queue/demo_pause.sh
python3 scripts/agent-job-queue/claim_bench.py --out claims.json --repeats 1
python3 scripts/agent-job-queue/chaos.py --out chaos.json --seeds 1   # Linux
```

The two demos take under half a minute together. The last two commands
are one-round versions of our tests, at one to two minutes each. The
[scripts](https://github.com/lamplitlabs/blog/tree/main/scripts/agent-job-queue)
and the
[raw results](https://github.com/lamplitlabs/blog/tree/main/scripts/data/agent-job-queue)
are in this blog's repository.

## When you want more than a queue

A queue decides who works on what. It does not review the result, check that
the tests pass or stop a bad change from landing.
[**Hive**](https://hivefleet.dev/), Lamplit Labs' open-source agent harness,
covers those steps too: you give it a task and get a reviewed pull request,
on your own machines. It meets the same problem as this post. Its
[runner documentation](https://hivefleet.dev/docs/runner/) describes how a run
renews its job's lease, and how a run whose lease lapsed is treated as stale
once another run has taken the job. Its
[self-improvement loop](https://hivefleet.dev/rsi/) feeds jobs through the
same runner, and unattended work of that kind is where lost and doubled jobs
hurt most.

If you only need three agents and twenty tasks tonight, start with the 169
lines.

## Sources

- SQLite: [transactions](https://sqlite.org/lang_transaction.html),
  [`RETURNING`](https://sqlite.org/lang_returning.html),
  [WAL mode](https://sqlite.org/wal.html),
  [`PRAGMA synchronous`](https://sqlite.org/pragma.html#pragma_synchronous),
  [date and time functions](https://sqlite.org/lang_datefunc.html).
- Python: [`sqlite3` transaction control](https://docs.python.org/3/library/sqlite3.html#transaction-control).
- Amazon SQS: [visibility timeout](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-visibility-timeout.html).
- PostgreSQL: [`SELECT`, the locking clause](https://www.postgresql.org/docs/current/sql-select.html).
- Martin Kleppmann,
  [How to do distributed locking](https://martin.kleppmann.com/2016/02/08/how-to-do-distributed-locking.html), 2016.
