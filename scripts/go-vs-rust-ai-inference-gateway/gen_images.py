#!/usr/bin/env python3
"""Draw the two images of the post go-vs-rust-ai-inference-gateway-latency-memory.

Usage: python3 scripts/go-vs-rust-ai-inference-gateway/gen_images.py   (from the repo root)

UNPUBLISHED DATA. The figures below are copied from the first version of the
post. No harness or raw data is published for them, so this script does not
compute or check them, and both images say so. Do not quote them as verified.

The canvas, colours and label come from scripts/rust-vs-go-cpu-bound: a text
that touches another text, a bar or the image margin stops the script. Needs
Pillow and the Arial fonts of macOS.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "rust-vs-go-cpu-bound"))
from gen_images import BOLD, GO, RUST, Canvas  # noqa: E402  (the sibling script, not this file)

HEADER = "assets/img/headers/performance/go-vs-rust-ai-inference-gateway.webp"
CHART = "assets/img/posts/performance/go-vs-rust-ai-inference-gateway-memory.webp"
GO_TUNED = (0, 118, 150)

# Copied from the first version of the post; nothing in this repository backs them.
RSS_MB = [("1,000 req/s", 96, 31), ("3,000 req/s", 148, 34), ("6,000 req/s", 241, 39)]
RSS_GOGC_400_MB = 512  # Go at 3,000 req/s
ADDED_P99_MS = {"Go": 9.4, "Rust": 2.7}  # at 3,000 req/s


def chart():
    fg, muted, grid, white = (26, 26, 26), (85, 85, 85), (222, 226, 232), (255, 255, 255)
    c = Canvas(1200, 700, white)
    c.label(40, 24, 1120, 64, 36)
    c.text(40, 134, "Reported gateway memory (RSS in MB, lower is better)", 30, fg, BOLD)
    c.text(40, 170, "No harness or raw data is published", 24, muted)
    for x, colour, name in ((700, GO, "Go"), (820, RUST, "Rust"), (950, GO_TUNED, "Go, GOGC=400")):
        c.rect((x, 150, x + 22, 172), colour, what=f"key {name}")
        c.text(x + 32, 170, name, 24, fg)
    base, scale = 630, 0.74
    for v in range(0, 501, 100):
        y = base - v * scale
        c.rect((108, y, 1160, y + 1), grid if v else fg)
        c.text(92, y, str(v), 22, muted, anchor="rm")

    def bar(x, v, colour):
        top = base - v * scale
        c.rect((x, top, x + 88, base), colour, what=f"bar {v}")
        c.rect((x + 12, top - 34, x + 76, top - 4), white)  # keeps grid lines off the value
        c.text(x + 44, top - 10, str(v), 24, fg, BOLD, "ms")

    for i, (rate, go, rust) in enumerate(RSS_MB):
        mid = 239 + i * 262
        bar(mid - 92, go, GO)
        bar(mid + 4, rust, RUST)
        c.text(mid, 666, rate, 26, fg, anchor="ms")
    bar(981, RSS_GOGC_400_MB, GO_TUNED)
    c.text(1025, 666, "3,000 req/s", 26, fg, anchor="ms")
    c.save(CHART)


def header():
    # Home page cards crop the sides, so everything stays inside x = 120..1080.
    fg, muted = (255, 255, 255), (176, 190, 220)
    c = Canvas(1200, 630, (17, 24, 39))
    c.rect((0, 0, 1200, 12), GO)
    c.text(120, 128, "Go vs Rust", 84, fg, BOLD)
    c.text(120, 190, "for an AI inference gateway", 42, muted)
    for (name, ms), y, colour in zip(ADDED_P99_MS.items(), (258, 376), (GO, RUST)):
        c.text(120, y, f"{name}: {ms} ms added p99 reported at 3,000 req/s", 32, fg)
        c.rect((120, y + 20, 120 + ms * 100, y + 64), colour, what=f"bar {name}")
    c.label(120, 500, 960, 80, 35)
    c.save(HEADER)


if __name__ == "__main__":
    chart()
    header()
