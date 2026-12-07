#!/usr/bin/env python3
"""Fine-tuned SmolLM2-135M vs schema-only extraction on the invoice e-mails of the schema post.

Every model answers every e-mail of two test sets (data.py): test_in (the post's 60 e-mails) and
test_shift (60 e-mails from vendors and templates the fine-tune never saw). Conditions:

  chat+schema_null    base/any model, chat template + the schema post's system prompt, response_format
                      json_schema with nullable due_date/po_number (/v1/chat/completions)
  chat+schema_tight   same, plus the PO pattern and maxLength (the schema post's best mode)
  ft                  plain completion "E-mail:\\n<text>\\nJSON:" (the training format), no grammar,
                      stop at the first newline (/completion)
  ft+schema           same prompt, plus the nullable+pattern schema as a grammar (json_schema on /completion)
  fewshot3            base model, plain completion with 3 training examples in front of the e-mail
  fewshot3+schema     same, plus the grammar

Scoring is the schema post's: measure.field_ok per field, measure.validate against the nullable
contract, "invented" when the truth is null and the answer is not.

    python3 scripts/finetune-invoice-extraction/bench.py --work .tmp/ftinv \\
        --model base=.tmp/smollm2-135m.gguf:chat+schema_null,chat+schema_tight,fewshot3,ft \\
        --model ft400=.tmp/ftinv/models/n400.gguf:ft,ft+schema --out .tmp/ftinv/raw.json

Standard library only. Every vendor, number and e-mail is synthetic.
"""
from __future__ import annotations

import argparse
import http.client
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "enterprise-ai-structured-extraction"))
sys.path.insert(1, HERE)
import measure as m  # noqa: E402
import data as d  # noqa: E402

MAX_TOKENS = 200


def post(port, path, body, timeout=600):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    c.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
    r = c.getresponse()
    raw = r.read()
    if r.status != 200:
        raise RuntimeError(f"HTTP {r.status}: {raw[:300]!r}")
    return json.loads(raw)


def ask(port, cond, email, shots):
    t0 = time.perf_counter()
    if cond.startswith("chat+"):
        body = {"messages": [{"role": "system", "content": m.SYSTEM}, {"role": "user", "content": email["text"]}],
                "temperature": 0, "max_tokens": MAX_TOKENS, "cache_prompt": False,
                "response_format": {"type": "json_schema", "json_schema": {
                    "name": "invoice", "strict": True, "schema": m.schema(True, cond == "chat+schema_tight")}}}
        r = post(port, "/v1/chat/completions", body)
        text, ntok = r["choices"][0]["message"]["content"], r["usage"]["completion_tokens"]
    else:
        prefix = "".join(d.prompt(s["text"]) + d.answer(s["truth"]) + "\n\n" for s in shots) if cond.startswith("fewshot3") else ""
        body = {"prompt": prefix + d.prompt(email["text"]), "temperature": 0, "n_predict": MAX_TOKENS,
                "stop": ["\n"], "cache_prompt": False, "seed": 1}
        if cond.endswith("+schema"):
            body["json_schema"] = m.schema(True, True)
        r = post(port, "/completion", body)
        text, ntok = r["content"], r.get("tokens_predicted", 0)
    wall = (time.perf_counter() - t0) * 1000
    text = text.strip()
    obj, perr = m.parse(text)
    obj = obj if isinstance(obj, dict) else None
    err = perr if obj is None else m.validate(obj, m.CONTRACT)
    fields = {f: obj is not None and m.field_ok(f, obj.get(f), email["truth"][f]) for f in m.FIELDS}
    invented = {f: email["truth"][f] is None and obj is not None and obj.get(f) is not None
                for f in ("due_date", "po_number")}
    try:
        json.loads(text)
        strict_json = True
    except ValueError:
        strict_json = False
    return {"email": email["id"], "answer": text, "obj": obj, "strict_json": strict_json,
            "contract_ok": obj is not None and err is None, "contract_err": err, "fields": fields,
            "all_ok": all(fields.values()), "invented": invented, "completion_tokens": ntok,
            "wall_ms": round(wall, 1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True, help="folder with sets.json from data.py")
    ap.add_argument("--model", action="append", required=True, help="tag=path.gguf:cond,cond")
    ap.add_argument("--out", required=True)
    ap.add_argument("--port", type=int, default=18461)
    ap.add_argument("--sets", default="test_in,test_shift")
    a = ap.parse_args()
    sets = json.load(open(os.path.join(a.work, "sets.json")))
    shots = d.make_train(3, set())  # 3 training e-mails (seed TRAIN_SEED), the first of every train_N.txt
    res = json.load(open(a.out)) if os.path.exists(a.out) else {"runs": []}
    done = {(r["tag"], r["cond"], r["set"]) for r in res["runs"]}
    ver = __import__("subprocess").run(["llama-server", "--version"], capture_output=True, text=True)
    res["llama_server"] = (ver.stdout + ver.stderr).strip().splitlines()[0]
    for spec in a.model:
        tag, rest = spec.split("=", 1)
        path, conds = rest.rsplit(":", 1)
        todo = [(c, s) for c in conds.split(",") for s in a.sets.split(",") if (tag, c, s) not in done]
        if not todo:
            continue
        log = open(os.path.join(a.work, f"server-{tag}.log"), "w")
        p = m.start_server(path, a.port, log)
        try:
            for cond, sname in todo:
                t0 = time.time()
                rows = [ask(a.port, cond, e, shots) for e in sets[sname]]
                res["runs"].append({"tag": tag, "model": os.path.basename(path), "cond": cond, "set": sname, "rows": rows})
                n = len(rows)
                f = {k: sum(r["fields"][k] for r in rows) for k in m.FIELDS}
                print(f"{tag:8s} {cond:18s} {sname:10s} json {sum(r['strict_json'] for r in rows):2d}/{n} "
                      f"contract {sum(r['contract_ok'] for r in rows):2d}/{n} all-fields {sum(r['all_ok'] for r in rows):2d}/{n} "
                      f"fields {sum(f.values()):3d}/{6 * n} inv-due {sum(r['invented']['due_date'] for r in rows):2d} "
                      f"inv-po {sum(r['invented']['po_number'] for r in rows):2d} ({time.time() - t0:.0f}s)", flush=True)
                json.dump(res, open(a.out, "w"), indent=1)
        finally:
            p.terminate()
            p.wait()
    print("wrote", a.out)


if __name__ == "__main__":
    sys.exit(main())
