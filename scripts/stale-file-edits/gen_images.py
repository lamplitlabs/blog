#!/usr/bin/env python3
"""Draw the post's images from the recorded data: python3 gen_images.py"""
import json
import pathlib
import statistics

from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA = ROOT / "scripts/data/stale-file-edits"
SLUG = "stale-file-edits-coding-agents-measured"
BG, PANEL, BORDER = "#0d1117", "#161b22", "#30363d"
TEXT, MUTED, BLUE, RED, GREEN, GREY = "#e6edf3", "#9aa4af", "#58a6ff", "#f85149", "#3fb950", "#6e7681"
S = 2
NAMES = {"whole_file": "Write the whole file", "line_numbers": "Replace line numbers", "search_min": "Search and replace",
         "search_3": "Search, 3 lines around", "git_apply": "git apply", "merge_file": "git merge-file"}


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.im = Image.new("RGB", (w * S, h * S), BG)
        self.d = ImageDraw.Draw(self.im)

    def text(self, x, y, s, size=24, color=TEXT, bold=False, mono=False, anchor="ls"):
        name = "/System/Library/Fonts/Menlo.ttc" if mono else f"/System/Library/Fonts/Supplemental/Arial{' Bold' if bold else ''}.ttf"
        font = ImageFont.truetype(name, size * S)
        box = self.d.textbbox((x * S, y * S), s, font=font, anchor=anchor)
        if box[0] < 0 or box[2] > self.w * S:
            raise ValueError(f"text runs off the image: {s!r}")
        self.d.text((x * S, y * S), s, font=font, fill=color, anchor=anchor)

    def box(self, x, y, w, h, color, r=6, outline=None):
        if w > 0:
            self.d.rounded_rectangle([x * S, y * S, (x + w) * S, (y + h) * S], min(r, w / 2) * S, fill=color, outline=outline, width=S)

    def save(self, kind, suffix=""):
        path = ROOT / "assets/img" / kind / "ai" / f"{SLUG}{suffix}.webp"
        self.im.resize((self.w, self.h), Image.LANCZOS).save(path, quality=90)
        print(path.relative_to(ROOT), path.stat().st_size)


def legend(c, x, y, items):
    for color, label, width in items:
        c.box(x, y - 18, 22, 22, color, 4)
        c.text(x + 32, y, label, 22, MUTED)
        x += width


def header(s):
    c = Canvas(1600, 840)
    c.box(0, 0, 1600, 8, BLUE, 0)
    c.text(80, 112, "AI-NATIVE SDLC, HANDS-ON", 28, BLUE, bold=True)
    c.text(80, 196, "The file changed after", 68, bold=True)
    c.text(80, 274, "your agent read it", 68, bold=True)
    c.text(80, 330, f"{s['cases']:,} real edits written onto a newer version of the file", 28, MUTED)
    legend(c, 80, 388, [(GREEN, "same as the real merge", 300), (RED, "different, and no error", 300), (GREY, "refused", 200)])
    for i, (m, name) in enumerate(NAMES.items()):
        y, x = 418 + i * 66, 470
        c.text(80, y + 35, name, 29)
        for k, color in (("same", GREEN), ("differs", RED), ("refused", GREY)):
            w = 900 * s["all"][m][k] / s["cases"]
            c.box(x, y, w, 48, color, 0)
            x += w
        c.text(1520, y + 35, f"{s['all'][m]['differs'] / s['cases']:.1%}", 29, RED, bold=True, anchor="rs")
    return c


def demo():
    c = Canvas(1500, 760)
    c.text(50, 60, "One stale edit, four results", 34, bold=True)
    c.text(50, 98, "The agent wants timeout = 60. After it read the file, someone added the region line on top.", 23, MUTED)

    def panel(x, y, w, title, lines, note, color):
        c.box(x, y, w, 270, PANEL, 10, color)
        c.text(x + 24, y + 42, title, 24, color if color != BORDER else TEXT, bold=True)
        for i, (line, col) in enumerate(lines):
            c.text(x + 24, y + 88 + i * 34, line, 22, col, mono=True)
        c.text(x + 24, y + 244, note, 21, MUTED)
    region, retries, old, new, debug = ("region = 'eu'", TEXT), ("retries = 3", TEXT), ("timeout = 30", TEXT), ("timeout = 60", GREEN), ("debug = False", TEXT)
    panel(50, 130, 450, "What the agent read", [retries, old, debug], "Three lines", BORDER)
    panel(525, 130, 450, "On disk when it writes", [(region[0], BLUE), retries, old, debug], "Four lines", BORDER)
    panel(1000, 130, 450, "Write the whole file", [retries, new, debug], "The region line is gone", RED)
    panel(50, 430, 450, "Replace line 2", [region, new, (old[0], RED), debug], "retries is gone, 30 still wins", RED)
    panel(525, 430, 450, "Search and replace", [region, retries, new, debug], "Right", GREEN)
    panel(1000, 430, 450, "safe_edit.write", [region, retries, new, debug], "Right: merged", GREEN)
    return c


def bands(s):
    c = Canvas(1500, 760)
    c.text(50, 60, "The more the file changed, the more edits went astray", 34, bold=True)
    c.text(50, 98, "Edits that were written without an error but differ from the real merge", 23, MUTED)
    labels = {"1-5": "1 to 5 lines", "6-20": "6 to 20 lines", "21-100": "21 to 100 lines", "over 100": "over 100 lines"}
    for i, (key, label) in enumerate(labels.items()):
        part, y = s["bands"][key], 140 + i * 150
        c.text(50, y + 44, label, 26, bold=True)
        c.text(50, y + 76, f"{part['cases']:,} edits", 21, MUTED)
        for j, (m, name, color) in enumerate((("line_numbers", "line numbers", RED), ("search_min", "search and replace", BLUE), ("merge_file", "git merge-file", GREEN))):
            v = part[m]["differs"] / part["cases"]
            c.text(510, y + 34 + j * 38, name, 22, MUTED, anchor="rs")
            c.box(530, y + 12 + j * 38, max(4, 840 * v), 28, color, 4)
            c.text(545 + max(4, 840 * v), y + 34 + j * 38, f"{v:.1%}", 22, bold=True)
    return c


def race(rows):
    c = Canvas(1500, 620)
    c.text(50, 60, "Eight writers, one file, 200 edits: how many survive?", 34, bold=True)
    c.text(50, 98, "Median of ten rounds. Every lost edit had been reported as saved.", 23, MUTED)
    for i, (mode, a, b) in enumerate((("whole_file", "Write the whole file", "read, think, write all"), ("search_replace", "Search and replace", "read again, then write"),
                                      ("check_no_lock", "Check the hash first", "but take no lock"), ("safe_edit", "safe_edit.py", "lock, check, merge"))):
        y, kept = 135 + i * 118, statistics.median(r["kept"] for r in rows if r["mode"] == mode)
        c.text(50, y + 38, a, 27, bold=True)
        c.text(50, y + 70, b, 21, MUTED)
        c.box(390, y + 8, 900, 66, "#3a1a1d", 6)
        c.box(390, y + 8, 900 * kept / 200, 66, GREEN, 6)
        c.text(1450, y + 54, f"{kept:g}", 38, GREEN if kept == 200 else RED, bold=True, anchor="rs")
    return c


if __name__ == "__main__":
    summary = json.loads((DATA / "summary.json").read_text())
    header(summary).save("headers")
    demo().save("posts", "-demo")
    bands(summary).save("posts", "-distance")
    race(json.loads((DATA / "race.json").read_text())).save("posts", "-race")
