#!/usr/bin/env python3
"""Draw the post's images from the recorded data. Needs Pillow and the macOS fonts.

    python3 scripts/go-goroutine-leak-profile/gen_images.py            # writes into assets/img/
    python3 scripts/go-goroutine-leak-profile/gen_images.py --png DIR  # PNG copies, to look at
"""
import csv
import os
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DATA = os.path.join(ROOT, "scripts/data/go-goroutine-leak-profile")
SLUG = "go-goroutine-leak-profile-test-gate"
BG, PANEL, BORDER = "#0d1117", "#161b22", "#30363d"
TEXT, MUTED, BLUE, RED, ORANGE, GREEN = "#e6edf3", "#9aa4af", "#58a6ff", "#f85149", "#f0883e", "#3fb950"
FONTS = "/System/Library/Fonts/"
S = 2


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.im = Image.new("RGB", (w * S, h * S), BG)
        self.d = ImageDraw.Draw(self.im)

    def box(self, x, y, w, h, color, r=0, border=None):
        self.d.rounded_rectangle([x * S, y * S, (x + w) * S, (y + h) * S], r * S, fill=color, outline=border, width=S)

    def line(self, pts, color, w=1):
        self.d.line([(x * S, y * S) for x, y in pts], fill=color, width=round(w * S), joint="curve")

    def text(self, x, y, s, size=22, color=TEXT, bold=False, mono=False, anchor="l"):
        font = (ImageFont.truetype(FONTS + "Menlo.ttc", size * S) if mono else
                ImageFont.truetype(FONTS + "HelveticaNeue.ttc", size * S, index=1 if bold else 0))
        self.d.text((x * S, y * S), s, font=font, fill=color, anchor=anchor + "s")
        return font.getlength(s) / S

    def save(self, sub, png):
        im = self.im.resize((self.w, self.h), Image.LANCZOS)
        if png:
            return im.save(os.path.join(png, (sub or "header") + ".png"))
        path = os.path.join(ROOT, "assets/img", "posts" if sub else "headers", "languages", SLUG + ("-" + sub if sub else "") + ".webp")
        im.save(path, quality=88, method=6)


def load(name):
    with open(os.path.join(DATA, name)) as f:
        return f.read()


def table(name):
    lines = [l for l in load(name).splitlines() if not l.startswith("#")]
    return list(csv.DictReader(lines, delimiter="\t"))


def header(shapes):
    stuck = [s for s in shapes if s["stuck"] == "true"]
    found = [s for s in stuck if s["after_gc"] == s["runs"]]
    c = Canvas(1600, 840)            # wide side margins: the home page crops the sides
    c.box(0, 0, 1600, 8, BLUE)
    c.text(150, 112, "GO 1.27, HANDS-ON", 28, BLUE, bold=True)
    c.text(150, 200, "Make go test fail", 72, bold=True)
    c.text(150, 284, "on a leaked goroutine", 72, bold=True)
    c.text(150, 346, "The new goroutineleak profile as a test gate, and the leaks it cannot see", 29, MUTED)
    c.box(150, 392, 1300, 150, PANEL, 10, BORDER)
    c.text(180, 442, "leakgate: 1 leaked goroutine(s)", 27, RED, mono=True)
    c.text(180, 482, "goroutine 22 [chan send (leaked)]:", 27, TEXT, mono=True)
    c.text(180, 522, "leakprofile/quote.Price.func1()", 27, TEXT, mono=True)
    c.text(150, 610, f"{len(stuck)} kinds of stuck goroutine", 30, bold=True)
    w = 1300 / len(stuck)
    for i in range(len(stuck)):
        c.box(150 + i * w, 636, w - 12, 64, GREEN if i < len(found) else RED, 6)
    c.text(150, 752, f"{len(found)} reported", 30, GREEN, bold=True)
    c.text(1438, 752, f"{len(stuck) - len(found)} never reported", 30, RED, bold=True, anchor="r")
    return c


def terminal(lines):
    c = Canvas(1500, 90 + 34 * len(lines) + 16)
    c.box(20, 16, 1460, c.h - 32, PANEL, 8, BORDER)
    for i, col in enumerate((RED, ORANGE, GREEN)):
        c.box(44 + i * 26, 34, 14, 14, col, 7)
    for i, s in enumerate(lines):
        s = s.replace("\t", "    ")
        color = BLUE if s.startswith("$") else GREEN if s.startswith("ok") else RED if s.startswith(("FAIL", "leakgate")) or "(leaked)" in s else TEXT
        c.text(48, 96 + i * 34, s, 22, color, mono=True)
    return c


LABELS = {
    "timeout-sender": "Sends a result after the caller gave up",
    "range-no-close": "Ranges over a channel nobody closes",
    "waitgroup-missing-done": "WaitGroup.Wait with a missing Done",
    "mutex-never-unlocked": "Locks a mutex that was never unlocked",
    "ctx-no-cancel": "Waits on a context whose cancel was dropped",
    "nil-channel": "Receives from a nil channel",
    "global-channel": "Sends on a package-level channel",
    "registry-map": "Waits on a channel kept in a global map",
    "live-struct-field": "Waits on a channel a live goroutine holds",
    "ticker-loop": "Ticker loop that is never stopped",
    "sleep-loop": "time.Sleep loop with no exit",
    "network-read": "Network read with no deadline",
    "healthy-worker": "Worker the program still uses",
    "finishes-late": "Slow goroutine that will finish",
}


def matrix(shapes):
    c = Canvas(1500, 1010)
    c.text(60, 62, "Which check notices which goroutine?", 32, bold=True)
    c.text(60, 102, f"{shapes[0]['runs']} processes per cell, all with the same answer. The leak profile is taken after a runtime.GC().", 22, MUTED)
    cols = [(800, "Leak profile"), (1070, "synctest"), (1340, "Goroutine count")]
    for x, name in cols:
        c.text(x, 160, name, 23, bold=True, anchor="m")
    y = 180
    for s in shapes:
        if s["shape"] in ("timeout-sender", "healthy-worker"):
            good = s["shape"] == "healthy-worker"
            c.text(60, y + 28, "Healthy: should stay quiet" if good else "Stuck: should be reported", 21, BLUE, bold=True)
            y += 42
        runs = int(s["runs"])
        stuck = s["stuck"] == "true"
        kind, n = s["synctest"].split(":")
        assert int(n) == runs and int(s["after_gc"]) in (0, runs) and int(s["count"]) == runs, s
        c.box(40, y, 1420, 46, PANEL, 6, BORDER)
        c.text(60, y + 31, LABELS[s["shape"]], 22)
        cells = [("reported" if int(s["after_gc"]) else "quiet", bool(int(s["after_gc"]))),
                 ({"deadlock": "reported", "timeout": "test timeout"}[kind], True), ("reported", True)]
        for (x, _), (word, noticed) in zip(cols, cells):
            c.text(x, y + 31, word, 22, GREEN if noticed == stuck else RED, bold=True, anchor="m")
        y += 52
    c.text(60, y + 34, "Green: the right answer. Red: a missed leak or a false alarm.", 21, MUTED)
    return c


def mutex(tiny):
    rows = {r["variant"]: r for r in tiny}
    c = Canvas(1500, 700)
    c.text(60, 62, "Why a leaked mutex can hide", 32, bold=True)
    c.text(60, 102, "The garbage collector keeps or frees whole blocks. Go packs small values without pointers into shared 16-byte blocks.", 22, MUTED)
    cases = [("bare mutex next to a live int32", "Mutex shares its block with a value in use",
              [("live int32", 4, GREEN), ("free", 4, BORDER), ("leaked mutex, 8 bytes", 8, RED)],
              "The live value keeps the block, so the mutex looks reachable."),
             ("mutex padded to 16 bytes", "Mutex fills a block of its own",
              [("leaked mutex, 8 bytes", 8, RED), ("padding, 8 bytes", 8, BORDER)],
              "Nothing else keeps the block, so the leak shows.")]
    for k, (key, title, parts, why) in enumerate(cases):
        r = rows[key]
        y = 136 + k * 272
        c.box(40, y, 1420, 252, PANEL, 8, BORDER)
        c.text(64, y + 44, title, 25, bold=True)
        got, of = int(r["reported_after_gc"]), int(r["goroutines_leaked"])
        c.text(1436, y + 44, f"reported in {got} of {of} runs", 24, GREEN if got == of else RED, bold=True, anchor="r")
        x = 64
        for label, size, color in parts:
            w = 1372 * size / 16
            c.box(x, y + 74, w - 6, 92, BG, 6, color)
            c.text(x + w / 2 - 3, y + 128, label, 23, TEXT if color != BORDER else MUTED, anchor="m")
            x += w
        c.text(64, y + 216, why, 22, MUTED)
    return c


def main():
    png = sys.argv[2] if sys.argv[1:2] == ["--png"] else None
    shapes = table("shapes.tsv")
    for sub, c in (("", header(shapes)), ("demo", terminal(load("demo.txt").rstrip("\n").split("\n"))),
                   ("matrix", matrix(shapes)), ("mutex", mutex(table("tiny.tsv")))):
        c.save(sub, png)
        print(sub or "header", c.w, c.h, file=sys.stderr)


if __name__ == "__main__":
    main()
