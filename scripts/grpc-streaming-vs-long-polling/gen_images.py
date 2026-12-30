#!/usr/bin/env python3
"""Draw the two images of the post grpc-server-streaming-vs-rest-long-polling-latency-dotnet.

Usage: python3 scripts/grpc-streaming-vs-long-polling/gen_images.py   (from the repo root)

UNPUBLISHED DATA. The figures below are copied from the first version of the
post. No harness or raw data is published for them, so this script does not
compute or check them, and both images say so. Do not quote them as verified.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "rust-vs-go-cpu-bound"))
from gen_images import BOLD, Canvas  # noqa: E402

HEADER = "assets/img/headers/performance/grpc-streaming-vs-rest-polling-dotnet.webp"
TABLE = "assets/img/posts/performance/grpc-streaming-vs-rest-polling-table.webp"
GREEN, BLUE, YELLOW, RED = (34, 197, 94), (59, 130, 246), (234, 179, 8), (239, 68, 68)

# Copied from the first version of the post; nothing in this repository backs them.
# design, p50 ms, p99 ms, events per second, server CPU, bytes per event
ROWS = [("gRPC server-streaming", 3, 14, 49900, 38, 71, GREEN),
        ("REST long-poll, HTTP/2", 9, 61, 49600, 57, 412, BLUE),
        ("REST long-poll, HTTP/1.1", 21, 148, 48100, 71, 438, YELLOW),
        ("REST short-poll, 250 ms", 131, 412, 47200, 96, 1960, RED)]


def header():
    # Home page cards crop the sides, so everything stays inside x = 120..1080.
    fg, muted = (255, 255, 255), (176, 190, 220)
    c = Canvas(1200, 630, (17, 24, 39))
    c.rect((0, 0, 1200, 12), BLUE)
    c.text(120, 92, "gRPC streaming vs long-polling", 58, fg, BOLD)
    c.text(120, 140, "Reported p99 event latency, .NET 8, 5,000 clients", 34, muted)
    for i, (name, _, p99, *_, colour) in enumerate(ROWS):
        y = 158 + i * 82
        c.text(120, y + 28, name, 28, fg)
        c.rect((120, y + 38, 120 + p99 * 2, y + 66), colour, what=f"bar {name}")
        c.text(134 + p99 * 2, y + 62, f"{p99} ms", 28, fg, BOLD)
    c.label(120, 512, 960, 76, 34)
    c.save(HEADER)


def table():
    fg, muted, line = (26, 26, 26), (85, 85, 85), (222, 226, 232)
    c = Canvas(1200, 560, (255, 255, 255))
    c.label(40, 24, 1120, 64, 36)
    c.text(40, 134, "Reported for 5,000 clients, 10 events/s each, .NET 8", 30, fg, BOLD)
    c.text(40, 168, "No harness or raw data is published", 24, muted)
    right = (560, 690, 850, 990, 1160)
    for x, name in zip(right, ("p50", "p99", "Events/s", "CPU", "Bytes/event")):
        c.text(x, 224, name, 24, muted, BOLD, "rs")
    c.text(40, 224, "Design", 24, muted, BOLD)
    for i, (name, p50, p99, events, cpu, size, colour) in enumerate(ROWS):
        y = 290 + i * 72
        c.rect((40, y - 48, 1160, y - 47), line)
        c.rect((40, y - 22, 58, y - 4), colour)
        c.text(74, y, name, 27, fg)
        for x, v in zip(right, (f"{p50} ms", f"{p99} ms", f"{events:,}", f"{cpu}%", f"{size:,}")):
            c.text(x, y, v, 27, fg, BOLD if v == f"{p99} ms" else "/System/Library/Fonts/Supplemental/Arial.ttf", "rs")
    c.save(TABLE)


if __name__ == "__main__":
    header()
    table()
