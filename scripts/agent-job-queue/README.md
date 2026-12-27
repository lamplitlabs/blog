# A job queue for coding agents in one SQLite file

Scripts and data behind the post
`_posts/AI/2026-12-27-agent-job-queue-sqlite-leases-fencing-measured.md`.

- `agentq.py`: the queue. `add`, `work`, `list`; Python standard library
  only, SQLite 3.42 or newer (`RETURNING` and `unixepoch('subsec')`).
- `demo.sh`: two workers, five jobs, one worker killed with `kill -9`.
- `demo_pause.sh`: a worker frozen for longer than its lease.
- `claim_bench.py`: five ways to claim a job with 1-16 processes; counts
  jobs handed out twice, busy errors and claim times.
- `chaos.py`: four versions of the queue under kills and freezes. Linux only
  (it reads `/proc`).
- `run-agent.sh`: runs one attempt in a Git worktree and branch of its own.
- `gen_images.py`: the header and four images, from the data, through the
  system's libgd.

Data: `scripts/data/agent-job-queue/` (`claims.json`, `chaos.json`,
`demo.txt`, `demo_pause.txt`).

```sh
D=scripts/data/agent-job-queue
sh scripts/agent-job-queue/demo.sh > $D/demo.txt 2>&1
sh scripts/agent-job-queue/demo_pause.sh > $D/demo_pause.txt
python3 scripts/agent-job-queue/claim_bench.py --out $D/claims.json   # about 12 minutes here
python3 scripts/agent-job-queue/chaos.py --out $D/chaos.json          # about 16 minutes here
python3 scripts/agent-job-queue/gen_images.py
```
