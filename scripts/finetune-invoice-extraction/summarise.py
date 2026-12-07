#!/usr/bin/env python3
"""Summarise run_sweep.sh's raw.json and train logs into scripts/data/finetune-invoice-extraction.json.

    python3 scripts/finetune-invoice-extraction/summarise.py .tmp/ftinv [extra raw.json ...]

Extra raw files (bench.py runs of other models on the same sets.json, e.g. Qwen2.5-0.5B with the
schema) are merged into <work>/raw.json's runs.

Per (model tag, condition, test set): schema-valid answers, answers with all six fields right,
right fields per field, invented due dates / PO numbers (truth null, answer not), median wall
time and completion tokens. Per checkpoint: train seconds and the last train/val loss and token
accuracy llama-finetune printed. Also keeps a few answers verbatim for the post.
"""
from __future__ import annotations

import json
import os
import re
import statistics
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "enterprise-ai-structured-extraction"))
sys.path.insert(1, HERE)
import measure as m  # noqa: E402
import data as dmod  # noqa: E402

OUT = os.path.join(HERE, "..", "data", "finetune-invoice-extraction.json")


def train_log(work, tag):
    p = os.path.join(work, "logs", f"{tag}.train.log")
    if not os.path.exists(p):
        return None
    txt = open(p, errors="replace").read()
    tr = re.findall(r"train: \[[^\]]*\] data=(\d+)/(\d+) loss=([\d.]+)±[\d.na]+ acc=([\d.]+)", txt)
    va = re.findall(r"val: +\[[^\]]*\] data=(\d+)/(\d+) loss=([\d.]+)±[\d.na]+ acc=([\d.]+)", txt)
    secs = open(os.path.join(work, "logs", f"{tag}.train_seconds")).read().strip()
    return {"train_seconds": int(secs), "train_chunks": int(tr[-1][1]),
            "train_loss": float(tr[-1][2]), "train_acc": float(tr[-1][3]),
            "val_loss": float(va[-1][2]) if va else None, "val_acc": float(va[-1][3]) if va else None}


def main():
    work = sys.argv[1]
    raw = json.load(open(os.path.join(work, "raw.json")))
    for extra in sys.argv[2:]:
        raw["runs"] += json.load(open(extra))["runs"]
    sets = json.load(open(os.path.join(work, "sets.json")))
    results = []
    for run in raw["runs"]:
        rows = run["rows"]
        truth = {e["id"]: e["truth"] for e in sets[run["set"]]}
        r = {"tag": run["tag"], "cond": run["cond"], "set": run["set"], "n": len(rows),
             "strict_json": sum(x["strict_json"] for x in rows),
             "contract_ok": sum(x["contract_ok"] for x in rows),
             "all_ok": sum(x["all_ok"] for x in rows),
             "fields": {f: sum(x["fields"][f] for x in rows) for f in m.FIELDS},
             "invented_due": sum(x["invented"]["due_date"] for x in rows),
             "invented_po": sum(x["invented"]["po_number"] for x in rows),
             # a value given where the truth has one, but wrong (as opposed to null or invented)
             "missed_due": sum(truth[x["email"]]["due_date"] is not None and x["obj"] is not None
                               and x["obj"].get("due_date") is None for x in rows),
             "wall_ms_median": statistics.median(x["wall_ms"] for x in rows),
             "completion_tokens_median": statistics.median(x["completion_tokens"] for x in rows)}
        r["fields_right"] = sum(r["fields"].values())
        m_ = re.match(r"([nv])(\d+)_lr([\d.e-]+)_ep(\d+)", run["tag"])
        if m_:
            r.update(train="fixed" if m_.group(1) == "n" else "varied", n_train=int(m_.group(2)),
                     lr=m_.group(3), epoch=int(m_.group(4)))
        results.append(r)
    tags = sorted({r["tag"] for r in results if "n_train" in r})
    training = {t: train_log(work, t) for t in tags}
    s = {e: sets[e] for e in ("test_in", "test_shift")}
    truth_stats = {k: {"due_null": sum(e["truth"]["due_date"] is None for e in v),
                       "po_null": sum(e["truth"]["po_number"] is None for e in v)} for k, v in s.items()}
    ver = subprocess.run(["llama-finetune", "--version"], capture_output=True, text=True)
    train_chars = {}
    for f in sorted(os.listdir(work)):
        mm = re.match(r"train_((?:varied_)?\d+)\.txt$", f)
        if mm:
            train_chars[mm.group(1)] = os.path.getsize(os.path.join(work, f))
    out = {"setup": {"model": "SmolLM2-135M-Instruct F32 (full fine-tune, llama-finetune)",
                     "llama_server": raw["llama_server"],
                     "llama_finetune": (ver.stdout + ver.stderr).strip().splitlines()[0],
                     "finetune_args": "-c 256 -b 256 -ub 256 -ngl 99 -epochs 1 (per epoch) -s 1, adamw, val-split 0.05",
                     "test_seed": m.SEED, "train_seed": dmod.TRAIN_SEED, "shift_seed": dmod.SHIFT_SEED,
                     "train_bytes": train_chars, "truth": truth_stats,
                     "system": m.SYSTEM, "train_format": dmod.prompt("<e-mail text>") + ' {"vendor": ...}'},
           "results": results, "training": training}
    # verbatim answers for the post: the same three e-mails under the main conditions
    ex = {}
    for run in raw["runs"]:
        for x in run["rows"]:
            if x["email"] in (0, 1, 5, 9):
                ex.setdefault(f"{run['tag']}|{run['cond']}|{run['set']}", {})[str(x["email"])] = x["answer"]
    out["examples"] = ex
    out["example_emails"] = {k: {str(e["id"]): {"text": e["text"], "truth": e["truth"]} for e in v if e["id"] in (0, 1, 5, 9)}
                             for k, v in s.items()}
    json.dump(out, open(OUT, "w"), indent=1, ensure_ascii=False)
    print("wrote", OUT)
    for r in results:
        print(f"{r['tag']:20s} {r['cond']:18s} {r['set']:10s} contract {r['contract_ok']:2d} all {r['all_ok']:2d} "
              f"fields {r['fields_right']:3d} inv-due {r['invented_due']:2d} inv-po {r['invented_po']:2d} "
              f"{r['wall_ms_median']:6.0f} ms {r['completion_tokens_median']:4.0f} tok")
    for t, v in training.items():
        print(t, v)


if __name__ == "__main__":
    main()
