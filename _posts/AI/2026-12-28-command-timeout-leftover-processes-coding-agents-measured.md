---
layout: post
title: "AI-Native SDLC, Hands-On: A Command Timeout That Leaves Nothing Running"
date: 2026-12-28 06:00:00 +0100
categories: ai
tags: [ai, ai-sdlc, sdlc, agents, automation, python, linux, benchmark]
author: manishtiwari25
description: "A coding agent's command hits its time limit, but the dev server it started lives on. We tested six ways to stop a command, and built one in 100 lines."
image:
  path: /assets/img/headers/ai/command-timeout-leftover-processes-coding-agents-measured.webp
  alt: "Header graphic titled A command timeout that leaves nothing running. Of nine situations, a process outlived its time limit in nine with subprocess.run, nine with Node.js exec, seven with timeout -k, five with a process group kill, two with leash.py and one with systemd-run."
---

A coding agent runs `npm start & npm test`. The tests hang, the time limit
passes, and the agent gets its error message. The dev server is still running.
On the next try the port is taken, the tests fail for a new reason, and the
agent starts to debug a problem that is not in the code.

We put a one-second limit on nine kinds of command in six different ways, ten
times each, and looked for processes that were still alive afterwards.

The short version:

- **`subprocess.run(..., shell=True, timeout=...)` stops the shell, not what
  the shell started.** It left something running in all nine situations. So did
  Node's `exec` with its `timeout` option.
- **Killing the process group fixes the common cases.** It misses everything
  that moves to a session of its own, such as tmux or `ssh-agent`.
- **`timeout -k` is weaker than it looks.** It never sent the second, stronger
  signal when the shell obeyed the first one and a helper did not.
- **On Linux, two tools catch the daemons too:** a 100-line Python wrapper
  shown below, and `systemd-run`, which keeps its limit even if the program
  that asked for it is killed.

## See it happen

[`demo.sh`](https://github.com/lamplitlabs/blog/blob/main/scripts/command-timeout/demo.sh)
has a test script that starts a web server in the background and then hangs.
It runs the script twice with Python's `subprocess.run` and a three-second
limit, then twice with our wrapper:

![Terminal output of demo.sh. After subprocess.run times out at 3 seconds, something still answers on port 8123, and the second attempt prints Address already in use. Under leash.py both attempts reach the limit, two leftover processes are ended each time, and port 8123 is free.](/assets/img/posts/ai/command-timeout-leftover-processes-coding-agents-measured-demo.webp){: width="1500" height="616" }

With `subprocess.run`, the second attempt fails on a port that the first one
still holds. With the wrapper, both attempts start clean.

To reproduce it on Linux with Python 3:

```sh
git clone --depth 1 https://github.com/lamplitlabs/blog
cd blog/scripts/command-timeout
sh demo.sh          # uses port 8123; pass another number to change it
```

## Why the server survives

Killing a process on Linux does not kill its children. `shell=True` starts a
shell, the shell starts your command, and the time limit applies to the shell.

The documentation is clear about this if you know to look. Python says
that on a timeout
[the child process will be killed and waited for](https://docs.python.org/3/library/subprocess.html#subprocess.run):
the child, and nothing about grandchildren. Node.js says that
[child processes of child processes will not be terminated](https://nodejs.org/api/child_process.html#subprocesskillsignal)
on Linux when you kill their parent.

So the question for any time limit is how far it reaches. There are four
useful boundaries:

![Diagram of nested boundaries. One process holds only the shell. The process group adds npm test and the background npm start. The process tree under a subreaper adds a tmux server, ssh-agent and a setsid command. The control group encloses all of these. A job started by systemd sits outside every boundary.](/assets/img/posts/ai/command-timeout-leftover-processes-coding-agents-measured-boundaries.webp){: width="1500" height="900" }

- **One process.** The default in most languages.
- **A process group.** Everything a shell script starts normally stays in one
  group, and one signal can reach all of it. A process leaves the group by
  calling [`setsid`](https://man7.org/linux/man-pages/man2/setsid.2.html),
  which is what daemons do.
- **A process tree with a subreaper.** When a parent dies, its children are
  handed to process 1 and the link to you is lost. A process can ask to be the
  [child subreaper](https://man7.org/linux/man-pages/man2/PR_SET_CHILD_SUBREAPER.2const.html)
  and have them handed to itself instead.
- **A control group.** The kernel keeps the membership list. A child starts in
  its parent's group, and a new session does not change that.

## Nine situations, six limits

Each command below sleeps for 30 seconds or starts a helper that does. The
limit is one second. After it has passed we wait another 1.5 seconds, then
search `/proc` for a random token that every process of that run carries.

![Table of nine situations against six limiters, ten runs per cell; every cell is either 10 of 10 or 0. subprocess.run and Node.js exec leak in all nine rows. timeout -k is clean only for the child process and the background helper. The group kill also handles a helper that ignores SIGTERM and one left by a finished command. leash.py leaks only when it is killed itself or systemd starts the job. systemd-run leaks only in that last case.](/assets/img/posts/ai/command-timeout-leftover-processes-coding-agents-measured-matrix.webp){: width="1500" height="980" }

What we take from it:

**`timeout -k 1` left the stubborn helper alive.** The `-k` option promises a
SIGKILL if the command is still running after the first signal. Here the shell
exited on SIGTERM, so `timeout` saw its command end and was finished. The
helper that ignored SIGTERM stayed. Sending SIGKILL to the group
yourself, as the `killpg` column does, closes that gap.

**A command that succeeds can leave a process as well.** In the "command ends,
helper stays" row, the command prints `tests passed` and exits at once. A tool
that only cleans up after a timeout never cleans up here.

**Only systemd survives the death of the limiter.** If the agent's own process
is killed, a limit that lives inside it dies too. systemd holds the limit in a
different process, so the command still ends on time.

**Nothing catches work handed to another service.** A command that calls
`systemd-run` itself asks another process to start the job, so the job is never
inside the boundary. `docker run -d` has the same shape: the Docker daemon
starts the container, not your shell. We did not test Docker.

### The helper that turns a pass into a timeout

A leftover helper also holds the command's output open, and a caller that reads
the output waits for it. This command finishes at once, but its helper lives for
eight seconds. The limit is two seconds:

| How it was run | Caller waited | What the caller saw |
| --- | ---: | --- |
| `subprocess.run(..., timeout=2)` | 2.0 s | `TimeoutExpired` |
| `timeout 2 sh -c ...` | 8.0 s | `tests passed` |
| `leash.py 2 -- sh -c ...` | 0.1 s | `tests passed` |
| `systemd-run ... sh -c ...` | 0.0 s | `tests passed` |

The first row is the worst for an agent: the tests passed and it was told that
they timed out. In the second row `timeout` had long exited, and the caller
waited four times the limit for the pipe to close.

## Which real programs escape?

We started eight everyday programs from a shell, killed the shell's process
group with SIGKILL, and looked again three seconds later. `http.server` is
Python's built-in web server, and Chromium was started by Playwright:

| Program | Left group? | Survived? |
| --- | --- | --- |
| `nohup sleep` | no | no |
| `http.server` | no | no |
| Chromium | yes | no |
| `setsid sleep` | yes | **yes** |
| tmux | yes | **yes** |
| screen | yes | **yes** |
| `ssh-agent` | yes | **yes** |
| `gpg-agent` | yes | **yes** |

Chromium runs in a group of its own, but it was gone once the Node.js process that
controlled it was. `nohup` only ignores the hang-up signal and does not leave
the group.

If your agents only run builds and tests, a process group kill may be enough. If
they use tmux to keep a server alive, or sign commits, it is not.

## The wrapper, in 100 lines

[`leash.py`](https://github.com/lamplitlabs/blog/blob/main/scripts/command-timeout/leash.py)
needs only Python's standard library:

```sh
python3 leash.py 600 -- sh -c 'npm start & npm test'
```

It returns the command's own exit code, 124 if the limit was reached (the same as
`timeout`), or 125 if something could not be killed. Three ideas do the work.

**Become the subreaper before starting anything.** From then on, orphans come to
us:

```python
ctypes.CDLL(None, use_errno=True).prctl(PR_SET_CHILD_SUBREAPER, 1, 0, 0, 0)
```

**Find the whole tree, not a group.** `/proc/<pid>/stat` holds each process's
parent. Because no orphan can get away, walking down from our own pid finds
every living descendant, whatever session it is in.

**Repeat until the kernel says there are no children left.** A process can fork
while we are reading the list, so one pass is not enough:

```python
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
```

`all_gone()` calls `waitpid` until it reports that this process has no children,
living or dead. The sweep runs after every command, including the ones that
succeed.

Our first version checked the `/proc` list instead, and could stop too early. A
process that dies between two reads can hide its children for a moment, and the
list then looks empty. `waitpid` cannot be fooled that way. We found this by
reading the code; no run showed it.

## Or let systemd do it

If the machine has a systemd user session, this needs no code:

```sh
systemd-run --user --wait --pipe --collect --quiet \
  --same-dir -E PATH \
  -p RuntimeMaxSec=600 -p TimeoutStopSec=5 \
  sh -c 'npm start & npm test'
```

[`RuntimeMaxSec`](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html)
is the limit. When the service stops, systemd
[kills all remaining processes in its control group](https://www.freedesktop.org/software/systemd/man/latest/systemd.kill.html),
which is the default `KillMode`. `TimeoutStopSec` is the time between SIGTERM and
SIGKILL.

Three things to know before you switch:

- **The environment is not passed on.** The command gets the service manager's
  variables, not your shell's. Name each one you need with `-E`.
- **A timeout looks like an ordinary failure.** We got exit code 1. Without
  `--quiet`, systemd-run prints `Finished with result: timeout`.
- **It needs a user session.** Many containers and CI runners have none.

The cost of each wrapper, for a command that does nothing, over 100 runs:

| Wrapper | Median time |
| --- | ---: |
| none | 1.1 ms |
| `timeout` | 2.2 ms |
| `systemd-run` | 18.9 ms |
| `leash.py` | 44.2 ms |

Most of the `leash.py` time is Python starting up and importing modules: that
alone had a median of 41.0 ms. For a test run that takes
seconds, it hardly matters.

## What to use

| Your situation | Use |
| --- | --- |
| Builds and tests, any Unix | Start the command in a new session, then `killpg` with SIGKILL after **every** run |
| Linux, and commands may start daemons | `leash.py` or the same idea in your language |
| Linux with a systemd user session, long unattended runs | `systemd-run` with `RuntimeMaxSec` |
| The command is not trusted | A container or a virtual machine; see [sandboxing agent tool calls]({% post_url AI/2026-10-30-ai-security-sandboxing-agent-tool-calls %}) |

In Python, the first row is `start_new_session=True` on `Popen` and
`os.killpg(p.pid, signal.SIGKILL)` once the wait ends, whether it ended in a
timeout or not.

The worker in our
[SQLite job queue]({% post_url AI/2026-12-27-agent-job-queue-sqlite-leases-fencing-measured %})
kills the group only when it loses its lease or is interrupted. It has no time
limit, and it leaves helpers alone when a command ends normally. Putting
`python3 leash.py 600 --` in front of the job's command adds both. One gap stays:
when the lease is lost, the worker sends SIGKILL to the whole group, `leash.py`
included, and a daemon can still get away.

Then give the agent a proper way to keep a server running, or it will keep
inventing its own. [Hive](https://hivefleet.dev), our tool for running a fleet of
coding agents, [documents both halves](https://hivefleet.dev/docs/harness/#step-timeouts):
a command that passes its step limit is killed with its whole process group, and
a server is started as a named background process that the agent can read, wait for
and stop. The error text also tells the agent what to do instead, so that it does
not repeat the same command.

## Limits of this test

- One machine: Ubuntu 24.04, 2 virtual CPUs, Linux 7.0, Python 3.12.3,
  Node.js 22.18.0, coreutils 9.4, systemd 255 and tmux 3.4. The commands are
  small stand-ins built around `sleep`, not real builds.
- `leash.py` is Linux only. macOS has process groups, but not the subreaper call
  or `/proc`.
- If `leash.py` itself gets SIGKILL, it cannot clean up. The table shows that
  as a leak.
- It cannot stop a process that runs as another user, for example through `sudo`.
  It reports exit code 125 when something is left. We did not test that path.
- None of these is a security boundary. A hostile command can ask another
  service to do its work, as the last row of the table shows.
- A PID namespace is another good boundary: when its first process dies, the
  kernel kills the rest. On this machine `unshare` was refused without root, so
  we left it out.

The scripts, the raw results of all 540 runs and the drawing code are in
[`scripts/command-timeout`](https://github.com/lamplitlabs/blog/tree/main/scripts/command-timeout)
and
[`scripts/data/command-timeout`](https://github.com/lamplitlabs/blog/tree/main/scripts/data/command-timeout).

## Sources

- Python: [`subprocess.run`](https://docs.python.org/3/library/subprocess.html#subprocess.run).
- Node.js: [`child_process`](https://nodejs.org/api/child_process.html#child_processexeccommand-options-callback).
- GNU coreutils: [`timeout`](https://www.gnu.org/software/coreutils/manual/html_node/timeout-invocation.html).
- Linux manual pages:
  [`setsid(2)`](https://man7.org/linux/man-pages/man2/setsid.2.html),
  [`PR_SET_CHILD_SUBREAPER`](https://man7.org/linux/man-pages/man2/PR_SET_CHILD_SUBREAPER.2const.html),
  [`cgroups(7)`](https://man7.org/linux/man-pages/man7/cgroups.7.html).
- systemd:
  [`systemd.service`](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html),
  [`systemd.kill`](https://www.freedesktop.org/software/systemd/man/latest/systemd.kill.html).
- Hive: [step timeouts and background processes](https://hivefleet.dev/docs/harness/#step-timeouts).
