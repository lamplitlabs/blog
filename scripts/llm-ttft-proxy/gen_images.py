#!/usr/bin/env python3
"""Draw the two pictures of the post from the committed rows.

Usage: python3 scripts/llm-ttft-proxy/gen_images.py   (from the repo root; needs Pillow and macOS Arial)

Every bar is the median over the rounds in scripts/data/llm-ttft-proxy/ttft.jsonl,
the same value summarise.py prints.
"""
import importlib.util
import json
import statistics as st
from pathlib import Path

HERE = Path(__file__).resolve().parent
# The sibling script has the same file name, so it is loaded by its path.
spec = importlib.util.spec_from_file_location("http_images", HERE.parent / "http-concurrency/gen_images.py")
shared = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shared)

ROWS = HERE.parent / "data/llm-ttft-proxy/ttft.jsonl"
NET, NODE, SLOW = shared.NET, (34, 197, 94), shared.SLOW


def main():
    groups = {}
    for line in ROWS.read_text().splitlines():
        r = json.loads(line)
        groups.setdefault((r["variant"], r["streams"]), []).append(r)
    v = lambda name, n, key: st.median(r[key] for r in groups[name, n])
    rounds = len(groups["direct", 100])
    shared.header("assets/img/headers/performance/llm-streaming-time-to-first-token-dotnet-vs-node.webp",
                  "Added time to first token", "Median delay a streaming proxy adds, 500 open streams",
                  [("Whole answer buffered, .NET 10", v("net10-whole-body", 500, "p50_ms"), SLOW),
                   ("StreamWriter without a flush, .NET 10", v("net10-stream-writer", 500, "p50_ms"), (249, 115, 22)),
                   ("Relayed chunk by chunk, Node 22", v("node22-fetch", 500, "p50_ms"), NODE),
                   ("Relayed chunk by chunk, .NET 10", v("net10-write", 500, "p50_ms"), NET)],
                  " ms", f"Apple M2 Pro, median of {rounds} rounds, busy host")
    panels = []
    for n in (100, 500, 1000):
        panels.append((f"{n:,} open streams, p99", [(".NET 10", v("net10-write", n, "p99_ms"), NET),
                       ("Node 22, node:http", v("node22-http", n, "p99_ms"), NODE),
                       ("Node 22, fetch", v("node22-fetch", n, "p99_ms"), NODE)], " ms"))
    shared.chart("assets/img/posts/performance/llm-streaming-ttft-vs-concurrency.webp",
                 "Added time to first token, p99, lower is better",
                 f"One process per proxy, median of {rounds} rounds. Each panel has its own scale.", panels)


if __name__ == "__main__":
    main()
