# Find the merge that broke main when the test is flaky

Scripts and data behind the post
`_posts/AI/2026-12-29-git-bisect-flaky-test-find-breaking-merge-measured.md`.
Git and the Python standard library; only `gen_images.py` needs Pillow and the
macOS fonts.

- `flakebisect.py`: measures how flaky the test is, then searches for the first
  bad commit until it is 99% sure.
- `demo.sh`: a small repository with a known bug and a flaky test.
- `slug_rule.sh`: the rule that merge 4be20b1 of this repository broke, with an
  optional flake.
- `replay.py`: 100 searches per method over the 48 changes to main up to that one.
  `replay-after-repair.json` is the same with a range that ends after the repair.
- `simulate.py`: 2,000 simulated searches per strategy and flake rate.
- `gen_images.py`: draws the post's images from the data.

Results are in `scripts/data/flaky-bisect/`.

```sh
sh demo.sh
python3 replay.py > ../data/flaky-bisect/replay.json           # needs the full git history
python3 simulate.py > ../data/flaky-bisect/simulation.json     # a few minutes
```
