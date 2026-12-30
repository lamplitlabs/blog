#!/usr/bin/env python3
"""Draw the two images of the post rust-vs-go-cpu-bound-microservice.

Usage: python3 scripts/rust-vs-go-cpu-bound/gen_images.py   (from the repo root)

UNPUBLISHED DATA. The figures below are copied from the first version of the
post. No harness or raw data is published for them, so this script does not
compute or check them, and both images say so. Do not quote them as verified.

Every text registers its box: a text that touches another text, a bar or the
image margin stops the script.
"""
import os

from PIL import Image, ImageDraw, ImageFont

HEADER = "assets/img/headers/performance/rust-vs-go-cpu-bound-microservice.webp"
CHART = "assets/img/posts/performance/rust-vs-go-cpu-bound-latency-percentiles.webp"
BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
REG = "/System/Library/Fonts/Supplemental/Arial.ttf"
LABEL = "Unpublished data: readers cannot check these figures"
RUST, GO = (222, 120, 61), (0, 173, 216)
YELLOW, DARK = (255, 224, 130), (60, 40, 0)

# Copied from the first version of the post; nothing in this repository backs them.
MAX_REQ_S = {"Rust": 9840, "Go": 7410}
LATENCY_MS = [("p50", 2.1, 2.6), ("p90", 3.4, 4.9), ("p99", 6.8, 12.7), ("p99.9", 11.2, 31.4)]

S = 2  # drawn at twice the size, then scaled down


class Canvas:
    def __init__(self, w, h, bg):
        self.w, self.h, self.taken = w, h, []
        self.img = Image.new("RGB", (w * S, h * S), bg)
        self.d = ImageDraw.Draw(self.img)

    def take(self, box, what):
        for (l, t, r, b), name in self.taken:
            assert not (box[0] < r and l < box[2] and box[1] < b and t < box[3]), f"{what!r} overlaps {name!r}"
        self.taken.append((box, what))

    def rect(self, box, fill, r=0, what=None):
        """Draw a box; a `what` marks it as something no text may touch."""
        if what:
            self.take(box, what)
        self.d.rounded_rectangle([v * S for v in box], radius=r * S, fill=fill)

    def text(self, x, y, s, size, colour, face=REG, anchor="ls"):
        f = ImageFont.truetype(face, size * S)
        box = [v / S for v in self.d.textbbox((x * S, y * S), s, font=f, anchor=anchor)]
        assert box[0] >= 28 and box[1] >= 20 and box[2] <= self.w - 28 and box[3] <= self.h - 20, (s, box)
        self.take((box[0] - 4, box[1] - 4, box[2] + 4, box[3] + 4), s)
        self.d.text((x * S, y * S), s, font=f, fill=colour, anchor=anchor)

    def label(self, x, y, w, h, size):
        self.rect((x, y, x + w, y + h), YELLOW, r=8)
        self.text(x + w / 2, y + h / 2, LABEL, size, DARK, BOLD, "mm")

    def save(self, path):
        self.img.resize((self.w, self.h), Image.LANCZOS).save(path, "WEBP", lossless=True, method=6)
        print(path, self.w, self.h, os.path.getsize(path), "bytes")


def chart():
    fg, muted, grid = (26, 26, 26), (85, 85, 85), (222, 226, 232)
    c = Canvas(1200, 700, (255, 255, 255))
    c.label(40, 24, 1120, 64, 36)
    c.text(40, 134, "Reported latency at 4,000 req/s, 4 vCPU (ms, lower is better)", 30, fg, BOLD)
    c.text(40, 168, "No harness or raw data is published", 24, muted)
    c.rect((700, 148, 722, 170), RUST, what="key Rust")
    c.text(732, 168, "Rust (axum, tokio)", 24, fg)
    c.rect((960, 148, 982, 170), GO, what="key Go")
    c.text(992, 168, "Go (net/http)", 24, fg)
    base, scale = 630, 12
    for v in range(0, 36, 5):
        y = base - v * scale
        c.rect((96, y, 1160, y + 1), grid if v else fg)
        c.text(80, y, str(v), 22, muted, anchor="rm")
    for i, (name, rust, go) in enumerate(LATENCY_MS):
        mid = 229 + i * 266
        for x, v, colour in ((mid - 92, rust, RUST), (mid + 4, go, GO)):
            top = base - v * scale
            c.rect((x, top, x + 88, base), colour, what=f"bar {name} {v}")
            c.rect((x + 12, top - 32, x + 76, top - 4), (255, 255, 255))  # keeps grid lines off the value
            c.text(x + 44, top - 10, str(v), 24, fg, BOLD, "ms")
        c.text(mid, 666, name, 26, fg, anchor="ms")
    c.save(CHART)


def header():
    fg, muted = (255, 255, 255), (176, 190, 220)
    c = Canvas(1200, 630, (17, 24, 39))
    c.rect((0, 0, 1200, 12), RUST)
    c.text(60, 128, "Rust vs Go", 84, fg, BOLD)
    c.text(60, 190, "for a CPU-bound microservice", 42, muted)
    for (name, n), y, colour in zip(MAX_REQ_S.items(), (254, 372), (RUST, GO)):
        c.text(60, y, f"{name}: {n:,} req/s reported at p99 under 15 ms", 32, fg)
        c.rect((60, y + 20, 60 + n / 9.2, y + 64), colour, what=f"bar {name}")
    c.label(60, 500, 1080, 80, 38)
    c.save(HEADER)


if __name__ == "__main__":
    chart()
    header()
