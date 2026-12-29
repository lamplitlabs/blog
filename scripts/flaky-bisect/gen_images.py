#!/usr/bin/env python3
"""Draw the post's images from the recorded data. Needs Pillow and the macOS fonts.

    python3 scripts/flaky-bisect/gen_images.py            # writes into assets/img/
    python3 scripts/flaky-bisect/gen_images.py --png DIR  # PNG copies, to look at
"""
import json
import os
import random
import sys

from PIL import Image, ImageDraw, ImageFont

from flakebisect import next_commit, update

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DATA = os.path.join(ROOT, "scripts/data/flaky-bisect")
SLUG = "git-bisect-flaky-test-find-breaking-merge-measured"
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
        path = os.path.join(ROOT, "assets/img", "posts" if sub else "headers", "ai", SLUG + ("-" + sub if sub else "") + ".webp")
        im.save(path, quality=88, method=6)


def bars(c, row, x, y, w, h, top, color):
    """How often each of the 48 changes was named. The last one is the right answer."""
    n = row["commits"]
    step = w / n
    c.line([(x, y + h), (x + w, y + h)], BORDER, 2)
    for i in range(1, n + 1):
        v = row["positions"].get(str(i), 0)
        if v:
            bh = max(4, h * v / top)
            c.box(x + (i - 1) * step + 2, y + h - bh, step - 4, bh, GREEN if i == n else color, 2)


def header(replay):
    c = Canvas(1600, 840)            # wide side margins: the home page crops the sides
    c.box(0, 0, 1600, 8, BLUE)
    c.text(150, 112, "AI-NATIVE SDLC, HANDS-ON", 28, BLUE, bold=True)
    c.text(150, 200, "Find the merge that broke main", 68, bold=True)
    c.text(150, 280, "when the test is flaky", 68, bold=True)
    row = next(r for r in replay if r["method"] == "git bisect run" and r["flake"] == 20)
    c.text(150, 346, f"{row['trials']} runs of git bisect on the same {row['commits']} changes, with a test that fails 1 time in 5 for no reason", 28, MUTED)
    bars(c, row, 150, 400, 1300, 330, 32, RED)
    c.text(1450, 780, f"right answer: {row['right']} of {row['trials']}", 30, GREEN, bold=True, anchor="r")
    c.text(150, 780, f"{row['different_answers'] - 1} wrong changes named", 30, RED, bold=True)
    return c


def replayed(replay):
    c = Canvas(1500, 900)
    c.text(60, 62, "Which change gets the blame?", 32, bold=True)
    c.text(60, 102, "100 searches each over the same 48 changes to this blog. The rule fails 20% of the time for no reason.", 22, MUTED)
    names = {"git bisect run": "git bisect run", "git bisect run, 5 tries": "git bisect run, up to 5 tries per change", "flakebisect.py": "flakebisect.py"}
    for k, row in enumerate(r for r in replay if r["flake"] == 20):
        y = 134 + k * 236
        c.box(40, y, 1420, 220, PANEL, 8, BORDER)
        c.text(64, y + 38, names[row["method"]], 24, bold=True)
        c.text(1436, y + 38, f"right {row['right']} of {row['trials']}, {row['mean_runs']} test runs on average", 22, GREEN if row["right"] > 90 else RED, anchor="r")
        bars(c, row, 64, y + 56, 1372, 144, 100, RED)
    c.text(64, 872, "older changes", 20, MUTED)
    c.text(1436, 872, "the merge that broke it", 20, GREEN, anchor="r")
    return c


def strategies(sim):
    c = Canvas(1500, 860)
    c.text(60, 62, "How often is the right commit found?", 32, bold=True)
    c.text(60, 102, "64 commits, 2,000 simulated searches per point.", 22, MUTED)
    lines = [("bisect", "git bisect", RED), ("retry-5", "a pass in 5 tries is good", ORANGE), ("repeat-5", "a fail in 5 tries is bad", BLUE), ("flakebisect", "flakebisect.py", GREEN)]
    panels = [("Good commits sometimes fail", "How often a good commit fails. The bug always fails.",
               lambda r: r["group"].startswith(("flaky",)), "flake", [0, .1, .2, .3, .5], lambda v: v / .5),
              ("The bug sometimes passes", "How often the bug shows. Good commits never fail.",
               lambda r: r["flake"] == 0, "shows", [1.0, .9, .7, .5, .3, .2], lambda v: (1 - v) / .8)]
    for k, (title, sub, keep, key, ticks, pos) in enumerate(panels):
        x, y, w, h = 120 + k * 720, 230, 600, 460
        c.text(x, 164, title, 25, bold=True)
        c.text(x, 196, sub, 20, MUTED)
        for g in (0, 25, 50, 75, 100):
            gy = y + h - h * g / 100
            c.line([(x, gy), (x + w, gy)], BORDER)
            c.text(x - 12, gy + 7, f"{g}%", 19, MUTED, anchor="r")
        for t in ticks:
            c.text(x + w * pos(t), y + h + 32, f"{t:.0%}", 19, MUTED, anchor="m")
        for s, _, col in lines:
            pts = sorted((x + w * pos(r[key]), y + h - h * r["right"] / r["trials"]) for r in sim
                         if keep(r) and r["strategy"] == s and r["commits"] == 64 and r["burst"] == 1)
            c.line(pts, col, 4)
            for px, py in pts:
                c.d.ellipse([(px - 6) * S, (py - 6) * S, (px + 6) * S, (py + 6) * S], fill=col)
    x = 120
    for _, label, col in lines:
        c.box(x, 780, 26, 26, col, 4)
        x += 38 + c.text(x + 38, 801, label, 22) + 44
    return c


def belief():
    """One search, drawn after some of its runs: 48 commits, the first bad one is 31, a 20% flake."""
    rng, n, culprit = random.Random(4), 48, 31
    b, states, runs = [1 / n] * n, [], []
    while max(b) < .99:
        i = next_commit(b, .2, .001)
        failed = i + 1 >= culprit or rng.random() < .2
        states.append((b, i, failed))
        runs.append((i + 1, failed))
        b = update(b, i, failed, .2, .001)
    lied = [k for k, (i, f) in enumerate(runs) if f and i < culprit]
    print("belief search:", runs, "false fails at runs", [k + 1 for k in lied], file=sys.stderr)
    c = Canvas(1500, 900)
    c.text(60, 62, "One search, step by step", 32, bold=True)
    c.text(60, 102, f"48 commits; number {culprit} is the first bad one. Bars: how likely each commit is to be the culprit.", 22, MUTED)
    picks = [1, lied[0] + 1 if lied else 3, len(runs) // 2 + 1, len(runs)]
    for k, done in enumerate(sorted(set(picks))):
        after = states[done][0] if done < len(states) else b
        i, failed = runs[done - 1]
        y = 130 + k * 188
        c.box(40, y, 1420, 176, PANEL, 8, BORDER)
        c.text(64, y + 36, f"After run {done}", 23, bold=True)
        note = f"commit {i} " + ("failed" if failed else "passed") + (", but it is good: a flake" if failed and i < culprit else "")
        c.text(210, y + 36, note, 21, RED if failed else GREEN)
        c.text(1436, y + 36, f"most likely: commit {after.index(max(after)) + 1}, {max(after):.0%}", 21, MUTED, anchor="r")
        step = 1372 / n
        c.line([(64, y + 160), (1436, y + 160)], BORDER, 2)
        for j, v in enumerate(after):
            bh = 108 * v / max(after)
            if bh >= 1:
                c.box(64 + j * step + 3, y + 160 - bh, step - 6, bh, GREEN if j + 1 == culprit else BLUE, 2)
    return c


def terminal(lines):
    c = Canvas(1500, 90 + 34 * len(lines) + 16)
    c.box(20, 16, 1460, c.h - 32, PANEL, 8, BORDER)
    for i, col in enumerate((RED, ORANGE, GREEN)):
        c.box(44 + i * 26, 34, 14, 14, col, 7)
    c.text(750, 48, "sh scripts/flaky-bisect/demo.sh", 19, MUTED, mono=True, anchor="m")
    for i, s in enumerate(lines):
        right = s.endswith("change 41") and not s.startswith("$")
        c.text(48, 96 + i * 34, s, 22, BLUE if s.startswith("$") else GREEN if right else RED if "first bad" in s else TEXT, mono=True)
    return c


def main():
    png = sys.argv[2] if sys.argv[1:2] == ["--png"] else None
    load = lambda name: open(os.path.join(DATA, name)).read()
    replay, sim = json.loads(load("replay.json")), json.loads(load("simulation.json"))
    for sub, c in (("", header(replay)), ("demo", terminal(load("demo.txt").rstrip("\n").split("\n"))), ("replay", replayed(replay)),
                   ("belief", belief()), ("strategies", strategies(sim))):
        c.save(sub, png)
        print(sub or "header", c.w, c.h, file=sys.stderr)


if __name__ == "__main__":
    main()
