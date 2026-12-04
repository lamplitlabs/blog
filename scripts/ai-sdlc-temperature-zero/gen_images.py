#!/usr/bin/env python3
"""Draw the webp images for the "temperature 0 is not a golden file" AI SDLC post.

    python3 scripts/ai-sdlc-temperature-zero/gen_images.py --term .tmp/t0-term.txt --shot .tmp/t0-diff.png

Every number comes from scripts/data/ai-sdlc-temperature-zero.json (measure.py). --term is the
captured stdout of measure.py, drawn verbatim. --shot is a headless-browser screenshot of the page
diff_view.py writes, re-encoded as webp unchanged.
"""
import argparse
import json
import os

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data", "ai-sdlc-temperature-zero.json")
OUT_POSTS = "assets/img/posts/ai"
OUT_HEADER = "assets/img/headers/ai"
SLUG = "ai-sdlc-temperature-zero-golden-tests"

F_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
F_REG = "/System/Library/Fonts/Supplemental/Arial.ttf"
F_MONO = "/System/Library/Fonts/Menlo.ttc"

BG = (13, 17, 23)
PANEL = (22, 27, 34)
BORDER = (48, 54, 61)
GRID = (33, 38, 45)
FG = (230, 237, 243)
MUTED = (139, 148, 158)
BLUE = (88, 166, 255)
GREEN = (63, 185, 80)
ORANGE = (240, 136, 62)
RED = (248, 81, 73)
YELLOW = (210, 168, 70)

D = json.load(open(DATA))
S = D["setup"]
C = D["configs"]
N = S["n_prompts"]


def font(path, size):
    return ImageFont.truetype(path, size)


def save(img, path, quality=88):
    img.convert("RGB").save(path, "WEBP", quality=quality, method=6)
    print("wrote", path, img.size, os.path.getsize(path), "bytes")


class FitDraw(ImageDraw.ImageDraw):
    """ImageDraw that fails loudly when a text line runs past the right frame edge."""

    def text(self, xy, text, *a, **kw):
        f = kw.get("font")
        if f is not None and "\n" not in text:
            right = xy[0] + self.textlength(text, font=f)
            if right > self.im.size[0] - 16:
                raise SystemExit(f"text overflows image ({right:.0f} > {self.im.size[0] - 16}): {text!r}")
        return super().text(xy, text, *a, **kw)


def frame(W, H):
    img = Image.new("RGB", (W, H), BG)
    d = FitDraw(img)
    d.rounded_rectangle((12, 12, W - 12, H - 12), radius=12, fill=PANEL, outline=BORDER, width=2)
    return img, d


def colour(n):
    return GREEN if n == N else (YELLOW if n >= N * 0.6 else (ORANGE if n >= N * 0.3 else RED))


SETUP = (f"SmolLM2-135M-Instruct GGUF, llama-server (llama.cpp b12359), M2 Pro  |  {N} prompts, temperature 0, "
         f"up to {S['max_tokens']} tokens  |  one knob changed per row")


# ------------------------------------------------------------------ header 40:21
def header():
    W, H = 1600, 840
    img, d = frame(W, H)
    d.text((70, 62), "AI SDLC  |  golden-output tests  |  measured", font=font(F_BOLD, 30), fill=BLUE)
    d.text((70, 112), "Temperature 0 is not", font=font(F_BOLD, 72), fill=FG)
    d.text((70, 194), "a golden file", font=font(F_BOLD, 72), fill=FG)
    d.text((70, 292), f"Answers byte-identical to the baseline, out of {N}, after one deployment change",
           font=font(F_REG, 28), fill=MUTED)
    rows = [c for c in C if c["name"] != "baseline"]
    left, right, top = 560, W - 150, 352
    bh, gap = 32, 9
    for i, c in enumerate(rows):
        y = top + i * (bh + gap)
        d.text((70, y + 3), c["label"], font=font(F_BOLD, 22), fill=FG)
        x1 = left + (right - left) * c["identical"] / N
        d.rounded_rectangle((left, y, max(x1, left + 6), y + bh), radius=6, fill=colour(c["identical"]))
        d.text((max(x1, left + 6) + 12, y + 2), f"{c['identical']}/{N}", font=font(F_BOLD, 24), fill=FG)
    d.text((70, H - 58), SETUP, font=font(F_REG, 19), fill=MUTED)
    save(img, os.path.join(OUT_HEADER, SLUG + ".webp"))


# ------------------------------------------------------------------ exact vs property
def panels():
    W, H = 1400, 760
    img, d = frame(W, H)
    d.text((50, 40), "Golden file vs property check, same answers", font=font(F_BOLD, 32), fill=FG)
    d.text((50, 88), "Left: answers byte-identical to the baseline run. Right: answers that pass the property check "
                     "(code: a python block", font=font(F_REG, 20), fill=MUTED)
    d.text((50, 116), "that parses and defines a function; extraction: JSON that parses with the right invoice number). "
                      f"Baseline passes {C[0]['property_pass']}/{N}.", font=font(F_REG, 20), fill=MUTED)
    label_w = 430
    top = 200
    bh, gap = 36, 10
    pw = (W - 100 - label_w) // 2
    for i, c in enumerate(C):
        y = top + i * (bh + gap)
        d.text((50, y + 6), c["label"], font=font(F_BOLD, 20), fill=FG)
    for k, (title, key) in enumerate([("identical to baseline", "identical"), ("property check passes", "property_pass")]):
        x0 = 50 + label_w + k * pw
        d.text((x0, top - 42), title, font=font(F_BOLD, 22), fill=FG)
        for i, c in enumerate(C):
            y = top + i * (bh + gap)
            v = c[key]
            col = colour(v) if key == "identical" else BLUE
            x1 = x0 + (pw - 110) * v / N
            d.rounded_rectangle((x0, y, max(x1, x0 + 6), y + bh), radius=6, fill=col)
            d.text((max(x1, x0 + 6) + 10, y + 5), f"{v}/{N}", font=font(F_BOLD, 22), fill=FG)
    d.text((50, H - 56), SETUP, font=font(F_REG, 18), fill=MUTED)
    save(img, os.path.join(OUT_POSTS, SLUG + "-exact-vs-property.webp"))


# ------------------------------------------------------------------ how close the ties were
def ties():
    W, H = 1400, 640
    img, d = frame(W, H)
    divs = {}
    for c in C[1:]:
        for r in c["rows"]:
            if r["first_div"] is not None and r["base_gap_at_div"] is not None:
                divs.setdefault(c["name"], []).append(r["base_gap_at_div"])
    bins = [(0, 0.01, "< 0.01"), (0.01, 0.05, "0.01-0.05"), (0.05, 0.1, "0.05-0.1"), (0.1, 0.25, "0.1-0.25"),
            (0.25, 0.5, "0.25-0.5"), (0.5, 99, ">= 0.5")]
    groups = [("same model, other kernels or precision (slots, cache, flash attn, KV q8_0, CPU, F32)",
               ["parallel8", "cache", "fa_off", "kv_q8", "cpu", "cpu_t4", "f32"], ORANGE),
              ("4-bit weights (Q4_K_M)", ["q4km"], RED)]
    d.text((50, 40), "Where answers split: the baseline's top-1 vs top-2 log-prob gap at the first different token",
           font=font(F_BOLD, 28), fill=FG)
    g = S["baseline_step_gaps"]
    d.text((50, 84), f"Baseline: {g['steps']:,} generated tokens, {g['lt_0_01']} of them with a gap < 0.01 and "
                     f"{g['lt_0_1']} with a gap < 0.1. Small numeric changes flip only those near-ties.",
           font=font(F_REG, 20), fill=MUTED)
    counts = []
    for label, names, col in groups:
        vals = [v for n in names for v in divs.get(n, [])]
        counts.append([sum(lo <= v < hi for v in vals) for lo, hi, _ in bins])
    vmax = max(max(c) for c in counts)
    x0, top, bottom = 120, 170, H - 130
    bw = (W - x0 - 80) // len(bins)
    for j, (_, _, lab) in enumerate(bins):
        cx = x0 + j * bw
        for k, (label, names, col) in enumerate(groups):
            v = counts[k][j]
            h = (bottom - top) * v / vmax
            xa = cx + 20 + k * (bw - 40) // 2
            xb = xa + (bw - 40) // 2 - 8
            d.rectangle((xa, bottom - h, xb, bottom), fill=col)
            d.text((xa + 6, bottom - h - 30), str(v), font=font(F_BOLD, 22), fill=FG)
        d.text((cx + 30, bottom + 10), lab, font=font(F_BOLD, 20), fill=MUTED)
    d.line((x0, bottom, W - 60, bottom), fill=BORDER, width=2)
    d.text((40, top - 8), "splits", font=font(F_REG, 18), fill=MUTED)
    lx = 120
    for label, names, col in groups:
        d.rectangle((lx, H - 76, lx + 20, H - 56), fill=col)
        d.text((lx + 30, H - 79), label, font=font(F_REG, 20), fill=FG)
        lx += 40 + d.textlength(label, font=font(F_REG, 20)) + 40
    save(img, os.path.join(OUT_POSTS, SLUG + "-ties.webp"))


def terminal(path):
    lines = [l.rstrip("\n") for l in open(path) if l.strip()]
    fm = font(F_MONO, 17)
    W = 1400
    H = 110 + 28 * len(lines) + 40
    img, d = frame(W, H)
    for i, c in enumerate((RED, YELLOW, GREEN)):
        d.ellipse((40 + i * 26, 34, 56 + i * 26, 50), fill=c)
    d.text((140, 30), "$ python3 scripts/ai-sdlc-temperature-zero/measure.py --models .tmp --out scripts/data/...",
           font=font(F_MONO, 17), fill=MUTED)
    y = 86
    for l in lines:
        col = FG
        if "identical 24/24" in l:
            col = GREEN
        elif "identical" in l:
            n = int(l.split("identical")[1].split("/")[0])
            col = colour(n)
        elif l.startswith("baseline:"):
            col = MUTED
        d.text((40, y), l, font=fm, fill=col)
        y += 28
    save(img, os.path.join(OUT_POSTS, SLUG + "-terminal.webp"))


def shot(path):
    save(Image.open(path), os.path.join(OUT_POSTS, SLUG + "-diff-view.webp"), quality=90)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--term")
    ap.add_argument("--shot")
    a = ap.parse_args()
    header()
    panels()
    ties()
    if a.term:
        terminal(a.term)
    if a.shot:
        shot(a.shot)


if __name__ == "__main__":
    main()
