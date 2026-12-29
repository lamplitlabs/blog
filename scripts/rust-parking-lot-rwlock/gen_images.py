#!/usr/bin/env python3
"""Draw the images of the post rust-parking-lot-vs-std-rwlock.

Usage: python3 scripts/rust-parking-lot-rwlock/gen_images.py

Reads scripts/data/rust-parking-lot-rwlock/summary.json (summarise.py); no
measured value is typed in here. All images are 1500x788, about 40:21, the ratio
of the theme's preview box. Text that would leave the image stops the script.
"""
import json
import math
import os

from PIL import Image, ImageDraw, ImageFont

D = json.load(open("scripts/data/rust-parking-lot-rwlock/summary.json"))
HEADER = "assets/img/headers/performance/rust-parking-lot-vs-std-rwlock.webp"
BODY = "assets/img/posts/performance/rust-parking-lot-vs-std-rwlock-{}.webp"
F_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
F_REG = "/System/Library/Fonts/Supplemental/Arial.ttf"
F_MONO = "/System/Library/Fonts/Menlo.ttc"
BG, PANEL, BORDER, GRID = (13, 17, 23), (22, 27, 34), (48, 54, 61), (40, 46, 54)
FG, MUTED = (230, 237, 243), (160, 169, 178)
LOCKS = {
    "std": ("std::sync::RwLock", (240, 136, 62)),
    "parking_lot": ("parking_lot::RwLock", (88, 166, 255)),
}
THREADS = (1, 2, 4, 8, 16)


def cell(impl, metric, **want):
    want = {"impl": impl, **{k: str(v) for k, v in want.items()}}
    hits = [c for c in D["cells"] if "again" not in c and all(c.get(k) == v for k, v in want.items())]
    assert len(hits) == 1, (want, len(hits))
    return hits[0][metric]["median"]


def reads(impl, threads, work="flag"):
    return cell(impl, "ops_per_s", cmd="read", threads=threads, work=work, think_ns=0) / 1e6


def wait(impl, threads, q="p50"):
    return cell(impl, f"wait_{q}", cmd="write", threads=threads)


def ns(v):
    """The same rounding as summarise.py, with a real micro sign."""
    if v >= 1e6:
        return f"{v / 1e6:.2f} ms"
    return f"{v / 1e3:.1f} \u00b5s" if v >= 1e4 else f"{v / 1e3:.2f} \u00b5s" if v >= 1e3 else f"{v:.0f} ns"


def m(v):
    return f"{v:.2f}" if v < 10 else f"{v:.1f}"


class Canvas:
    def __init__(self, w=1500, h=788):
        self.w, self.h = w, h
        self.img = Image.new("RGB", (w, h), BG)
        self.d = ImageDraw.Draw(self.img)
        self.d.rounded_rectangle((12, 12, w - 12, h - 12), radius=12, fill=PANEL, outline=BORDER, width=2)

    def text(self, x, y, s, size, colour=FG, face=F_REG, anchor="la"):
        f = ImageFont.truetype(face, size)
        box = self.d.textbbox((x, y), s, font=f, anchor=anchor)
        assert box[0] >= 30 and box[1] >= 20 and box[2] <= self.w - 30 and box[3] <= self.h - 20, (s, box)
        self.d.text((x, y), s, font=f, fill=colour, anchor=anchor)

    def save(self, path):
        self.img.save(path, "WEBP", quality=90, method=6)
        print("wrote", path, self.img.size, os.path.getsize(path), "bytes")


def host():
    e = D["env"]
    n = max(c["ops_per_s"]["rounds"] for c in D["cells"])
    return f'{e["cpu"].split(",")[0]}, {e["os"]}, {" ".join(e["rustc"].split()[:2])}, parking_lot 0.12.5, median of {n} rounds'


def legend(c, y):
    x = 60
    for label, colour in LOCKS.values():
        c.d.rounded_rectangle((x, y, x + 26, y + 26), radius=4, fill=colour)
        c.text(x + 38, y + 13, label, 25, FG, F_MONO, "lm")
        x += 440


def header():
    c = Canvas()
    c.text(64, 50, "parking_lot vs std RwLock in Rust", 62, FG, F_BOLD)
    c.text(64, 130, "8 reader threads that do nothing but look up a flag in a HashMap under the lock", 28, MUTED)
    blocks = [
        (196, "Reads per second, all threads (million, higher is better)", {i: reads(i, 8) for i in LOCKS}, lambda v: f"{m(v)} M/s"),
        (442, "Median wait of a writer that comes once a millisecond (lower is better)", {i: wait(i, 8) for i in LOCKS}, ns),
    ]
    for y, title, values, fmt in blocks:
        c.text(64, y, title, 31, FG, F_BOLD)
        y += 54
        for i, (_, colour) in LOCKS.items():
            c.text(64, y + 32, i, 32, FG, F_MONO, "lm")
            w = max(10, 850 * values[i] / max(values.values()))
            c.d.rounded_rectangle((300, y, 300 + w, y + 64), radius=4, fill=colour)
            c.text(320 + w, y + 32, fmt(values[i]), 38, FG, F_BOLD, "lm")
            y += 80
    c.text(64, 712, host(), 24, MUTED)
    c.save(HEADER)


def throughput():
    c = Canvas()
    c.text(60, 40, "More readers do not mean more reads, with either lock", 40, FG, F_BOLD)
    legend(c, 106)
    for x0, work, title in ((60, "bare", "Empty critical section"), (790, "flag", "One HashMap lookup under the lock")):
        c.text(x0, 164, title, 28, FG, F_BOLD)
        c.text(x0, 202, "million read operations per second, all threads", 23, MUTED)
        y0, y1, width = 280, 640, 640
        top = max(reads(i, t, work) for i in LOCKS for t in THREADS)
        for g, t in enumerate(THREADS):
            x = x0 + 4 + g * 130
            for i, (_, colour) in LOCKS.items():
                v = reads(i, t, work)
                h = (y1 - y0) * v / top
                c.d.rounded_rectangle((x, y1 - h, x + 52, y1), radius=3, fill=colour)
                c.text(x + 26, y1 - h - 8, m(v), 21, FG, F_BOLD, "mb")
                x += 58
            c.text(x - 61, y1 + 12, str(t), 26, FG, F_BOLD, "ma")
        c.d.line((x0, y1, x0 + width, y1), fill=BORDER, width=2)
        c.text(x0 + width / 2, y1 + 46, "reader threads", 23, MUTED, anchor="ma")
    c.text(60, 732, host(), 22, MUTED)
    c.save(BODY.format("throughput"))


def writer():
    c = Canvas()
    c.text(60, 40, "How long a writer waits for the readers to let it in", 40, FG, F_BOLD)
    legend(c, 106)
    c.text(60, 156, "Median (bar) and p90 (line above it) of the wait for the write lock, log scale; one write due every millisecond", 24, MUTED)
    y0, y1, x0 = 236, 640, 150
    lo, hi = 1, math.log10(max(wait(i, t, "p90") for i in LOCKS for t in THREADS)) + 0.1
    y = lambda v: y1 - (y1 - y0) * (math.log10(v) - lo) / (hi - lo)
    for v, label in ((100, "100 ns"), (1e3, "1 \u00b5s"), (1e4, "10 \u00b5s"), (1e5, "100 \u00b5s"), (1e6, "1 ms")):
        if math.log10(v) < hi:
            c.d.line((x0, y(v), 1450, y(v)), fill=GRID, width=2)
            c.text(x0 - 12, y(v), label, 22, MUTED, anchor="rm")
    for g, t in enumerate((0, *THREADS)):
        x = x0 + 18 + g * 216
        for i, (_, colour) in LOCKS.items():
            v, p90 = wait(i, t), wait(i, t, "p90")
            c.d.rounded_rectangle((x, y(v), x + 86, y1), radius=3, fill=colour)
            c.d.line((x + 43, y(p90), x + 43, y(v)), fill=colour, width=4)
            c.d.line((x + 23, y(p90), x + 63, y(p90)), fill=colour, width=4)
            c.text(x + 43, y1 - 10, ns(v), 20, BG, F_BOLD, "mb")
            x += 94
        c.text(x - 98, y1 + 12, str(t), 26, FG, F_BOLD, "ma")
    c.d.line((x0, y1, 1450, y1), fill=BORDER, width=2)
    c.text((x0 + 1450) / 2, y1 + 46, "reader threads", 23, MUTED, anchor="ma")
    c.text(60, 732, host(), 22, MUTED)
    c.save(BODY.format("writer-wait"))


header()
throughput()
writer()
