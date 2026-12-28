# A command timeout that leaves nothing running

Scripts and data behind the post
`_posts/AI/2026-12-28-command-timeout-leftover-processes-coding-agents-measured.md`.
Linux only; Python standard library.

- `leash.py`: runs one command with a time limit and ends everything it
  started, using a child subreaper.
- `matrix.py`: six ways to limit a command, nine situations; counts the runs
  that left a process behind. Needs a systemd user session, Node.js and tmux.
  It calls `py_run.py` and `node_exec.js`.
- `real_programs.py`: which everyday programs leave their process group.
- `demo.sh`: a hung test command with a dev server, run twice.
- `pipe.sh`: how long a caller waits when a helper keeps the output open.
- `overhead.py`: what each wrapper adds to a command that does nothing.
- `gen_images.py`: draws the post's images from the data.

Results are in `scripts/data/command-timeout/`.

```sh
python3 matrix.py --out matrix.json --trials 10     # about 25 minutes
python3 real_programs.py --out real-programs.json --playwright <playwright-core directory>
python3 overhead.py --out overhead.json
```
