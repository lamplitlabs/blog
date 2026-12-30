# Go 1.27's goroutine leak profile as a test gate

Code and data behind the post
`_posts/Languages/2026-12-30-go-1-27-goroutine-leak-profile-test-gate-measured.md`.
Needs Go 1.27 and nothing outside the standard library. The Python scripts use
the standard library, except `gen_images.py`, which needs Pillow and the macOS fonts.

- `leakgate/`: the gate, a `TestMain` helper to copy into a project.
- `quote/`: a small package with a leak its tests do not notice. `go test ./quote`
  fails on purpose; make the channel buffered and it passes.
- `leakshapes/`, `shapes/`: 14 ways for a goroutine to wait, and what the profile,
  `testing/synctest` and a plain count say about each. `go run ./shapes`
- `tiny/`: when a leaked `sync.Mutex` is missing from the profile. `go run ./tiny`
- `goker.py`: the 63 bug reproductions in Go's own source tree, 50 runs each.
- `cost/`: the profile against `runtime.GC()`. `go run ./cost`
- `gate_runs.py`: the gate on `quote/` and on 24 recorded coding-agent patches.
- `gen_images.py`: draws the images of the post.

Recorded output is in `../data/go-goroutine-leak-profile/`. The machine was busy
with other work during the timings, so `cost.tsv` and `cost-second-run.tsv` differ.
Two more timing runs are not kept: one from before the `gap` columns existed, and
one that was cut off before its last row. Both showed the same pattern.
