#!/usr/bin/env python3
"""Draw the images of the post ai-sdlc-context-window-rot-coding-agent-pass-rate.

Usage: python3 scripts/context-window-rot/gen_images.py   (from the repo root)

ILLUSTRATIVE, NOT MEASURED. No agent run, log or benchmark stands behind any
value in this file. THREAD, FRESH and FILLERS were made up to show the shape the
post's hypothesis predicts, so the charts print no percentages and every image
carries the words "Illustrative, not measured". Do not quote these values.

Every text registers its box: a text that touches another text, a line, a bar
or the image margin stops the script.
"""
import os

from PIL import Image, ImageDraw, ImageFont

HEADER = "assets/img/headers/ai/ai-sdlc-context-window-rot-coding-agent-pass-rate.webp"
BODY = "assets/img/posts/ai/context-window-rot-{}.webp"
BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
REG = "/System/Library/Fonts/Supplemental/Arial.ttf"
BG, PANEL, GRID, AXIS = (13, 17, 23), (22, 27, 34), (44, 51, 60), (139, 148, 158)
FG, MUTED = (230, 237, 243), (176, 185, 194)
ORANGE, GREEN, BLUE, YELLOW = (240, 136, 62), (63, 185, 80), (88, 166, 255), (242, 204, 96)
STAMP = "Illustrative, not measured"

# Context sizes a reader could test. These are buckets of a design, not results.
BUCKETS = ["8K", "32K", "64K", "128K", "192K"]
# Illustrative, not measured: made-up heights, 0 = no patch passes, 1 = all pass.
THREAD = [0.86, 0.79, 0.68, 0.52, 0.41]
FRESH = [0.86] * 5  # flat: a fresh session holds no earlier work at any thread size
# Illustrative, not measured: made-up heights for one fixed context size.
FILLERS = [
    ("Relevant", "files only", 0.79, BLUE),
    ("Raw CI", "logs", 0.64, ORANGE),
    ("Old tool", "calls", 0.48, ORANGE),
    ("Unrelated", "files", 0.22, ORANGE),
]
S = 3  # drawn at three times the size, then scaled down for smooth edges


def overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


class Canvas:
    def __init__(self, w, h):
        self.w, self.h, self.taken, self.grid = w, h, [], []
        self.img = Image.new("RGB", (w * S, h * S), BG)
        self.d = ImageDraw.Draw(self.img)

    def take(self, box, what):
        for other, name in self.taken:
            assert not overlap(box, other), f"{what!r} overlaps {name!r}"
        self.taken.append((box, what))

    def rect(self, box, fill=None, outline=None, r=0, what=None):
        """Draw a box; a `what` marks it as something no text may touch."""
        if what:
            self.take(box, what)
        self.d.rounded_rectangle([v * S for v in box], radius=r * S, fill=fill, outline=outline, width=2 * S)

    def text(self, x, y, s, size, colour=FG, face=REG, anchor="la"):
        f = ImageFont.truetype(face, size * S)
        box = [v / S for v in self.d.textbbox((x * S, y * S), s, font=f, anchor=anchor)]
        assert box[0] >= 24 and box[1] >= 20 and box[2] <= self.w - 24 and box[3] <= self.h - 20, (s, box)
        for gy, xa, xb in self.grid:  # bars may cross a grid line, text may not
            assert not overlap(box, (xa, gy - 2, xb, gy + 2)), f"{s!r} lies on a grid line"
        self.take((box[0] - 4, box[1] - 4, box[2] + 4, box[3] + 4), s)
        # Draw from the checked box, so what was checked is what is drawn.
        left, top = self.d.textbbox((0, 0), s, font=f, anchor="la")[:2]
        self.d.text((box[0] * S - left, box[1] * S - top), s, font=f, fill=colour, anchor="la")
        return box

    def line(self, pts, colour, width, what=None):
        self.d.line([(x * S, y * S) for x, y in pts], fill=colour, width=width * S, joint="curve")
        if what:  # registered in short pieces, so a slope does not block its whole bounding box
            for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
                self.taken.append(((min(xa, xb) - 6, min(ya, yb) - 6, max(xa, xb) + 6, max(ya, yb) + 6), what))

    def stamp(self, right, top, size):
        f = ImageFont.truetype(BOLD, size * S)
        w = self.d.textlength(STAMP, font=f) / S
        self.d.rounded_rectangle([(right - w - 36) * S, top * S, right * S, (top + size + 26) * S],
                                 radius=8 * S, outline=YELLOW, width=3 * S)
        self.text(right - 18, top + (size + 26) / 2, STAMP, size, YELLOW, BOLD, "rm")

    def save(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.img.resize((self.w, self.h), Image.LANCZOS).save(path, "WEBP", lossless=True, method=6)
        print(path, self.w, self.h, os.path.getsize(path), "bytes")


def curve(xs, ys, steps=24):
    """Catmull-Rom through the points; a smooth sketch, with no markers that would look like data."""
    p = [(xs[0], ys[0]), *zip(xs, ys), (xs[-1], ys[-1])]
    out = []
    for a, b, c, d in zip(p, p[1:], p[2:], p[3:]):
        for i in range(steps):
            t = i / steps
            out.append(tuple(0.5 * (2 * b[k] + (c[k] - a[k]) * t + (2 * a[k] - 5 * b[k] + 4 * c[k] - d[k]) * t * t
                                    + (3 * b[k] - a[k] - 3 * c[k] + d[k]) * t ** 3) for k in (0, 1)))
    return out + [(xs[-1], ys[-1])]


def frame(c, title, sub, x0, x1, y0, y1):
    c.stamp(c.w - 40, 34, 30)
    c.text(40, 112, title, 42, FG, BOLD)
    c.text(40, 172, sub, 30, MUTED)
    c.rect((x0, y0, x1, y1), fill=PANEL)
    for i in range(1, 4):
        y = y0 + (y1 - y0) * i / 4
        c.line([(x0, y), (x1, y)], GRID, 1)
        c.grid.append((y, x0, x1))
    c.line([(x0, y0), (x0, y1), (x1, y1)], AXIS, 3)
    c.text(x0 - 18, y0 + 4, "all pass", 28, MUTED, anchor="rt")
    c.text(x0 - 18, y1 - 4, "none pass", 28, MUTED, anchor="rb")


def pass_rate():
    c = Canvas(1200, 800)
    x0, x1, y0, y1 = 190, 1160, 236, 660
    frame(c, "The guess: a long thread fails more often", "Share of tasks whose first patch passes the test (pass@1)",
          x0, x1, y0, y1)
    xs = [x0 + 60 + i * (x1 - x0 - 120) / 4 for i in range(5)]
    for values, colour, name in ((FRESH, GREEN, "fresh line"), (THREAD, ORANGE, "thread line")):
        c.line(curve(xs, [y1 - v * (y1 - y0) for v in values]), colour, 7, name)
    c.text(xs[4], 244, "Fresh session, same task", 32, GREEN, BOLD, "ra")
    c.text(xs[4], 510, "One growing thread", 32, ORANGE, BOLD, "ra")
    for x, b in zip(xs, BUCKETS):
        c.text(x, y1 + 18, b, 30, MUTED, anchor="ma")
    c.text((x0 + x1) / 2, y1 + 72, "Tokens in the growing thread when it writes the patch", 30, MUTED, anchor="ma")
    c.save(BODY.format("pass-rate"))


def fillers():
    c = Canvas(1200, 800)
    x0, x1, y0, y1 = 190, 1160, 236, 630
    frame(c, "The guess: what fills the window matters", "Pass@1 at one fixed context size, by what the filler is",
          x0, x1, y0, y1)
    step = (x1 - x0) / 4
    for i, (a, b, v, colour) in enumerate(FILLERS):
        x = x0 + step * (i + 0.5)
        c.rect((x - 65, y1 - v * (y1 - y0), x + 65, y1 - 2), fill=colour, what=f"bar {a}")
        c.text(x, y1 + 18, a, 30, FG, anchor="ma")
        c.text(x, y1 + 54, b, 30, FG, anchor="ma")
    c.text((x0 + x1) / 2, y1 + 108, "Same number of tokens in every bar", 30, MUTED, anchor="ma")
    c.save(BODY.format("what-fills-window"))


def header():
    c = Canvas(1500, 788)
    c.text(70, 70, "Context-window rot", 84, FG, BOLD)
    c.text(70, 178, "A hypothesis, and how to measure it", 44, MUTED)
    x0, h = 70, 84

    def row(y, label, colour, blocks):
        c.text(x0, y, label, 36, colour, BOLD)
        x = x0
        for w, kind in blocks:
            fill = {"task": BLUE, "old": (92, 62, 40), "patch": colour}[kind]
            c.rect((x, y + 56, x + w - 6, y + 56 + h), fill=fill, r=6, what=kind)
            x += w

    row(278, "Arm A: one growing thread", ORANGE, [(145, "old")] * 7 + [(150, "task"), (150, "patch")])
    row(468, "Arm B: fresh session, same task", GREEN, [(150, "task"), (150, "patch")])
    x = x0
    for colour, name in (((92, 62, 40), "earlier steps"), (BLUE, "test and files"), (ORANGE, "patch, arm A"),
                         (GREEN, "patch, arm B")):
        c.rect((x, 672, x + 30, 702), fill=colour, r=4, what="key")
        x = c.text(x + 44, 687, name, 30, MUTED, anchor="lm")[2] + 36
    c.stamp(1430, 660, 28)
    c.save(HEADER)


if __name__ == "__main__":
    pass_rate()
    fillers()
    header()
