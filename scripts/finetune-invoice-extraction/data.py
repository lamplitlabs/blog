#!/usr/bin/env python3
"""Training and test data for fine-tuning SmolLM2-135M on invoice extraction.

Three sets, all synthetic and seeded:

  test_in     the 60 e-mails of the schema-extraction post (measure.make_emails, seed 20261205),
              unchanged, so the numbers compare with that post
  train       N e-mails from the same generator with other seeds (same 20 vendors, same sentence
              templates, new invoice numbers, amounts, dates and PO numbers); an e-mail whose text
              also appears in test_in is dropped
  varied      the same N e-mails, but each with a made-up vendor name (syllables + trade + legal
              form) and one of four invoice-number shapes swapped in; none is a test_shift vendor
  test_shift  60 e-mails from a second generator the model never sees in training: 20 other
              vendors, other sentence templates ("Invoice no.", "Gross amount", "To be paid by",
              key: value blocks), a new date format ("March 14, 2026") and euros written out.
              Same six fields, same PO format.

The fine-tuned model is trained on plain text, one example per block:

    E-mail:
    <e-mail text>
    JSON: {"vendor": ..., "invoice_number": ..., "total": ..., "currency": ..., "due_date": ..., "po_number": ...}

with a blank line between examples. llama-finetune tokenizes the training file without parsing
special tokens, so a chat template in the file would be learned as literal text; the plain format
is what measure.py sends to /completion at test time.

    python3 scripts/finetune-invoice-extraction/data.py --out .tmp/ftinv --sizes 100,400,1600
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "enterprise-ai-structured-extraction"))
import measure as m  # noqa: E402

TRAIN_SEED = 7_000_000  # make_emails is called with SEED = TRAIN_SEED + k for k = 0, 1, ...
SHIFT_SEED = 20261207

SHIFT_VENDORS = ["Datum Corporation", "Fourth Coffee Ltd", "Nod Publishers", "Southridge Video AG",
                 "Wingtip Toys GmbH", "Consolidated Messenger", "City Power & Light", "Best For You Organics",
                 "Lamna Healthcare Company", "Liberty's Delightful Sinful Bakery", "Munson's Pickles and Preserves",
                 "Fincher Architects", "First Up Consultants", "Hexagon Freight S.p.A.", "Kestrel Marine A/S",
                 "Orbital Paints BV", "Quarry Lane Stone Ltd", "Rivermark Analytics", "Sable Print House",
                 "Tidewater Cold Storage Inc."]
SHIFT_ITEMS = ["pallet racking inspection", "data migration workshop", "48 safety helmets", "December cleaning",
               "warehouse lease (January)", "label printer service", "SAP basis support", "trade fair stand"]


def prompt(text: str) -> str:
    return f"E-mail:\n{text}\nJSON:"


def answer(truth: dict) -> str:
    return " " + json.dumps({f: truth[f] for f in m.FIELDS}, ensure_ascii=False)


def make_train(n: int, exclude: set[str]) -> list[dict]:
    out, k = [], 0
    while len(out) < n:
        m.SEED = TRAIN_SEED + k
        for e in m.make_emails(60):
            if e["text"] not in exclude and len(out) < n:
                out.append(e)
        k += 1
    m.SEED = 20261205
    return out


VARIED_SEED = 20261208
_SYL = ["Ar", "Bel", "Cor", "Dun", "El", "Fal", "Gar", "Hol", "Ix", "Jor", "Kel", "Lun", "Mar", "Nor", "Os",
        "Pel", "Quin", "Ros", "Sel", "Tor", "Ul", "Ver", "Wes", "Yar", "Zen"]
_END = ["a", "ex", "ion", "is", "o", "um", "on", "ia", "ar", "ent"]
_KIND = ["Logistics", "Systems", "Foods", "Partners", "Engineering", "Media", "Supplies", "Labs", "Freight",
         "Consulting", "Print", "Energy", "Textiles", "Robotics", "Clinic"]
_FORM = ["GmbH", "Ltd", "B.V.", "AB", "Inc.", "S.A.", "A/S", "Oy", "LLC", "", "", ""]


def varied_vendor(rng) -> str:
    name = rng.choice(_SYL) + rng.choice(_END)
    if rng.random() < 0.4:
        name += " " + rng.choice(_SYL) + rng.choice(_END)
    return " ".join(p for p in (name, rng.choice(_KIND), rng.choice(_FORM)) if p)


def varied_invoice(rng, vendor: str) -> str:
    words = re.findall(r"[A-Z][a-z]+", vendor)
    return rng.choice([f"{''.join(w[0] for w in words[:2]).upper()}-{rng.randint(1000, 99999)}",
                       f"{rng.randint(2024, 2026)}-{rng.randint(100, 99999):05d}",
                       f"INV{rng.randint(100000, 9999999)}", f"{rng.choice('ABCDEFGHJK')}{rng.randint(10, 99)}/{rng.randint(100, 9999)}"])


def make_train_varied(n: int, exclude: set[str]) -> list[dict]:
    """Same sentence templates as make_emails, but a new made-up vendor and invoice-number format per
    e-mail: the model cannot learn a closed list of 20 names or one 'XX-12345' shape."""
    rng = random.Random(VARIED_SEED)
    out = []
    for e in make_train(n, exclude):
        old_v, old_inv = e["truth"]["vendor"], e["truth"]["invoice_number"]
        v = varied_vendor(rng)
        while v in SHIFT_VENDORS or v in m.VENDORS:
            v = varied_vendor(rng)
        inv = varied_invoice(rng, v)
        text = e["text"].replace(old_inv, inv).replace(old_v, v)
        out.append({**e, "text": text, "truth": {**e["truth"], "vendor": v, "invoice_number": inv}})
    return out


def make_shift(n: int) -> list[dict]:
    rng = random.Random(SHIFT_SEED)
    out = []
    for i in range(n):
        vendor = SHIFT_VENDORS[i % len(SHIFT_VENDORS)]
        words = re.findall(r"[A-Z][a-z]+", vendor)
        inv = rng.choice([f"{rng.randint(2025, 2026)}/{rng.randint(1000, 9999)}",
                          f"{''.join(w[0] for w in words[:3]).upper()}{rng.randint(10000, 999999)}",
                          f"R-{rng.randint(100, 999)}-{rng.randint(10, 99)}"])
        cur = rng.choice(list(m.CUR))
        sub = round(rng.uniform(80, 48000), 2)
        has_vat = rng.random() < 0.5
        vat = round(sub * rng.choice([0.19, 0.21, 0.25]), 2) if has_vat else 0.0
        total = round(sub + vat, 2)
        due_kind = rng.choices(["date", "net", "none"], [0.6, 0.2, 0.2])[0]
        y, mo, d = 2026, rng.randint(1, 12), rng.randint(1, 28)
        due = f"{y}-{mo:02d}-{d:02d}" if due_kind == "date" else None
        po = f"PO-{rng.randint(100000, 999999)}" if rng.random() < 0.55 else None
        item = rng.choice(SHIFT_ITEMS)

        def money(x):
            if cur == "EUR" and rng.random() < 0.3:
                return f"{m.fmt_amount(x, 'eu')} euros"
            return m.fmt_money(x, cur, rng)

        def date():
            return rng.choice([f"{m.MONTHS[mo - 1]} {d}, {y}", f"{d}. {m.MONTHS[mo - 1]} {y}", f"{y}-{mo:02d}-{d:02d}"])

        if rng.random() < 0.5:  # key: value block
            lines = [rng.choice(["Dear Sir or Madam,", "To accounts payable,", "Hello,"]),
                     f"our invoice for {item} is attached. Summary:", f"Supplier: {vendor}", f"Invoice no.: {inv}"]
            if has_vat:
                lines += [f"Net amount: {money(sub)}", f"Tax: {money(vat)}", f"Gross amount: {money(total)}"]
            else:
                lines.append(f"Amount payable: {money(total)} (VAT exempt)")
            if due_kind == "date":
                lines.append(f"To be paid by: {date()}")
            elif due_kind == "net":
                lines.append(rng.choice(["Terms: 30 days net", "Payment within 10 days of receipt"]))
            if po:
                lines.append(rng.choice([f"Purchase order: {po}", f"Order ref.: {po}"]))
            lines.append(rng.choice(["Regards,", "Sincerely,"]) + f" {vendor} accounts team")
        else:  # running prose, different order from the training template
            lines = [rng.choice(["Hi there,", "Dear colleagues,", "Hello finance,"])]
            if po:
                lines.append(rng.choice([f"Regarding your purchase order {po}:", f"With reference to {po},"]))
            lines.append(f"{vendor} has issued invoice no. {inv} for {item}.")
            if has_vat:
                lines.append(f"The total including VAT comes to {money(total)} (net {money(sub)}).")
            else:
                lines.append(f"The invoice amount is {money(total)}; VAT is not charged.")
            if due_kind == "date":
                lines.append(f"Kindly settle it by {date()}.")
            elif due_kind == "net":
                lines.append("Our usual terms of 30 days apply.")
            else:
                lines.append("Thank you for your prompt payment.")
            lines.append(f"Best wishes, {vendor}")
        out.append({"id": i, "text": "\n".join(lines),
                    "truth": {"vendor": vendor, "invoice_number": inv, "total": total, "currency": cur,
                              "due_date": due, "po_number": po},
                    "due_kind": due_kind, "has_vat": has_vat})
    return out


def sets(n_train: int) -> dict:
    test_in = m.make_emails(m.N_EMAILS)
    return {"test_in": test_in, "test_shift": make_shift(60),
            "train": make_train(n_train, {e["text"] for e in test_in})}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--sizes", default="100,400,1600")
    a = ap.parse_args()
    sizes = [int(s) for s in a.sizes.split(",")]
    os.makedirs(a.out, exist_ok=True)
    s = sets(max(sizes))
    s["varied"] = make_train_varied(max(sizes), {e["text"] for e in s["test_in"]})
    for kind, name in (("train", "train_{n}.txt"), ("varied", "train_varied_{n}.txt")):
        for n in sizes:
            rows = s[kind][:n]
            fn = name.format(n=n)
            with open(os.path.join(a.out, fn), "w", encoding="utf-8") as f:
                f.write("".join(prompt(e["text"]) + answer(e["truth"]) + "\n\n" for e in rows))
            print(f"{fn}: {n} examples, {sum(len(prompt(e['text']) + answer(e['truth'])) for e in rows)} chars, "
                  f"{len({e['truth']['vendor'] for e in rows})} distinct vendors")
    with open(os.path.join(a.out, "sets.json"), "w") as f:
        json.dump({"test_in": s["test_in"], "test_shift": s["test_shift"], "n_train": max(sizes)}, f)
    overlap = {e["text"] for e in s["train"]} & {e["text"] for e in s["test_in"]}
    inv_overlap = {e["truth"]["invoice_number"] for e in s["train"]} & {e["truth"]["invoice_number"] for e in s["test_in"]}
    print(f"text overlap train/test_in: {len(overlap)}; invoice-number overlap: {len(inv_overlap)}")


if __name__ == "__main__":
    main()
