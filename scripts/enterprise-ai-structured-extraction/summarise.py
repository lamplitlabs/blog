#!/usr/bin/env python3
"""Summarise the raw run of measure.py into scripts/data/enterprise-ai-structured-extraction.json.

    python3 scripts/enterprise-ai-structured-extraction/summarise.py .tmp/structured-raw.json \
        .tmp/structured-raw-tight.json --timing .tmp/structured-timing.json

Extra raw files (same seed and e-mails, other modes) are merged into the first.

Besides the per-mode counts it applies a "grounding" check offline to every answer: each extracted
value must be traceable to the e-mail text (invoice and PO numbers verbatim, the total in one of the
number formats the e-mail could use, the currency code or symbol, the due date in one of the date
formats). It reports how many wrong fields the check flags and how many right fields it flags by
mistake. The check needs no model call, so it shows what a cheap validator after the schema buys.
"""
from __future__ import annotations

import json
import os
import re
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import measure as m  # noqa: E402

OUT = os.path.join(HERE, "..", "data", "enterprise-ai-structured-extraction.json")


def money_forms(x: float) -> set[str]:
    return {m.fmt_amount(x, s) for s in ("us", "eu", "plain", "space")}


def date_forms(iso: str) -> set[str]:
    y, mo, d = (int(p) for p in iso.split("-"))
    return {f"{y}-{mo:02d}-{d:02d}", f"{d} {m.MONTHS[mo - 1]} {y}", f"{d:02d}.{mo:02d}.{y}",
            f"{m.MONTHS[mo - 1][:3]} {d}, {y}"}


def grounded(field: str, value, text: str) -> bool:
    """True when the value can be traced to the e-mail (null is always allowed here)."""
    if value is None:
        return True
    if field in ("vendor", "invoice_number", "po_number"):
        return isinstance(value, str) and value.strip() != "" and value.strip() in text
    if field == "total":
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            return False
        # the payable amount is the last money figure on the amount line
        line = next((ln for ln in text.splitlines() if ln.startswith(("Subtotal", "Amount"))), "")
        last = line.split("total due")[-1] if "total due" in line else line
        if abs(value - round(value, 2)) > 1e-9:  # 46.11082 is not an amount anyone wrote
            return False
        return any(re.search(r"(?<![\d.,])" + re.escape(f) + r"(?![\d]|[.,]\d)", last)
                   for f in money_forms(float(value)))
    if field == "currency":
        sym = m.CUR.get(value)
        return isinstance(value, str) and (value in text or (sym is not None and sym in text))
    if field == "due_date":
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            return False
        try:
            return any(f in text for f in date_forms(value))
        except (ValueError, IndexError):
            return False
    return True


def main(raw_path: str, *extra: str, timing: str | None = None) -> None:
    d = json.load(open(raw_path))
    for p in extra:
        x = json.load(open(p))
        assert x["seed"] == d["seed"] and x["emails"] == d["emails"] and x["reps"] == d["reps"]
        d["modes"] += [md for md in x["modes"] if md not in d["modes"]]
        d["runs"] += x["runs"]
    emails = {e["id"]: e for e in d["emails"]}
    models = sorted({r["model"] for r in d["runs"]}, key=lambda s: s.startswith("Smol"))
    out = {"setup": {"seed": d["seed"], "n_emails": d["n_emails"], "reps": d["reps"], "modes": d["modes"],
                     "models": models, "llama_server": d["llama_server"], "system": d["system"],
                     "max_tokens": m.MAX_TOKENS, "host": "Apple M2 Pro, Metal, llama-server -np 1 -c 4096",
                     "truth": {"due_null": sum(e["truth"]["due_date"] is None for e in d["emails"]),
                               "due_net_terms": sum(e["due_kind"] == "net" for e in d["emails"]),
                               "po_null": sum(e["truth"]["po_number"] is None for e in d["emails"]),
                               "with_vat": sum(e["has_vat"] for e in d["emails"])}},
           "results": [], "examples": {}}
    for model in models:
        for mode in d["modes"]:
            reps = [[r for r in d["runs"] if r["model"] == model and r["mode"] == mode and r["rep"] == k]
                    for k in range(d["reps"])]
            identical = all([r["answer"] for r in reps[k]] == [r["answer"] for r in reps[0]] for k in range(len(reps)))
            rs = reps[0]
            n = len(rs)
            fields = {f: sum(r["fields"][f] for r in rs) for f in m.FIELDS}
            wrong_flag = right_flag = wrong_total = right_total = 0
            clean_all_ok = clean = 0
            for r in rs:
                obj = r["obj"]
                if obj is None:
                    continue
                text = emails[r["email"]]["text"]
                flags = {f: not grounded(f, obj.get(f), text) for f in m.FIELDS}
                for f in m.FIELDS:
                    if r["fields"][f]:
                        right_total += 1
                        right_flag += flags[f]
                    else:
                        wrong_total += 1
                        wrong_flag += flags[f]
                if r["contract_ok"] and not any(flags.values()):
                    clean += 1
                    clean_all_ok += r["all_ok"]
            res = {
                "model": model, "mode": mode, "n": n, "reps_identical": identical,
                "strict_json": sum(r["strict_json"] for r in rs),
                "parsed": sum(r["parsed"] for r in rs),
                "contract_ok": sum(r["contract_ok"] for r in rs),
                "all_ok": sum(r["all_ok"] for r in rs),
                "fields": fields,
                "invented_due": sum(r["invented"]["due_date"] for r in rs),
                "invented_po": sum(r["invented"]["po_number"] for r in rs),
                "hit_max_tokens": sum("length" in r["finish"] for r in rs),
                "calls": sum(r["calls"] for r in rs),
                "completion_tokens": sum(r["completion_tokens"] for r in rs),
                "prompt_tokens": sum(r["prompt_tokens"] for r in rs),
                "contract_errors": sorted({(r["contract_err"] or "").split(":")[0] for r in rs if r["contract_err"]}),
                "grounding": {"wrong_fields": wrong_total, "wrong_flagged": wrong_flag,
                              "right_fields": right_total, "right_flagged": right_flag,
                              "passed_answers": clean, "passed_and_all_correct": clean_all_ok},
                "wall_ms_median_per_rep": [round(statistics.median(r["wall_ms"] for r in rep), 1) for rep in reps],
                "ms_per_completion_token_median_per_rep": [
                    round(statistics.median(r["predicted_ms"] / max(r["completion_tokens"], 1) for r in rep), 2)
                    for rep in reps],
            }
            out["results"].append(res)
            key = f"{model.split('-')[0]}|{mode}"
            out["examples"][key] = {str(r["email"]): r["answer"] for r in rs if r["email"] in (0, 1, 3, 9, 13)}
    for e in d["emails"]:
        if e["id"] in (0, 1, 3, 9, 13):
            out.setdefault("example_emails", {})[str(e["id"])] = {"text": e["text"], "truth": e["truth"]}
    if timing:
        t = json.load(open(timing))
        out["timing"] = {"model": t["model"], "rounds": t["rounds"], "summary": t["summary"],
                         "note": "interleaved: each e-mail sent through the three modes back to back in shuffled order"}
    # the answers flagged by the grounding check would go to a person; count what that queue holds
    for r in out["results"]:
        g = r["grounding"]
        g["review_queue"] = r["n"] - g["passed_answers"]
        g["accepted_wrong"] = g["passed_answers"] - g["passed_and_all_correct"]
    json.dump(out, open(OUT, "w"), indent=1, ensure_ascii=False)
    print("wrote", os.path.relpath(OUT))
    for r in out["results"]:
        g = r["grounding"]
        print(f'{r["model"][:10]:10s} {r["mode"]:14s} json {r["strict_json"]:2d} contract {r["contract_ok"]:2d} '
              f'all {r["all_ok"]:2d} inv-due {r["invented_due"]:2d} inv-po {r["invented_po"]:2d} '
              f'ground wrong {g["wrong_flagged"]}/{g["wrong_fields"]} right {g["right_flagged"]}/{g["right_fields"]} '
              f'pass {g["passed_answers"]} ({g["passed_and_all_correct"]} correct) '
              f'tok {r["completion_tokens"]} wall {r["wall_ms_median_per_rep"]} ms/tok {r["ms_per_completion_token_median_per_rep"]} '
              f'same {r["reps_identical"]}')


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("raw", nargs="+")
    ap.add_argument("--timing")
    a = ap.parse_args()
    main(*a.raw, timing=a.timing)
