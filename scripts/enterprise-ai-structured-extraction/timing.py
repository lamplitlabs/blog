#!/usr/bin/env python3
"""Interleaved latency run: does schema-constrained decoding cost time per token?

The main run (measure.py) runs each mode as one block, so host load drifts between modes. This
script sends the same e-mail through json_object, schema_strict and schema_null back to back, in a
shuffled order per e-mail, for several rounds, and reports the median generation time per completion
token and the median prompt time per mode.

    python3 scripts/enterprise-ai-structured-extraction/timing.py --models .tmp --rounds 3 \
        --out .tmp/structured-timing.json
"""
from __future__ import annotations

import argparse
import json
import os
import random
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import measure as m  # noqa: E402

MODES = ["json_object", "schema_strict", "schema_null"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default=".tmp")
    ap.add_argument("--model", default="qwen2.5-0.5b-f16.gguf")
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--port", type=int, default=18433)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    emails = m.make_emails(m.N_EMAILS)
    rng = random.Random(7)
    rows = []
    log = open(os.path.join(a.models, "structured-timing.log"), "w")
    p = m.start_server(os.path.join(a.models, a.model), a.port, log)
    try:
        for rnd in range(a.rounds):
            for e in emails:
                order = MODES[:]
                rng.shuffle(order)
                for mode in order:
                    msgs = [{"role": "system", "content": m.SYSTEM}, {"role": "user", "content": e["text"]}]
                    c = m.call(a.port, msgs, mode)
                    rows.append({"round": rnd, "email": e["id"], "mode": mode, **{k: c[k] for k in (
                        "completion_tokens", "prompt_tokens", "wall_ms", "predicted_ms", "prompt_ms")}})
            print("round", rnd, "done", flush=True)
    finally:
        p.terminate()
        p.wait()
    summary = {}
    for mode in MODES:
        rs = [r for r in rows if r["mode"] == mode]
        summary[mode] = {
            "calls": len(rs),
            "ms_per_token_median": round(statistics.median(r["predicted_ms"] / r["completion_tokens"] for r in rs), 2),
            "prompt_ms_median": round(statistics.median(r["prompt_ms"] for r in rs), 1),
            "wall_ms_median": round(statistics.median(r["wall_ms"] for r in rs), 1),
            "completion_tokens_median": statistics.median(r["completion_tokens"] for r in rs),
        }
    # paired ratio per (round, email): schema / json_object, ms per token
    by = {(r["round"], r["email"], r["mode"]): r for r in rows}
    for mode in ("schema_strict", "schema_null"):
        ratios = []
        for rnd in range(a.rounds):
            for e in emails:
                x, b = by[(rnd, e["id"], mode)], by[(rnd, e["id"], "json_object")]
                ratios.append((x["predicted_ms"] / x["completion_tokens"]) / (b["predicted_ms"] / b["completion_tokens"]))
        qs = statistics.quantiles(ratios, n=4)
        summary[mode]["paired_ratio_vs_json_object"] = {"median": round(statistics.median(ratios), 3),
                                                        "p25": round(qs[0], 3), "p75": round(qs[2], 3)}
    json.dump({"model": a.model, "rounds": a.rounds, "summary": summary, "rows": rows}, open(a.out, "w"), indent=1)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
