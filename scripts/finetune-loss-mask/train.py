#!/usr/bin/env python3
"""Fine-tune a small causal LM on invoice extraction with the loss on every token or on the answer only.

The data is the invoice post's (scripts/finetune-invoice-extraction/data.py): training e-mails from
20 vendors, test_in (60 e-mails, same vendors) and test_shift (60 e-mails from vendors and templates
that training never shows). One example is

    E-mail:\\n<text>\\nJSON: {"vendor": ..., ...}<eos>

--loss all     labels = every token of the example (what you get from labels = input_ids)
--loss answer  labels = the answer and <eos>; the prompt tokens are -100
--loss 0.1     every token counts, prompt tokens with weight 0.1 ("prompt loss weight")
--loss noeos   the answer without <eos>: the off-by-one mask that never teaches the model to stop

Everything else (examples, order, learning rate, steps) is the same for one seed. After each epoch the
script scores greedy answers for both test sets with the schema post's field_ok, and measures the
held-out loss of prompt tokens and of answer tokens separately. No checkpoint is written.

    uv run --no-project --python 3.13 --with torch --with transformers --with peft python \\
        scripts/finetune-loss-mask/train.py --model HuggingFaceTB/SmolLM2-135M-Instruct --tag smol \\
        --loss all,answer --lr 1e-4 --n 400 --epochs 3 --seeds 1,2,3 --out .tmp/mask/raw.jsonl

A finished run (same tag, loss, lr, n, data, seed) is skipped, so a killed sweep can be started again.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import sys
import time

import torch
import torch.nn.functional as F
from transformers import AutoModelForCausalLM, AutoTokenizer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "finetune-invoice-extraction"))
import data as d  # noqa: E402

m = d.m
DEV = "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
MAX_NEW = 200


def encode(tok, e):
    """Tokenize the whole example once and find the answer by character offset, so that a token
    that would straddle the boundary cannot shift the mask."""
    p, a = d.prompt(e["text"]), d.answer(e["truth"])
    enc = tok(p + a, return_offsets_mapping=True, add_special_tokens=False)
    start = next(i for i, (s, _) in enumerate(enc["offset_mapping"]) if s >= len(p))
    return enc["input_ids"] + [tok.eos_token_id], start


def collate(rows, pad):
    n = -(-max(len(ids) for ids, _ in rows) // 32) * 32     # few distinct shapes: MPS caches buffers per shape
    ids = torch.full((len(rows), n), pad)
    att = torch.zeros((len(rows), n), dtype=torch.long)
    is_ans = torch.zeros((len(rows), n), dtype=torch.bool)
    is_eos = torch.zeros((len(rows), n), dtype=torch.bool)
    for i, (x, s) in enumerate(rows):
        ids[i, :len(x)] = torch.tensor(x)
        att[i, :len(x)] = 1
        is_ans[i, s:len(x)] = True
        is_eos[i, len(x) - 1] = True
    return ids.to(DEV), att.to(DEV), is_ans.to(DEV), is_eos.to(DEV)


def free():
    if DEV == "mps":
        torch.mps.empty_cache()


def token_loss(model, ids, att):
    logits = model(input_ids=ids, attention_mask=att).logits[:, :-1].float()
    return F.cross_entropy(logits.reshape(-1, logits.size(-1)), ids[:, 1:].reshape(-1),
                           reduction="none").view(ids.size(0), -1)


def weights(mode, att, is_ans, is_eos):
    att, a, e = att[:, 1:].float(), is_ans[:, 1:], is_eos[:, 1:]
    if mode == "all":
        return att
    if mode == "answer":
        return att * a
    if mode == "noeos":
        return att * (a & ~e)
    return att * torch.where(a, 1.0, float(mode))


@torch.no_grad()
def heldout(model, rows, pad, bs):
    s = {"prompt": [0.0, 0], "answer": [0.0, 0]}
    for i in range(0, len(rows), bs):
        ids, att, a, _ = collate(rows[i:i + bs], pad)
        L = token_loss(model, ids, att)
        for k, w in (("answer", att[:, 1:] * a[:, 1:]), ("prompt", att[:, 1:] * ~a[:, 1:])):
            s[k][0] += (L * w).sum().item()
            s[k][1] += int(w.sum().item())
        del L
        free()
    return {k: round(v / n, 4) for k, (v, n) in s.items()}


@torch.no_grad()
def answers(model, tok, emails, bs=20):
    out = []
    order = sorted(range(len(emails)), key=lambda i: len(emails[i]["text"]))
    tok.padding_side = "left"
    for i in range(0, len(order), bs):
        idx = order[i:i + bs]
        enc = tok([d.prompt(emails[j]["text"]) for j in idx], return_tensors="pt", padding=True,
                  pad_to_multiple_of=32, add_special_tokens=False).to(DEV)
        g = model.generate(**enc, max_new_tokens=MAX_NEW, do_sample=False, temperature=None, top_p=None, top_k=None,
                           repetition_penalty=1.0, eos_token_id=tok.eos_token_id, pad_token_id=tok.pad_token_id)
        for j, row in zip(idx, g[:, enc["input_ids"].size(1):].tolist()):
            stopped = tok.eos_token_id in row
            row = row[:row.index(tok.eos_token_id)] if stopped else row
            out.append((j, tok.decode(row, skip_special_tokens=True), stopped, len(row)))
        free()
    return [x[1:] for x in sorted(out)]


def score(emails, got):
    rows = []
    for e, (text, stopped, n) in zip(emails, got):
        try:
            obj = json.loads(text)          # strict: the whole answer must be the object
        except ValueError:
            obj = None
        first = obj
        if obj is None:                     # lenient: the first object, whatever follows it
            try:
                first, _ = json.JSONDecoder().raw_decode(text.lstrip())
            except ValueError:
                first = None
        obj, first = (x if isinstance(x, dict) else None for x in (obj, first))
        f = {k: first is not None and m.field_ok(k, first.get(k), e["truth"][k]) for k in m.FIELDS}
        v = first.get("vendor") if first else None
        rows.append({"id": e["id"], "text": text[:600], "stopped": stopped, "tokens": n, "json": obj is not None,
                     "json_first": first is not None, "fields": f, "all_ok": all(f.values()),
                     "all_ok_strict": obj is not None and all(f.values()),
                     "train_vendor": v in m.VENDORS and v != e["truth"]["vendor"]})
    return rows


def train(a, tok, mode, lr, seed, ex, tests):
    torch.manual_seed(seed)
    model = AutoModelForCausalLM.from_pretrained(a.model, dtype=torch.float32).to(DEV)
    if a.lora:
        from peft import LoraConfig, get_peft_model
        model = get_peft_model(model, LoraConfig(r=a.lora, lora_alpha=2 * a.lora, lora_dropout=0.0, task_type="CAUSAL_LM",
                                                 target_modules=["q_proj", "k_proj", "v_proj", "o_proj",
                                                                 "gate_proj", "up_proj", "down_proj"]))
    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(params, lr=lr, weight_decay=0.0)
    steps = a.epochs * math.ceil(len(ex) / a.bs)
    warm = max(1, steps // 20)
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min((s + 1) / warm, (steps - s) / max(1, steps - warm)))
    pad, rng, epochs, curve = tok.pad_token_id, random.Random(seed), [], []
    held = {k: [encode(tok, e) for e in v] for k, v in tests.items()}
    t_train = 0.0

    def evaluate(ep):
        model.eval()
        free()
        r = {"epoch": ep, "loss": {k: heldout(model, v, pad, a.micro) for k, v in held.items()}, "sets": {}}
        for k, v in tests.items():
            r["sets"][k] = score(v, answers(model, tok, v))
        epochs.append(r)
        c = {k: sum(x["all_ok"] for x in v) for k, v in r["sets"].items()}
        f = {k: sum(sum(x["fields"].values()) for x in v) for k, v in r["sets"].items()}
        ven = sum(x["fields"]["vendor"] for x in r["sets"]["test_shift"])
        print(f"{a.tag:6s} loss={mode:6s} lr={lr:g} n={a.n} {a.data} seed={seed} ep={ep}  all six right: "
              f"same vendors {c['test_in']:2d}/60, new vendors {c['test_shift']:2d}/60 | fields {f['test_in']:3d}, "
              f"{f['test_shift']:3d} of 360 | new vendors copied {ven:2d}/60 | held-out loss, new vendors: "
              f"prompt {r['loss']['test_shift']['prompt']:.2f} answer {r['loss']['test_shift']['answer']:.3f} "
              f"| train {t_train:.0f}s", flush=True)

    if a.base:
        evaluate(0)
    for ep in range(1, a.epochs + 1):
        model.train()
        order = list(range(len(ex)))
        rng.shuffle(order)
        t0 = time.time()
        for i in range(0, len(order), a.bs):
            batch = [ex[j] for j in order[i:i + a.bs]]
            parts = [collate(batch[k:k + a.micro], pad) for k in range(0, len(batch), a.micro)]
            ws = [weights(mode, att, is_ans, is_eos) for _, att, is_ans, is_eos in parts]
            total = sum(w.sum() for w in ws)        # one mean over the whole batch, whatever the micro-batch size
            sums = torch.zeros(5, device=DEV)       # weighted loss, prompt loss and count, answer loss and count
            for (ids, att, is_ans, _), w in zip(parts, ws):
                L = token_loss(model, ids, att)
                loss = (L * w).sum() / total
                loss.backward()
                with torch.no_grad():
                    aw, pw = att[:, 1:] * is_ans[:, 1:], att[:, 1:] * ~is_ans[:, 1:]
                    sums += torch.stack([loss, (L * pw).sum(), pw.sum(), (L * aw).sum(), aw.sum()])
                del L, loss
                if DEV == "mps":
                    torch.mps.synchronize()     # queued work keeps its buffers alive: wait before the next part
            gn = torch.nn.utils.clip_grad_norm_(params, 1.0)
            opt.step()
            sched.step()
            opt.zero_grad(set_to_none=True)
            if len(curve) % 5 == 0:
                lo, ps, pn, as_, an = sums.tolist()
                curve.append([round(lo, 4), round(ps / pn, 4), round(as_ / an, 4), round(float(gn), 3)])
            else:
                curve.append(None)
            free()
            if a.verbose and len(curve) % 10 == 0:
                mem = torch.mps.driver_allocated_memory() / 2**30 if DEV == "mps" else 0
                print(f"  step {len(curve)}/{steps} {(time.time() - t0):.0f}s into epoch {ep}, driver memory {mem:.1f} GiB", flush=True)
        t_train += time.time() - t0
        evaluate(ep)
    del model, opt
    free()
    return {"epochs": epochs, "curve": [c for c in curve if c], "train_seconds": round(t_train, 1), "steps": steps}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True)
    ap.add_argument("--tag", required=True)
    ap.add_argument("--loss", default="all,answer")
    ap.add_argument("--lr", default="1e-4")
    ap.add_argument("--n", type=int, default=400)
    ap.add_argument("--data", choices=["fixed", "varied"], default="fixed")
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--bs", type=int, default=8)
    ap.add_argument("--micro", type=int, default=2, help="examples per backward pass; changes memory, not the gradient")
    ap.add_argument("--seeds", default="1")
    ap.add_argument("--lora", type=int, default=0, help="LoRA rank; 0 = train every weight")
    ap.add_argument("--base", action="store_true", help="also score the untrained model")
    ap.add_argument("--verbose", action="store_true", help="print step times and GPU memory")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if DEV == "mps":
        torch.mps.set_per_process_memory_fraction(0.45)     # fail rather than push the machine into swap
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    done = set()
    if os.path.exists(a.out):
        done = {tuple(r["key"]) for r in map(json.loads, open(a.out))}
    tok = AutoTokenizer.from_pretrained(a.model)
    if tok.pad_token_id is None:
        tok.pad_token = tok.eos_token
    test_in = m.make_emails(60)
    exclude = {e["text"] for e in test_in}
    emails = (d.make_train if a.data == "fixed" else d.make_train_varied)(a.n, exclude)
    ex = [encode(tok, e) for e in emails]
    tests = {"test_in": test_in, "test_shift": d.make_shift(60)}
    np_, na = sum(s for _, s in ex), sum(len(x) - s for x, s in ex)
    print(f"{a.tag}: {len(ex)} examples, {np_} prompt tokens + {na} answer tokens ({na / (np_ + na):.1%} answer), "
          f"device {DEV}, torch {torch.__version__}", flush=True)
    for seed in a.seeds.split(","):
        for lr in a.lr.split(","):
            for mode in a.loss.split(","):
                key = [a.tag, mode, lr, a.n, a.data, int(seed), a.epochs, a.lora]
                if tuple(key) in done:
                    continue
                r = train(a, tok, mode, float(lr), int(seed), ex, tests)
                r.update(key=key, tokens={"prompt": np_, "answer": na}, bs=a.bs, model=a.model, torch=torch.__version__)
                with open(a.out, "a") as f:
                    f.write(json.dumps(r) + "\n")


if __name__ == "__main__":
    main()
