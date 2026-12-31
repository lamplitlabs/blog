#!/usr/bin/env bash
# The whole sweep of the loss-mask post, most important runs first. Resumable: finished runs are skipped.
#   scripts/finetune-loss-mask/run_sweep.sh <work_dir>
# Needs torch, transformers and peft (uv fetches them) and both models in the Hugging Face cache.
set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$1"; out=$(cd "$1" && pwd)/raw.jsonl
run() {
  uv run -q ${UV_ARGS:-} --no-project --python 3.13 --with torch --with transformers --with peft \
    python -W ignore "$here/train.py" --out "$out" "$@"
}
smol="--model HuggingFaceTB/SmolLM2-135M-Instruct --tag smol"
qwen="--model Qwen/Qwen2.5-0.5B-Instruct --tag qwen --lora 16 --micro 1"
run $smol --loss all,answer,0.1 --seeds 1,2,3                    # first comparison, lr 1e-4
run $smol --loss all,answer --lr 3e-5 --seeds 1,2,3              # the order flips here
run $smol --loss noeos --seeds 1                                 # the mask that forgets <eos>
run $smol --loss all,answer --lr 1e-5,3e-4 --seeds 1,2,3         # so give each loss its best rate
run $smol --loss all,answer --lr 1e-3 --seeds 1,2,3              # the best rate must not sit at the edge
run $qwen --loss all,answer --lr 1e-4,3e-4 --seeds 1,2,3         # a larger model, LoRA, two rates
