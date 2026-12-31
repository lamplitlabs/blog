#!/usr/bin/env python3
"""Condense raw.jsonl of train.py into scripts/data/finetune-loss-mask.json and print the tables.

    python3 scripts/finetune-loss-mask/summarise.py .tmp/mask/raw.jsonl

Paired test: both loss modes of one seed answer the same 60 e-mails, so an exact two-sided McNemar
test is made per seed on the e-mails where exactly one of the two was right.
"""
import json
import os
import sys
from math import comb

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "data", "finetune-loss-mask.json")
FIELDS = ["vendor", "invoice_number", "total", "currency", "due_date", "po_number"]
KEY = ["tag", "loss", "lr", "n", "data", "seed", "epochs", "lora"]


def counts(rows):
    return {"all_ok": sum(r["all_ok"] for r in rows), "all_ok_strict": sum(r["all_ok_strict"] for r in rows),
            "json": sum(r["json"] for r in rows), "stopped": sum(r["stopped"] for r in rows),
            "train_vendor": sum(r["train_vendor"] for r in rows),
            "tokens": sum(r["tokens"] for r in rows),
            "fields": {f: sum(r["fields"][f] for r in rows) for f in FIELDS}}


def mcnemar(b, c):
    n = b + c
    return 1.0 if n == 0 else min(1.0, 2 * sum(comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n)


def main():
    raw = [json.loads(x) for x in open(sys.argv[1])]
    runs = []
    for r in raw:
        k = dict(zip(KEY, r["key"]))
        k["lr"] = f"{float(k['lr']):g}"
        runs.append({**k, "model": r["model"], "torch": r["torch"], "steps": r["steps"], "tokens": r["tokens"],
                     "curve": r["curve"],
                     "epochs_scored": [{"epoch": e["epoch"], "heldout_loss": e["loss"],
                                        "sets": {s: counts(v) for s, v in e["sets"].items()}} for e in r["epochs"]],
                     "ok_ids": {s: [x["id"] for x in v if x["all_ok"]] for s, v in r["epochs"][-1]["sets"].items()}})
    groups = {}
    for r in runs:
        groups.setdefault((r["tag"], r["lr"], r["n"], r["data"]), {}).setdefault(r["loss"], []).append(r)
    print(f"{'model':5s} {'lr':>6s} {'n':>4s} {'data':7s} {'loss':7s} {'same vendors':>14s} {'new vendors':>14s}  "
          f"{'fields, new':>16s}  per field, new vendors (sum over seeds)")
    tests = []
    for g, modes in groups.items():
        for mode, rs in modes.items():
            last = [r["epochs_scored"][-1]["sets"] for r in rs]
            tot = [sum(x["test_shift"]["fields"].values()) for x in last]
            print(f"{g[0]:5s} {g[1]:>6s} {g[2]:4d} {g[3]:7s} {mode:7s} "
                  f"{' '.join(str(x['test_in']['all_ok']) for x in last):>14s} "
                  f"{' '.join(str(x['test_shift']['all_ok']) for x in last):>14s}  {' '.join(map(str, tot)):>16s}  "
                  + " ".join(f"{f}={sum(x['test_shift']['fields'][f] for x in last)}" for f in FIELDS)
                  + f" json={sum(x['test_shift']['json'] for x in last)} strict={sum(x['test_shift']['all_ok_strict'] for x in last)}")
        for a in modes.get("all", []):
            for b in modes.get("answer", []):
                if a["seed"] == b["seed"]:
                    A, B = (set(x["ok_ids"]["test_shift"]) for x in (a, b))
                    tests.append({"group": list(g), "seed": a["seed"], "only_all": len(A - B),
                                  "only_answer": len(B - A), "p": round(mcnemar(len(A - B), len(B - A)), 5)})
    for t in tests:
        print(t)
    ex = {}
    for r in raw:                       # a few answers for the picture, from the main comparison, seed 1
        k = dict(zip(KEY, r["key"]))
        if (k["tag"], k["n"], k["data"], k["seed"]) == ("smol", 400, "fixed", 1) and float(k["lr"]) == 1e-4:
            ex[k["loss"]] = [{"id": x["id"], "text": x["text"], "fields": x["fields"], "stopped": x["stopped"]}
                             for x in r["epochs"][-1]["sets"]["test_shift"]]
    json.dump({"runs": runs, "tests": tests, "examples": ex}, open(OUT, "w"), separators=(",", ":"))
    print("wrote", os.path.relpath(OUT), os.path.getsize(OUT), "bytes")


if __name__ == "__main__":
    main()
