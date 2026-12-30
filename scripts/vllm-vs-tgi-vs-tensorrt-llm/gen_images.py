#!/usr/bin/env python3
"""Draw the two images of the post vllm-vs-tgi-vs-tensorrt-llm-serving-latency.

Usage: python3 scripts/vllm-vs-tgi-vs-tensorrt-llm/gen_images.py   (from the repo root)

UNPUBLISHED DATA. The figures below are copied from the first version of the
post. No harness or raw data is published for them, so this script does not
compute or check them, and both images say so. Do not quote them as verified.

The canvas and the label come from scripts/rust-vs-go-cpu-bound: a text that
touches another text, a bar or the image margin stops the script. Needs Pillow
and the Arial fonts of macOS.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "rust-vs-go-cpu-bound"))
from gen_images import BOLD, Canvas  # noqa: E402  (the sibling script, not this file)

HEADER = "assets/img/headers/performance/vllm-vs-tgi-vs-tensorrt-llm-serving-latency.webp"
CHART = "assets/img/posts/performance/vllm-tgi-trtllm-benchmark-serving-output.webp"

# Copied from the first version of the post; nothing in this repository backs them.
# server: (colour, TTFT p99 ms, TPOT p99 ms, output tokens/s), at 128 concurrent users
SERVERS = {
    "vLLM": ((62, 124, 214), 412, 58.3, 2910),
    "TGI": ((222, 140, 40), 538, 71.2, 2340),
    "TensorRT-LLM": ((98, 160, 40), 286, 41.9, 3870),
}


def chart():
    fg, muted = (26, 26, 26), (85, 85, 85)
    c = Canvas(1200, 766, (255, 255, 255))
    c.label(40, 24, 1120, 64, 36)
    c.text(40, 136, "Reported p99 latency at 128 concurrent users (ms, lower is better)", 32, fg, BOLD)
    c.text(40, 172, "No harness, terminal log or raw data is published", 26, muted)
    for top, title, col, scale in ((228, "Time to first token, p99", 1, 1.35), (500, "Time per output token, p99", 2, 10.2)):
        c.text(40, top, title, 30, fg, BOLD)
        for i, (name, row) in enumerate(SERVERS.items()):
            y = top + 22 + i * 66
            end = 270 + row[col] * scale
            c.text(40, y + 25, name, 30, fg, anchor="lm")
            c.rect((270, y, end, y + 50), row[0], what=f"bar {title} {name}")
            c.text(end + 14, y + 25, str(row[col]), 30, fg, BOLD, "lm")
    c.save(CHART)


def header():
    fg, muted = (255, 255, 255), (176, 190, 220)
    c = Canvas(1200, 630, (17, 24, 39))
    c.rect((0, 0, 1200, 12), (98, 160, 40))
    c.text(60, 112, "vLLM vs TGI vs TensorRT-LLM", 68, fg, BOLD)
    c.text(60, 168, "Choosing a server for a self-hosted LLM", 38, muted)
    c.text(60, 232, "Reported time to first token, p99, 128 users", 30, muted)
    for i, (name, row) in enumerate(SERVERS.items()):
        y = 256 + i * 72
        end = 300 + row[1] * 1.3
        c.text(60, y + 26, name, 32, fg, anchor="lm")
        c.rect((300, y, end, y + 52), row[0], what=f"bar {name}")
        c.text(end + 14, y + 26, f"{row[1]} ms", 32, fg, BOLD, "lm")
    c.label(60, 500, 1080, 80, 38)
    c.save(HEADER)


if __name__ == "__main__":
    chart()
    header()
