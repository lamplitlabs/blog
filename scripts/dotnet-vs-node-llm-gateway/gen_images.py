#!/usr/bin/env python3
"""Draw the three images of the post dotnet-vs-node-llm-gateway-throughput.

Usage: python3 scripts/dotnet-vs-node-llm-gateway/gen_images.py   (from the repo root)

UNPUBLISHED DATA. The figures below are copied from the first version of the
post. No harness or raw data is published for them, so this script does not
compute or check them, and all three images say so. Do not quote them as
verified. The card replaces a drawn "terminal output" picture: it is on purpose
not styled as a terminal, because no published run printed it.

The canvas, colours and label come from scripts/rust-vs-go-cpu-bound: a text
that touches another text, a bar or the image margin stops the script. Needs
Pillow and the Arial fonts of macOS.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "rust-vs-go-cpu-bound"))
from gen_images import BOLD, Canvas  # noqa: E402

HEADER = "assets/img/headers/performance/dotnet-vs-node-llm-gateway-throughput.webp"
CARD = "assets/img/posts/performance/dotnet-vs-node-llm-gateway-bench-output.webp"
CHART = "assets/img/posts/performance/dotnet-vs-node-llm-gateway-throughput-memory.webp"
NET, NODE, NODE4 = (124, 92, 240), (104, 160, 58), (52, 110, 60)
FG, MUTED = (26, 26, 26), (85, 85, 85)

# Copied from the first version of the post; nothing in this repository backs them.
ADDED_P99_MS = {".NET 9": 6.8, "Node 22, one process": 14.9}
AT_3000 = [
    (".NET 9", NET, ["1.6 ms", "6.8 ms", "18.2 ms", "34 ms", "2.1", "212 MB"]),
    ("Node 22 x1", NODE, ["2.4 ms", "14.9 ms", "46.3 ms", "112 ms", "1.0", "168 MB"]),
    ("Node 22 x4", NODE4, ["2.1 ms", "9.7 ms", "23.5 ms", "61 ms", "3.3", "632 MB"]),
]
ROWS = ["Added p50", "Added p99", "Added p99.9", "Added max", "CPU cores", "Memory (RSS)"]
MAX_REQ_S = [(".NET 9", 11200, NET), ("Node 22 x4", 6400, NODE4)]
RSS_MB = [(".NET 9", 212, NET), ("Node 22 x1", 168, NODE)]


def header():
    # Home page cards crop the sides, so everything stays inside x = 120..1080.
    fg, muted = (255, 255, 255), (176, 190, 220)
    c = Canvas(1200, 630, (17, 24, 39))
    c.rect((0, 0, 1200, 12), NET)
    c.text(120, 128, ".NET 9 vs Node 22", 84, fg, BOLD)
    c.text(120, 190, "as an LLM API gateway", 42, muted)
    for (name, ms), y, colour in zip(ADDED_P99_MS.items(), (258, 376), (NET, NODE)):
        c.text(120, y, f"{name}: {ms} ms added p99 reported at 3,000 req/s", 32, fg)
        c.rect((120, y + 20, 120 + ms * 60, y + 64), colour, what=f"bar {name}")
    c.label(120, 500, 960, 80, 35)
    c.save(HEADER)


def card():
    c = Canvas(1200, 760, (255, 255, 255))
    c.label(40, 24, 1120, 64, 36)
    c.text(40, 138, "Figures reported at 3,000 req/s, 4 vCPU", 32, FG, BOLD)
    c.text(40, 174, "A drawn summary, not the output of a program. No harness or raw data is published.", 24, MUTED)
    rights = (580, 860, 1140)
    for (name, colour, values), x in zip(AT_3000, rights):
        c.rect((x - 230, 206, x + 20, 262), colour, r=8)
        c.text(x - 105, 234, name, 30, (255, 255, 255), BOLD, "mm")
    for i, row in enumerate(ROWS):
        y = 312 + i * 72
        if i % 2 == 0:
            c.rect((40, y - 46, 1160, y + 28), (243, 245, 249))
        c.text(60, y, row, 28, FG)
        for (_, _, values), x in zip(AT_3000, rights):
            c.text(x, y, values[i], 32, FG, BOLD, "rs")
    c.text(40, 728, "x1 = one process, x4 = cluster with four workers", 24, MUTED)
    c.save(CARD)


def chart():
    c = Canvas(1200, 700, (255, 255, 255))
    c.label(40, 24, 1120, 64, 36)
    c.text(40, 134, "Reported throughput ceiling and memory, 4 vCPU", 30, FG, BOLD)
    c.text(40, 168, "No harness or raw data is published. x1 = one process, x4 = four workers", 24, MUTED)
    base, full = 620, 330
    panels = [(40, "Highest req/s, p99 under 25 ms", MAX_REQ_S, ""), (640, "Memory (RSS) at 3,000 req/s", RSS_MB, " MB")]
    for left, title, bars, unit in panels:
        c.text(left, 222, title, 28, FG, BOLD)
        c.rect((left, base, left + 500, base + 2), MUTED)
        top_value = max(v for _, v, _ in bars)
        for i, (name, v, colour) in enumerate(bars):
            x = left + 40 + i * 230
            top = base - full * v / top_value
            c.rect((x, top, x + 190, base), colour, what=f"bar {title} {name}")
            c.text(x + 95, top - 12, f"{v:,}{unit}", 30, FG, BOLD, "ms")
            c.text(x + 95, base + 40, name, 26, FG, anchor="ms")
    c.save(CHART)


if __name__ == "__main__":
    header()
    card()
    chart()
