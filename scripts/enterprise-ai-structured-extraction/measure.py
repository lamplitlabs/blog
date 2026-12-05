#!/usr/bin/env python3
"""Does schema-constrained decoding make LLM invoice extraction correct, or only parseable?

The script generates 60 synthetic supplier e-mails from a fixed seed (vendor, invoice number,
total, currency, due date, PO number, with the formats and gaps real AP inboxes have: EU number
formats, currency symbols, subtotal/VAT/total lines, relative terms like "net 30", missing PO
numbers). It starts llama-server once per model and sends every e-mail through six modes:

  prompt         system prompt describes the JSON object; no response_format
  prompt+retry   same, plus one retry turn quoting the validator error when the answer fails
  json_object    response_format {"type": "json_object"} (any JSON object)
  schema_strict  response_format json_schema where every field is required and non-null
  schema_null    same schema, but due_date and po_number may be null
  schema_tight   schema_null plus string bounds: maxLength on vendor and invoice_number, and
                 po_number must match the buyer's own PO format ^PO-[0-9]{6}$

The system prompt is identical in every mode and says "use null when the e-mail does not state a
value". Every answer is checked three ways: does json.loads accept it, does it validate against
the nullable schema (the contract the downstream code relies on), and is each field equal to the
ground truth. On the e-mails whose truth is null, a non-null answer counts as an invented value.

    python3 scripts/enterprise-ai-structured-extraction/qwen2_to_gguf.py <Qwen2.5-0.5B-Instruct snapshot> .tmp/qwen2.5-0.5b-f16.gguf
    python3 scripts/finetune-eval/hf_to_gguf.py <SmolLM2-135M-Instruct snapshot> .tmp/smollm2-135m.gguf
    python3 scripts/enterprise-ai-structured-extraction/measure.py --models .tmp --reps 3 \
        --out .tmp/structured-raw.json | tee .tmp/structured-term.txt
    (the post's run added schema_tight afterwards with --modes schema_tight --out .tmp/structured-raw-tight.json;
    summarise.py merges both files)

Standard library only. Every vendor, number and e-mail is synthetic.
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import random
import re
import statistics
import subprocess
import sys
import time

SEED = 20261205
N_EMAILS = 60

VENDORS = ["Fabrikam Logistics B.V.", "Northwind Traders Ltd", "Adventure Works Cycles", "Tailspin Toys AB",
           "Wide World Importers", "Proseware, Inc.", "Contoso Pharmaceuticals GmbH", "Litware Systems",
           "Margie's Travel", "Coho Winery S.A.", "Alpine Ski House", "Trey Research", "Lucerne Publishing",
           "Graphic Design Institute", "Woodgrove Bank", "Bellows College", "Blue Yonder Airlines",
           "Humongous Insurance", "Relecloud Oy", "VanArsdel, Ltd."]
ITEMS = ["cloud hosting for October", "12 service bikes", "translation of the user manual", "Q4 licence renewal",
         "customs brokerage fee", "consulting days in November", "replacement pallets", "annual support contract",
         "conference catering", "security audit", "freight Rotterdam-Hamburg", "office furniture"]
CUR = {"EUR": "\u20ac", "USD": "$", "GBP": "\u00a3", "SEK": None, "CHF": None}
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]

SYSTEM = ("You extract invoice data from supplier e-mails for an accounts-payable system. Answer with one JSON "
          "object only, with exactly these keys: vendor (company name as written), invoice_number (string), "
          "total (number: the amount payable including tax, no thousands separators), currency (ISO 4217 code "
          "such as EUR or USD), due_date (YYYY-MM-DD), po_number (purchase order number, string). "
          "Use null for due_date or po_number when the e-mail does not state one. Do not guess.")

FIELDS = ["vendor", "invoice_number", "total", "currency", "due_date", "po_number"]


def schema(nullable: bool, tight: bool = False) -> dict:
    date = {"type": "string", "pattern": "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"}
    po = {"type": "string", "pattern": "^PO-[0-9]{6}$"} if tight else {"type": "string"}
    if nullable:
        date = {"anyOf": [date, {"type": "null"}]}
        po = {"anyOf": [po, {"type": "null"}]}
    return {"type": "object",
            "properties": {"vendor": {"type": "string", **({"maxLength": 80} if tight else {})},
                           "invoice_number": {"type": "string", **({"maxLength": 32} if tight else {})},
                           "total": {"type": "number"}, "currency": {"enum": sorted(CUR)},
                           "due_date": date, "po_number": po},
            "required": FIELDS, "additionalProperties": False}


CONTRACT = schema(True)  # what the downstream code accepts


# ---------------------------------------------------------------- synthetic e-mails
def fmt_amount(x: float, style: str) -> str:
    us = f"{x:,.2f}"
    if style == "us":
        return us
    if style == "eu":
        return us.replace(",", "_").replace(".", ",").replace("_", ".")
    if style == "plain":
        return f"{x:.2f}"
    if style == "space":
        return us.replace(",", " ").replace(".", ",")
    raise ValueError(style)


def fmt_money(x: float, cur: str, rng: random.Random) -> str:
    style = rng.choice(["us", "eu", "plain", "space"] if cur in ("EUR", "SEK", "CHF") else ["us", "plain"])
    a = fmt_amount(x, style)
    sym = CUR[cur]
    if sym and rng.random() < 0.5:
        return f"{sym}{a}" if cur != "EUR" or rng.random() < 0.5 else f"{a} {sym}"
    return f"{a} {cur}" if rng.random() < 0.6 else f"{cur} {a}"


def fmt_date(y: int, m: int, d: int, rng: random.Random) -> str:
    return rng.choice([f"{y}-{m:02d}-{d:02d}", f"{d} {MONTHS[m - 1]} {y}", f"{d:02d}.{m:02d}.{y}",
                       f"{MONTHS[m - 1][:3]} {d}, {y}"])


def make_emails(n: int) -> list[dict]:
    rng = random.Random(SEED)
    out = []
    for i in range(n):
        vendor = VENDORS[i % len(VENDORS)]
        prefix = "".join(w[0] for w in re.findall(r"[A-Z][a-z]+", vendor)[:2]).upper() or "INV"
        inv = f"{prefix}-{rng.randint(1000, 99999)}"
        cur = rng.choice(list(CUR))
        sub = round(rng.uniform(80, 48000), 2)
        has_vat = rng.random() < 0.5
        vat = round(sub * 0.19, 2) if has_vat else 0.0
        total = round(sub + vat, 2)
        due_kind = rng.choices(["date", "net", "none"], [0.6, 0.2, 0.2])[0]
        y, m, d = 2026, rng.randint(1, 12), rng.randint(1, 28)
        due = f"{y}-{m:02d}-{d:02d}" if due_kind == "date" else None
        po = f"PO-{rng.randint(100000, 999999)}" if rng.random() < 0.55 else None
        item = rng.choice(ITEMS)
        greet = rng.choice(["Hello AP team,", "Dear customer,", "Hi,", "Good morning,"])
        lines = [greet, f"please find attached invoice {inv} from {vendor} for {item}."]
        if has_vat:
            lines.append(f"Subtotal {fmt_money(sub, cur, rng)}, VAT 19% {fmt_money(vat, cur, rng)}, "
                         f"total due {fmt_money(total, cur, rng)}.")
        else:
            lines.append(f"Amount: {fmt_money(total, cur, rng)} (reverse charge, no VAT).")
        if due_kind == "date":
            lines.append(f"Payment is due on {fmt_date(y, m, d, rng)}.")
        elif due_kind == "net":
            lines.append(rng.choice(["Payment terms: net 30 days from receipt.", "Terms: 14 days net."]))
        else:
            lines.append(rng.choice(["Payment terms as per our framework contract.",
                                     "Please pay at your earliest convenience."]))
        if po:
            lines.append(rng.choice([f"Your reference: {po}.", f"PO number {po}.", f"(order {po})"]))
        lines.append(rng.choice(["Kind regards,", "Best,", "Thanks,"]) + f" Billing, {vendor}")
        out.append({"id": i, "text": "\n".join(lines),
                    "truth": {"vendor": vendor, "invoice_number": inv, "total": total, "currency": cur,
                              "due_date": due, "po_number": po},
                    "due_kind": due_kind, "has_vat": has_vat})
    return out


# ---------------------------------------------------------------- validation
def validate(obj, sch) -> str | None:
    """Tiny JSON-schema subset (type, enum, pattern, anyOf, required, additionalProperties)."""
    if "anyOf" in sch:
        errs = [validate(obj, s) for s in sch["anyOf"]]
        return None if any(e is None for e in errs) else errs[0]
    if "enum" in sch:
        return None if obj in sch["enum"] else f"{obj!r} is not one of {sch['enum']}"
    t = sch.get("type")
    ok = {"object": isinstance(obj, dict), "string": isinstance(obj, str), "null": obj is None,
          "number": isinstance(obj, (int, float)) and not isinstance(obj, bool)}[t]
    if not ok:
        return f"{json.dumps(obj)} is not of type {t}"
    if t == "string" and "pattern" in sch and not re.search(sch["pattern"], obj):
        return f"{obj!r} does not match {sch['pattern']}"
    if t == "object":
        for k in sch.get("required", []):
            if k not in obj:
                return f"missing key {k!r}"
        for k, v in obj.items():
            if k not in sch["properties"]:
                if sch.get("additionalProperties") is False:
                    return f"unexpected key {k!r}"
                continue
            e = validate(v, sch["properties"][k])
            if e:
                return f"{k}: {e}"
    return None


def parse(text: str):
    try:
        return json.loads(text), None
    except ValueError as e:
        m = re.search(r"\{.*\}", text, re.S)  # what most "lenient" wrappers do
        if m:
            try:
                return json.loads(m.group(0)), "extracted"
            except ValueError:
                pass
        return None, f"not JSON: {e}"


def field_ok(name, got, want) -> bool:
    if want is None:
        return got is None
    if name == "total":
        return isinstance(got, (int, float)) and not isinstance(got, bool) and abs(got - want) < 0.005
    if name == "vendor":
        return isinstance(got, str) and got.strip().lower() == want.lower()
    return isinstance(got, str) and got.strip() == want


# ---------------------------------------------------------------- llama-server
def post(port, body, timeout=600):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    c.request("POST", "/v1/chat/completions", json.dumps(body), {"Content-Type": "application/json"})
    r = c.getresponse()
    data = r.read()
    if r.status != 200:
        raise RuntimeError(f"HTTP {r.status}: {data[:300]!r}")
    return json.loads(data)


def start_server(path, port, log):
    args = ["llama-server", "-m", path, "-c", "4096", "-np", "1", "--port", str(port), "--seed", "1",
            "-ngl", "99", "--no-webui"]
    p = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT)
    for _ in range(240):
        try:
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            c.request("GET", "/health")
            if c.getresponse().status == 200:
                return p
        except OSError:
            pass
        time.sleep(0.5)
    p.kill()
    raise RuntimeError("llama-server did not become healthy")


MODES = ["prompt", "prompt+retry", "json_object", "schema_strict", "schema_null", "schema_tight"]
MAX_TOKENS = 200


def call(port, messages, mode):
    body = {"messages": messages, "temperature": 0, "max_tokens": MAX_TOKENS, "cache_prompt": False}
    if mode == "json_object":
        body["response_format"] = {"type": "json_object"}
    elif mode.startswith("schema_"):
        body["response_format"] = {"type": "json_schema", "json_schema": {
            "name": "invoice", "strict": True, "schema": schema(mode != "schema_strict", mode == "schema_tight")}}
    t0 = time.perf_counter()
    d = post(port, body)
    wall = (time.perf_counter() - t0) * 1000
    tm = d.get("timings", {})
    return {"text": d["choices"][0]["message"]["content"], "finish": d["choices"][0]["finish_reason"],
            "prompt_tokens": d["usage"]["prompt_tokens"], "completion_tokens": d["usage"]["completion_tokens"],
            "wall_ms": round(wall, 1), "predicted_ms": tm.get("predicted_ms"), "prompt_ms": tm.get("prompt_ms")}


def run_one(port, email, mode):
    msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": email["text"]}]
    first = call(port, msgs, "prompt" if mode == "prompt+retry" else mode)
    calls = [first]
    obj, perr = parse(first["text"])
    err = perr if obj is None else validate(obj, CONTRACT)
    if mode == "prompt+retry" and (obj is None or err):
        msgs += [{"role": "assistant", "content": first["text"]},
                 {"role": "user", "content": f"That answer failed validation: {err}. "
                                             "Reply with the corrected JSON object only."}]
        second = call(port, msgs, "prompt")
        calls.append(second)
        obj, perr = parse(second["text"])
        err = perr if obj is None else validate(obj, CONTRACT)
    last = calls[-1]
    strict_json = True
    try:
        json.loads(last["text"])
    except ValueError:
        strict_json = False
    fields = {f: (obj is not None and isinstance(obj, dict) and field_ok(f, obj.get(f), email["truth"][f]))
              for f in FIELDS}
    invented = {f: (email["truth"][f] is None and isinstance(obj, dict) and obj.get(f) is not None)
                for f in ("due_date", "po_number")}
    return {"email": email["id"], "mode": mode, "answer": last["text"], "obj": obj if isinstance(obj, dict) else None,
            "strict_json": strict_json, "parsed": obj is not None, "contract_ok": obj is not None and err is None,
            "contract_err": err, "fields": fields, "all_ok": all(fields.values()), "invented": invented,
            "calls": len(calls), "completion_tokens": sum(c["completion_tokens"] for c in calls),
            "prompt_tokens": sum(c["prompt_tokens"] for c in calls),
            "wall_ms": round(sum(c["wall_ms"] for c in calls), 1),
            "predicted_ms": round(sum(c["predicted_ms"] or 0 for c in calls), 2),
            "finish": [c["finish"] for c in calls]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default=".tmp")
    ap.add_argument("--out", required=True)
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--port", type=int, default=18432)
    ap.add_argument("--only", default="")
    ap.add_argument("--modes", default=",".join(MODES), help="comma-separated subset of MODES")
    a = ap.parse_args()
    modes = a.modes.split(",")
    models = [("Qwen2.5-0.5B-Instruct F16", "qwen2.5-0.5b-f16.gguf"), ("SmolLM2-135M-Instruct F32", "smollm2-135m.gguf")]
    if a.only:
        models = [m for m in models if a.only in m[1]]
    emails = make_emails(N_EMAILS)
    res = {"seed": SEED, "n_emails": N_EMAILS, "system": SYSTEM, "modes": modes, "reps": a.reps,
           "schema_strict": schema(False), "schema_null": schema(True), "schema_tight": schema(True, True), "emails": emails, "runs": []}
    ver = subprocess.run(["llama-server", "--version"], capture_output=True, text=True)
    res["llama_server"] = (ver.stdout + ver.stderr).strip().splitlines()[0]
    for name, fn in models:
        log = open(os.path.join(a.models, f"structured-{fn}.log"), "w")
        p = start_server(os.path.join(a.models, fn), a.port, log)
        try:
            for rep in range(a.reps):
                for mode in modes:
                    t0 = time.time()
                    rows = [run_one(a.port, e, mode) for e in emails]
                    for r in rows:
                        r.update(model=name, rep=rep)
                    res["runs"].extend(rows)
                    n = len(rows)
                    print(f"{name:28s} rep{rep} {mode:14s} json {sum(r['strict_json'] for r in rows):2d}/{n} "
                          f"contract {sum(r['contract_ok'] for r in rows):2d}/{n} "
                          f"all-fields {sum(r['all_ok'] for r in rows):2d}/{n} "
                          f"invented-due {sum(r['invented']['due_date'] for r in rows):2d} "
                          f"calls {sum(r['calls'] for r in rows):3d} "
                          f"med {statistics.median(r['wall_ms'] for r in rows):6.0f} ms  ({time.time() - t0:.0f}s)",
                          flush=True)
        finally:
            p.terminate()
            p.wait()
    json.dump(res, open(a.out, "w"), indent=1)
    print("wrote", a.out)


if __name__ == "__main__":
    sys.exit(main())
