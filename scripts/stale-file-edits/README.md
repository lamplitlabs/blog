# Stale file edits

What happens when an agent writes a file that changed after it was read.

- `safe_edit.py`: read/write helper that saves, merges or refuses. Python 3.9+, git 2.44+, macOS or Linux.
- `test_safe_edit.py`: its tests.
- `demo.py`: one stale edit written four ways.
- `replay.py`: replays real edits from merge commits through six edit formats.
- `summarise.py`: counts the outcomes.
- `race.py`: eight processes edit one file at the same time.
- `gen_images.py`: draws the post's images (Pillow, macOS Arial and Menlo).

Results are in `scripts/data/stale-file-edits/`; `repos.json` holds the commits used.

```sh
python3 test_safe_edit.py
git clone --bare --single-branch https://github.com/rust-lang/cargo cargo.git
python3 replay.py --merges 3000 --out cases.tsv.gz cargo.git
python3 summarise.py cases.tsv.gz summary.json
python3 race.py 10 > race.json
```
