#!/usr/bin/env python3
"""Print what a fine-tuning job really trains on: the token count, and the text on both sides of the mask.

    uv run --no-project --python 3.13 --with torch --with transformers python \\
        scripts/finetune-loss-mask/check_labels.py --model HuggingFaceTB/SmolLM2-135M-Instruct

The last block is not from train.py: it is what the stock Transformers collator makes of the same
example. report() takes any (input_ids, labels) pair with the usual -100 convention.
"""
import argparse
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def report(tok, input_ids, labels):
    kept = [i for i, y in enumerate(labels) if y != -100]
    stops = labels[-1] == tok.eos_token_id
    if not kept:
        return "trains on 0 tokens: every label is -100"
    first, last = kept[0], kept[-1]
    out = [f"trains on {len(kept)} of {len(labels)} tokens ({len(kept) / len(labels):.0%})",
           f"  last text before the loss: {tok.decode(input_ids[:first])[-28:]!r}",
           f"  first text in the loss:    {tok.decode(input_ids[first:first + 8])!r}",
           f"  last token in the loss:    {tok.decode([input_ids[last]])!r}",
           f"  learns to stop:            {'yes' if stops else 'NO, the end token is not in the loss'}"]
    if len(kept) != last - first + 1:
        out.append(f"  gaps: {last - first + 1 - len(kept)} masked tokens inside the trained span")
    return "\n".join(out)


def main():
    from transformers import AutoTokenizer, DataCollatorForLanguageModeling
    import train as t
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--pad-token", help="pad with this token instead of the tokenizer's own")
    a = ap.parse_args()
    tok = AutoTokenizer.from_pretrained(a.model)
    if a.pad_token:
        tok.pad_token = a.pad_token
    ids, start = t.encode(tok, t.d.make_train(1, set())[0])
    labels = {"all": list(ids), "answer": [-100] * start + ids[start:],
              "noeos": [-100] * start + ids[start:-1] + [-100]}
    for mode, y in labels.items():
        print(f"--loss {mode}: {report(tok, ids, y)}\n")
    row = DataCollatorForLanguageModeling(tok, mlm=False)([{"input_ids": ids}])
    print(f"DataCollatorForLanguageModeling (pad token {tok.pad_token!r}, end token {tok.eos_token!r}):\n"
          f"  {report(tok, row['input_ids'][0].tolist(), row['labels'][0].tolist())}")


if __name__ == "__main__":
    main()
