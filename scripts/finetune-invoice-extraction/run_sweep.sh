#!/usr/bin/env bash
# Full fine-tune SmolLM2-135M-Instruct on synthetic invoice e-mails with llama-finetune, one epoch
# at a time, and benchmark every checkpoint with bench.py (ft and ft+schema on test_in and test_shift).
# Resumable: a finished checkpoint or benchmark is skipped, so a killed run can be started again.
#
#   scripts/finetune-invoice-extraction/run_sweep.sh <work_dir> <base.gguf>
#
# <work_dir> must hold train_<N>.txt and sets.json from data.py. Env: SIZES (default "100 400 1600"),
# LRS (default "1e-4"; the post's runs used 3e-5, 1e-4 diverged), EPOCHS (default 3), TRAIN (default
# "fixed" = train_<N>.txt, the 20 vendors of the test set; "varied" = train_varied_<N>.txt, tags v<N>_...).
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
work=$(cd "$1" && pwd); base=$(cd "$(dirname "$2")" && pwd)/$(basename "$2")
SIZES=${SIZES:-"100 400 1600"}; LRS=${LRS:-"1e-4"}; EPOCHS=${EPOCHS:-3}; TRAIN=${TRAIN:-fixed}
if [[ $TRAIN == varied ]]; then file=train_varied_; pre=v; else file=train_; pre=n; fi
mkdir -p "$work/models" "$work/logs"
python3 "$here/bench.py" --work "$work" --out "$work/raw.json" \
  --model "base=$base:chat+schema_null,chat+schema_tight,fewshot3,fewshot3+schema"
for lr in $LRS; do
  for n in $SIZES; do
    prev=$base
    for ep in $(seq 1 "$EPOCHS"); do
      tag="${pre}${n}_lr${lr}_ep${ep}"; out=$work/models/$tag.gguf
      if [[ ! -f $out ]]; then
        start=$(date +%s)
        llama-finetune -m "$prev" -f "$work/$file$n.txt" -c 256 -b 256 -ub 256 -ngl 99 \
          -epochs 1 -lr "$lr" -s 1 -o "$out.part" > "$work/logs/$tag.train.log" 2>&1
        mv "$out.part" "$out"
        echo $(( $(date +%s) - start )) > "$work/logs/$tag.train_seconds"
      fi
      python3 "$here/bench.py" --work "$work" --out "$work/raw.json" --model "$tag=$out:ft,ft+schema"
      [[ $prev != "$base" ]] && rm -f "$prev"   # keep disk flat: only the latest checkpoint per run
      prev=$out
      echo "$(date +%T) done $tag"
    done
  done
done
