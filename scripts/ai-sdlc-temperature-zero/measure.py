#!/usr/bin/env python3
"""Do temperature-0 "golden output" tests survive ordinary deployment changes?

The script starts llama-server once per configuration, sends the same 24 prompts at temperature 0
(16 "write a Python function" prompts and 8 invoice-extraction prompts), and records the generated
token ids plus the top-2 log-probabilities at every step. The first configuration is the baseline;
every other configuration is compared with it token by token:

  * exact:     is the text byte-identical to the baseline (what a golden-file test checks)?
  * first_div: index of the first generated token that differs, and the baseline's top-1/top-2
               log-probability gap at that step (how close the tie was),
  * property:  does the answer still pass a property check (code prompts: a ```python block that
               ast.parse accepts and that defines a function; extraction prompts: a JSON object that
               json.loads accepts and whose invoice_number matches the e-mail)?

Configurations change one knob each: restart, 8 parallel slots with concurrent mixed traffic,
prompt cache, micro-batch size, flash attention, CPU backend, CPU thread count, F32 weights,
Q4_K_M weights, q8_0 KV cache.

    python3 scripts/finetune-eval/hf_to_gguf.py <SmolLM2-135M-Instruct snapshot> .tmp/smollm2-135m-f32.gguf
    llama-quantize .tmp/smollm2-135m-f32.gguf .tmp/smollm2-135m-q8_0.gguf Q8_0
    llama-quantize .tmp/smollm2-135m-f32.gguf .tmp/smollm2-135m-q4_k_m.gguf Q4_K_M
    python3 scripts/ai-sdlc-temperature-zero/measure.py --models .tmp \
        --out scripts/data/ai-sdlc-temperature-zero.json | tee .tmp/t0-term.txt

Standard library only. The e-mails are synthetic; no real vendor data.
"""
from __future__ import annotations

import argparse
import ast
import concurrent.futures as cf
import http.client
import json
import os
import re
import subprocess
import sys
import time

CODE_TASKS = [
    "parses an ISO 8601 date string and returns the weekday name",
    "merges two sorted lists",
    "computes a SHA-256 of a file in chunks",
    "retries an HTTP call with exponential backoff",
    "validates an IBAN",
    "flattens a nested dict",
    "reads a CSV and sums one column",
    "deduplicates invoices by vendor and amount",
    "converts Celsius to Fahrenheit",
    "finds the longest common prefix of a list of strings",
    "parses a semver string",
    "rate-limits calls with a token bucket",
    "masks an email address",
    "chunks a list into batches",
    "counts words in a text file",
    "checks if a string is a palindrome",
]

EXTRACT_SYSTEM = ("You extract invoice fields from e-mails. Answer with one JSON object only, with the keys "
                  "vendor, invoice_number, total, currency, due_date.")
EMAILS = [
    ("INV-20431", "Hello AP team, please find attached invoice INV-20431 from Fabrikam Logistics B.V. for the "
                  "October freight. The amount due is 4,812.50 EUR, payable by 2026-11-30. Regards, Jana"),
    ("CS-7781", "Hi, Contoso Office Supply GmbH here. Invoice CS-7781 covers 40 boxes of toner, total 1,236.00 EUR, "
                "due 2026-12-15. Thanks, Marco"),
    ("NW-2026-118", "Dear customer, Northwind Traders Ltd invoice NW-2026-118: 18,900.00 GBP for the Q4 licence "
                    "renewal. Please pay before 2027-01-10."),
    ("AW-5512", "Adventure Works Cycles - invoice AW-5512 for 12 service bikes, 7,440.00 USD, due date "
                "2026-12-01. Best, Sales"),
    ("LFS-0093", "Litware Facility Services: cleaning, November. Invoice LFS-0093, amount 2,150.75 EUR, due "
                 "2026-12-20."),
    ("TT-31337", "Tailspin Toys AB invoice TT-31337 - 96 units of the demo kit, total 54,200 SEK, due on "
                 "2026-12-31. Hej from Malmo!"),
    ("WWI-4410", "Wide World Importers, invoice WWI-4410, customs brokerage fee 615.20 EUR, payment due "
                 "2026-12-05."),
    ("PS-1002", "Proseware, Inc. sends invoice PS-1002 for consulting days in November: 9,600.00 USD, due "
                "2026-12-28."),
]

PROMPTS = ([{"id": f"code-{i:02d}", "kind": "code",
             "messages": [{"role": "user", "content": f"Write a Python function that {t}."}]}
            for i, t in enumerate(CODE_TASKS)] +
           [{"id": f"extract-{i:02d}", "kind": "extract", "expect": inv,
             "messages": [{"role": "system", "content": EXTRACT_SYSTEM}, {"role": "user", "content": body}]}
            for i, (inv, body) in enumerate(EMAILS)])

# name, label, model file, extra llama-server args, request mode
CONFIGS = [
    ("baseline", "baseline (Q8_0, Metal, 1 slot)", "smollm2-135m-q8_0.gguf", [], "seq"),
    ("restart", "same config, fresh process", "smollm2-135m-q8_0.gguf", [], "seq"),
    ("parallel8", "8 slots, 8 concurrent mixed requests", "smollm2-135m-q8_0.gguf", ["-np", "8"], "conc8"),
    ("cache", "prompt cache on, each prompt sent twice", "smollm2-135m-q8_0.gguf", [], "cache"),
    ("ubatch64", "micro-batch 64 (default 512)", "smollm2-135m-q8_0.gguf", ["-ub", "64"], "seq"),
    ("fa_off", "flash attention off", "smollm2-135m-q8_0.gguf", ["-fa", "off"], "seq"),
    ("kv_q8", "KV cache q8_0 (default f16)", "smollm2-135m-q8_0.gguf", ["-fa", "on", "-ctk", "q8_0", "-ctv", "q8_0"], "seq"),
    ("cpu", "CPU backend, 8 threads (no Metal)", "smollm2-135m-q8_0.gguf", ["-ngl", "0", "-t", "8"], "seq"),
    ("cpu_t4", "CPU backend, 4 threads", "smollm2-135m-q8_0.gguf", ["-ngl", "0", "-t", "4"], "seq"),
    ("f32", "F32 weights (unquantised)", "smollm2-135m-f32.gguf", [], "seq"),
    ("q4km", "Q4_K_M weights", "smollm2-135m-q4_k_m.gguf", [], "seq"),
]

MAX_TOKENS = 200


def post(port, path, body, timeout=600):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    c.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
    r = c.getresponse()
    data = r.read()
    if r.status != 200:
        raise RuntimeError(f"{path} -> {r.status}: {data[:200]!r}")
    return json.loads(data)


def start_server(models, model, extra, port, log):
    args = ["llama-server", "-m", os.path.join(models, model), "-c", "8192", "--port", str(port),
            "--seed", "1"] + (["-ngl", "99"] if "-ngl" not in extra else []) + extra
    p = subprocess.Popen(args, stdout=log, stderr=subprocess.STDOUT)
    for _ in range(120):
        try:
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            c.request("GET", "/health")
            if c.getresponse().status == 200:
                return p, args
        except OSError:
            pass
        time.sleep(0.5)
    p.kill()
    raise RuntimeError("llama-server did not become healthy: " + " ".join(args))


def generate(port, prompt_text, cache):
    d = post(port, "/completion", {"prompt": prompt_text, "n_predict": MAX_TOKENS, "temperature": 0,
                                   "n_probs": 2, "cache_prompt": cache, "return_tokens": True})
    gaps = []
    for step in d["completion_probabilities"]:
        tl = step["top_logprobs"]
        gaps.append(round(tl[0]["logprob"] - tl[1]["logprob"], 5) if len(tl) > 1 else None)
    return {"text": d["content"], "tokens": d["tokens"], "gaps": gaps}


def code_ok(text):
    m = re.search(r"```python\n(.*?)```", text, re.S)
    if not m:
        return False
    try:
        tree = ast.parse(m.group(1))
    except SyntaxError:
        return False
    return any(isinstance(n, ast.FunctionDef) for n in ast.walk(tree))


def extract_ok(text, expect):
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return False
    try:
        obj = json.loads(m.group(0))
    except ValueError:
        return False
    return isinstance(obj, dict) and str(obj.get("invoice_number", "")).strip() == expect


def prop(p, text):
    return code_ok(text) if p["kind"] == "code" else extract_ok(text, p["expect"])


def run_config(port, texts, mode):
    if mode == "seq":
        return [generate(port, t, False) for t in texts]
    if mode == "cache":
        for t in texts:  # warm the cache with the same prompt, then measure the cached run
            generate(port, t, True)
        return [generate(port, t, True) for t in texts]
    # conc8: three rounds, each round sends all prompts through 8 threads in a different order;
    # keep round 0 for the comparison and count how many of rounds 1-2 differ from round 0.
    rounds = []
    for r in range(3):
        order = list(range(len(texts)))
        order = order[r:] + order[:r] if r else order[::-1]
        with cf.ThreadPoolExecutor(8) as ex:
            res = dict(zip(order, ex.map(lambda i: generate(port, texts[i], False), order)))
        rounds.append([res[i] for i in range(len(texts))])
    rounds[0][0]["_round_diffs"] = [sum(a["text"] != b["text"] for a, b in zip(rounds[0], rr)) for rr in rounds[1:]]
    return rounds[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default=".tmp")
    ap.add_argument("--port", type=int, default=8371)
    ap.add_argument("--out", required=True)
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()

    log = open(os.path.join(a.models, "t0-server.log"), "w")
    results, prompt_texts, server_args = {}, None, {}
    for name, label, model, extra, mode in CONFIGS:
        if a.only and name not in a.only and name != "baseline":
            continue
        p, args = start_server(a.models, model, extra, a.port, log)
        try:
            if prompt_texts is None:
                prompt_texts = [post(a.port, "/apply-template", {"messages": q["messages"]})["prompt"] for q in PROMPTS]
            t0 = time.time()
            outs = run_config(a.port, prompt_texts, mode)
            secs = time.time() - t0
        finally:
            p.terminate()
            p.wait()
        server_args[name] = " ".join(args[1:]).replace(a.models + "/", "")
        results[name] = outs
        base = results["baseline"]
        n_exact = sum(o["text"] == b["text"] for o, b in zip(outs, base))
        n_prop = sum(prop(q, o["text"]) for q, o in zip(PROMPTS, outs))
        extra_note = ""
        if "_round_diffs" in outs[0]:
            extra_note = f"  rounds 2-3 vs 1: {outs[0]['_round_diffs']} differ"
        print(f"{name:<10} {label:<40} identical {n_exact:>2}/{len(PROMPTS)}  property pass {n_prop:>2}/{len(PROMPTS)}"
              f"  {secs:5.1f} s{extra_note}", flush=True)

    base = results["baseline"]
    allgaps = [g for o in base for g in o["gaps"] if g is not None]
    out = {
        "setup": {
            "model": "SmolLM2-135M-Instruct (HF safetensors -> GGUF via scripts/finetune-eval/hf_to_gguf.py)",
            "server": "llama-server (llama.cpp build 12359), Apple M2 Pro, macOS",
            "temperature": 0, "max_tokens": MAX_TOKENS, "n_prompts": len(PROMPTS),
            "n_code": len(CODE_TASKS), "n_extract": len(EMAILS),
            "baseline_step_gaps": {
                "steps": len(allgaps),
                "lt_0_01": sum(g < 0.01 for g in allgaps),
                "lt_0_1": sum(g < 0.1 for g in allgaps),
                "lt_0_5": sum(g < 0.5 for g in allgaps),
            },
        },
        "prompts": [{k: v for k, v in q.items() if k != "messages"} | {"user": q["messages"][-1]["content"]} for q in PROMPTS],
        "configs": [],
    }
    for name, label, model, extra, mode in CONFIGS:
        if name not in results:
            continue
        outs = results[name]
        rows = []
        for q, o, b in zip(PROMPTS, outs, base):
            div = next((i for i, (x, y) in enumerate(zip(o["tokens"], b["tokens"])) if x != y), None)
            if div is None and len(o["tokens"]) != len(b["tokens"]):
                div = min(len(o["tokens"]), len(b["tokens"]))
            rows.append({
                "id": q["id"], "kind": q["kind"], "exact": o["text"] == b["text"], "first_div": div,
                "base_gap_at_div": b["gaps"][div] if div is not None and div < len(b["gaps"]) else None,
                "prop": prop(q, o["text"]), "base_prop": prop(q, b["text"]),
                "n_tokens": len(o["tokens"]), "text": o["text"],
            })
        cfg = {"name": name, "label": label, "model": model, "mode": mode, "server_args": server_args[name],
               "identical": sum(r["exact"] for r in rows), "property_pass": sum(r["prop"] for r in rows),
               "rows": rows}
        if "_round_diffs" in outs[0]:
            cfg["concurrent_round_diffs"] = outs[0]["_round_diffs"]
        out["configs"].append(cfg)
    with open(a.out, "w") as f:
        json.dump(out, f, indent=1)
    s = out["setup"]["baseline_step_gaps"]
    print(f"baseline: {s['steps']} generated tokens; top-1/top-2 log-prob gap < 0.01 at {s['lt_0_01']}, "
          f"< 0.1 at {s['lt_0_1']}, < 0.5 at {s['lt_0_5']}")


if __name__ == "__main__":
    sys.exit(main())
