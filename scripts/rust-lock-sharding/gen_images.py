#!/usr/bin/env python3
"""Draw the images of the post rust-rwlock-vs-sharded-cache-p99.

Usage: python3 scripts/rust-lock-sharding/gen_images.py

Reads scripts/data/rust-lock-sharding/summary.json (summarise.py); no measured
value is typed in here. Header 1600x840, body figures 1500x788, both 40:21,
the ratio of the theme's preview box. Text that would leave the image or run
into its right margin stops the script.
"""
import json
import math
import os

from PIL import Image, ImageDraw, ImageFont

D = json.load(open("scripts/data/rust-lock-sharding/summary.json"))
HEADER = "assets/img/headers/performance/rust-rwlock-vs-sharded-cache-p99.webp"
BODY = "assets/img/posts/performance/rust-lock-sharding-{}.webp"
F_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
F_REG = "/System/Library/Fonts/Supplemental/Arial.ttf"
F_MONO = "/System/Library/Fonts/Menlo.ttc"
BG, PANEL, BORDER, GRID = (13, 17, 23), (22, 27, 34), (48, 54, 61), (40, 46, 54)
FG, MUTED = (230, 237, 243), (160, 169, 178)
IMPLS = {
    "rwlock": ("one RwLock", (248, 81, 73)),
    "mutex": ("one Mutex", (240, 136, 62)),
    "sharded-mutex": ("32 x Mutex", (88, 166, 255)),
    "sharded-rwlock": ("32 x RwLock", (63, 185, 80)),
}


def cell(impl, metric, **want):
    want = {"impl": impl, **{k: str(v) for k, v in want.items()}}
    hits = [c for c in D["cells"] if all(c.get(k) == v for k, v in want.items())]
    assert len(hits) == 1, want
    return hits[0][metric]["median"]


def closed(impl, metric, threads=12, think=0):
    return cell(impl, metric, cmd="closed", threads=threads, think_ns=think, keys="uniform", writes_per_1000=18)


def us(v):
    return f"{v:.2f}" if v < 10 else f"{v:.1f}" if v < 100 else f"{v:,.0f}"


class Canvas:
    def __init__(self, w, h):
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
    rounds = len(D["cells"][0]["ops_per_s"]["rounds"])
    return f'{e["cpu"].split(",")[0]}, {e["os"]}, {" ".join(e["rustc"].split()[:2])}, median of {rounds} rounds'


def header():
    c = Canvas(1600, 840)
    c.text(70, 58, "Arc<RwLock<HashMap<String, Arc<ToolSchema>>>>", 28, (222, 165, 132), F_MONO)
    c.text(70, 108, "Rust RwLock vs a sharded cache", 66, FG, F_BOLD)
    c.text(70, 200, "p99 of one lookup, 12 threads flat out, 1.8% writes (microseconds, lower is better)", 30, MUTED)
    top = max(closed(i, "read_p99") for i in IMPLS)
    y = 272
    for i, (label, colour) in IMPLS.items():
        v = closed(i, "read_p99")
        c.text(70, y + 32, label, 34, anchor="lm")
        w = max(14, 1010 * v / top)
        c.d.rounded_rectangle((310, y, 310 + w, y + 64), radius=4, fill=colour)
        c.text(330 + w, y + 32, f"{us(v / 1000)} \u00b5s", 38, FG, F_BOLD, "lm")
        y += 88
    p = [cell(i, "get_p99", cmd="paced", rps=500) / 1000 for i in IMPLS]
    c.text(70, 652, "At 500 lookups a second the choice does not show:", 36, FG, F_BOLD)
    c.text(70, 702, f"p99 is {us(min(p))} to {us(max(p))} \u00b5s with any of the four.", 36, FG, F_BOLD)
    c.text(70, 768, host(), 26, MUTED)
    c.save(HEADER)


def legend(c, y):
    x = 60
    for label, colour in IMPLS.values():
        c.d.rounded_rectangle((x, y, x + 26, y + 26), radius=5, fill=colour)
        c.text(x + 38, y + 13, label, 25, anchor="lm")
        x += 260


def threads_chart():
    c = Canvas(1500, 788)
    c.text(60, 40, "More threads: one lock gets slower, 32 RwLocks keep the tail flat", 36, FG, F_BOLD)
    legend(c, 100)
    ts = (1, 2, 4, 8, 12, 16)

    def panel(x0, title, metric, scale, y_of, ticks, fmt):
        x1, y0, y1 = x0 + 560, 220, 650
        c.text(x0 - 60, 160, title, 26, FG, F_BOLD)
        for t in ticks:
            y = y1 - (y1 - y0) * y_of(t)
            c.d.line((x0, y, x1, y), fill=GRID, width=2)
            c.text(x0 - 12, y, f"{t:g}", 22, MUTED, anchor="rm")
        xs = [x0 + 25 + k * (x1 - x0 - 50) / (len(ts) - 1) for k in range(len(ts))]
        for x, t in zip(xs, ts):
            c.text(x, y1 + 14, str(t), 24, MUTED, anchor="ma")
        ends = []
        for i, (_, colour) in IMPLS.items():
            vs = [closed(i, metric, threads=t) / scale for t in ts]
            pts = [(x, y1 - (y1 - y0) * y_of(v)) for x, v in zip(xs, vs)]
            c.d.line(pts, fill=colour, width=5, joint="curve")
            for x, y in pts:
                c.d.ellipse((x - 7, y - 7, x + 7, y + 7), fill=colour)
            ends.append([pts[-1][1], fmt(vs[-1]), colour])
        ends.sort(key=lambda e: e[0])
        for a, b in zip(ends, ends[1:]):  # keep the end labels 26 px apart
            if b[0] - a[0] < 26:
                a[0] -= (26 - (b[0] - a[0])) / 2
                b[0] = a[0] + 26
        for y, label, colour in ends:
            c.text(x1 - 12, y, label, 24, colour, F_BOLD, "lm")
        c.text((x0 + x1) / 2, y1 + 46, "threads", 24, MUTED, anchor="ma")

    panel(120, "Cache operations, million per second", "ops_per_s", 1e6, lambda v: v / 25, (0, 5, 10, 15, 20, 25), us)
    panel(810, "Lookup p99, \u00b5s (log scale)", "read_p99", 1e3, lambda v: (math.log10(v) + 1) / 3.3,
          (0.1, 1, 10, 100), us)
    c.text(60, 734, f"1.8% writes, no pause between operations. {host()}", 22, MUTED)
    c.save(BODY.format("threads"))


def pause_chart():
    c = Canvas(1500, 788)
    c.text(60, 40, "Give the threads other work and the single RwLock catches up", 36, FG, F_BOLD)
    legend(c, 100)
    c.text(60, 152, "Lookup p99 in \u00b5s on a log scale, 12 threads, by work between two cache operations", 24, MUTED)
    groups = [(f"{t} \u00b5s" if t else "none", lambda i, t=t: closed(i, "read_p99", think=t * 1000) / 1000)
              for t in (0, 1, 10, 100)]
    groups.append(("500 lookups/s", lambda i: cell(i, "get_p99", cmd="paced", rps=500) / 1000))
    y0, y1 = 240, 640
    h = lambda v: (y1 - y0) * (math.log10(v) + 0.5) / 3
    for t in (1, 10, 100):
        c.d.line((100, y1 - h(t), 1450, y1 - h(t)), fill=GRID, width=2)
        c.text(88, y1 - h(t), str(t), 22, MUTED, anchor="rm")
    for g, (name, value) in enumerate(groups):
        x = 116 + g * 270
        for i, (_, colour) in IMPLS.items():
            v = value(i)
            c.d.rounded_rectangle((x, y1 - h(v), x + 52, y1), radius=4, fill=colour)
            c.text(x + 26, y1 - h(v) - 8, us(v), 20, FG, F_BOLD, "mb")
            x += 60
        c.text(x - 124, y1 + 14, name, 25, FG, F_BOLD, "ma")
    c.d.line((100, y1, 1450, y1), fill=BORDER, width=2)
    c.text(60, 734, f"1.8% writes; the last group is a fixed rate. {host()}", 22, MUTED)
    c.save(BODY.format("pause"))


header()
threads_chart()
pause_chart()
