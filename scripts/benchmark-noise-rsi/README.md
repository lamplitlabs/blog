# How many runs before an automated loop believes a speedup?

Scripts and data behind the post
`_posts/AI/2026-12-25-ai-native-sdlc-benchmark-noise-rsi-loop-measured.md`.

- `work.c`: a fixed memory-bound loop. `work <scale>` (1000 = baseline)
  prints wall ns, a checksum and thread CPU ns.
- `collect.py --bin <work> --rounds N --condition NAME [--spinners K]`: per
  round runs the five arms A, A2 (1000), F1 (990), F3 (970), S3 (1030) once
  each in a random order, as fresh processes; CSV on stdout.
- `jekyll_aa.sh N`: times N builds of this site from the same tree.
- `analyze.py <csv>... --jekyll <tsv>`: decision rules (one run, mean,
  fastest, Mann-Whitney U, paired sign test, U-test that must repeat) over
  resampled contiguous windows, the 50-no-op ratchet, and the cached
  baseline case. Standard library only.
- `gen_images.mjs`: the header and four charts as webp. Needs the `sharp`
  npm package; point `SHARP_FROM` at a directory whose `node_modules` has it.

Data: `scripts/data/benchmark-noise-rsi/` (raw CSV/TSV, `env.txt`) and
`scripts/data/benchmark-noise-rsi.json` (all numbers in the post).

```sh
gcc -O2 -o /tmp/bn-work scripts/benchmark-noise-rsi/work.c
python3 scripts/benchmark-noise-rsi/collect.py --bin /tmp/bn-work --rounds 300 --condition shared > shared.csv
python3 scripts/benchmark-noise-rsi/collect.py --bin /tmp/bn-work --rounds 300 --condition spinners --spinners 2 > spinners.csv
sh scripts/benchmark-noise-rsi/jekyll_aa.sh 12 > jekyll-aa.tsv
python3 scripts/benchmark-noise-rsi/analyze.py shared.csv spinners.csv --jekyll jekyll-aa.tsv > scripts/data/benchmark-noise-rsi.json
SHARP_FROM=/path/to/project-with-sharp node scripts/benchmark-noise-rsi/gen_images.mjs
```
