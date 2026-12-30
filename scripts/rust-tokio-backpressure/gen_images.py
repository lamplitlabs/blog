#!/usr/bin/env python3
"""Draw the two images of the post rust-tokio-async-llm-gateway-backpressure.

Usage: python3 scripts/rust-tokio-backpressure/gen_images.py   (from the repo root)

UNPUBLISHED DATA. The figures below are copied from the first version of the
post. No harness or raw data is published for them, so this script does not
compute or check them, and both images say so. Do not quote them as verified.

The canvas, colours and label come from scripts/rust-vs-go-cpu-bound: a text
that touches another text, a bar or the image margin stops the script. Needs
Pillow and the Arial fonts of macOS.
"""
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "rust-vs-go-cpu-bound"))
from gen_images import BOLD, Canvas  # noqa: E402

HEADER = "assets/img/headers/performance/rust-tokio-async-llm-gateway-backpressure.webp"
CHART = "assets/img/posts/performance/rust-tokio-async-llm-gateway-backpressure.webp"
RED, BLUE, GREEN = (214, 72, 60), (46, 116, 200), (40, 150, 104)
SERIES = [("Unbounded", RED), ("Bounded, 4,096", BLUE), ("Bounded + shedding", GREEN)]

# p99 added queueing delay in ms, in the order of SERIES. Copied from the first
# version of the post; nothing in this repository backs them.
DELAY_MS = {500: (41, 38, 39), 1000: (220, 96, 87), 2000: (4200, 610, 54), 4000: (46000, 7300, 58)}


def human(ms):
    return f"{ms / 1000:g} s" if ms >= 1000 else f"{ms} ms"


def log_len(ms, full):
    """Length on a log scale from 10 ms to 100 s."""
    return full * math.log10(ms / 10) / 4


def header():
    # Home page cards crop the sides, so everything stays inside x = 120..1080.
    fg, muted = (255, 255, 255), (176, 190, 220)
    c = Canvas(1200, 630, (17, 24, 39))
    c.rect((0, 0, 1200, 12), RED)
    c.text(120, 112, "Tokio backpressure", 76, fg, BOLD)
    c.text(120, 168, "p99 added delay reported at 4,000 streams (log scale)", 34, muted)
    for i, ((name, colour), ms) in enumerate(zip(SERIES, DELAY_MS[4000])):
        y = 232 + i * 88
        c.text(120, y, f"{name}: {human(ms)}", 32, fg)
        c.rect((120, y + 14, 120 + log_len(ms, 960), y + 44), colour, what=f"bar {name}")
    c.label(120, 500, 960, 80, 35)
    c.save(HEADER)


def chart():
    fg, muted, grid = (26, 26, 26), (85, 85, 85), (222, 226, 232)
    c = Canvas(1200, 700, (255, 255, 255))
    c.label(40, 24, 1120, 64, 36)
    c.text(40, 134, "Reported p99 added queueing delay (log scale, lower is better)", 30, fg, BOLD)
    c.text(40, 168, "No harness or raw data is published", 24, muted)
    for (name, colour), x in zip(SERIES, (40, 260, 530)):
        c.rect((x, 190, x + 22, 212), colour, what=f"key {name}")
        c.text(x + 32, 210, name, 24, fg)
    base, full = 620, 340
    for ms, tick in ((10, "10 ms"), (100, "100 ms"), (1000, "1 s"), (10000, "10 s"), (100000, "100 s")):
        y = base - log_len(ms, full)
        c.rect((130, y, 1160, y + 2), grid)
        c.text(120, y + 8, tick, 22, muted, anchor="rs")
    for i, (streams, values) in enumerate(DELAY_MS.items()):
        left = 150 + i * 254
        for j, ((name, colour), ms) in enumerate(zip(SERIES, values)):
            x, top = left + j * 80, base - log_len(ms, full)
            c.rect((x, top, x + 68, base), colour, what=f"bar {streams} {name}")
            c.rect((x - 4, top - 28, x + 72, top - 2), (255, 255, 255))  # no grid line through the value
            c.text(x + 34, top - 8, human(ms), 20, fg, BOLD, "ms")
        c.text(left + 114, 660, f"{streams:,} streams", 26, fg, anchor="ms")
    c.save(CHART)


if __name__ == "__main__":
    header()
    chart()
