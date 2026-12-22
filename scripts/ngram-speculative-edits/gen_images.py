#!/usr/bin/env python3
"""Draw the post images from the two scripts/data/ngram-speculative-edits-*.json runs.

    python3 scripts/ngram-speculative-edits/gen_images.py

Writes the header card (1600x840, 40:21), the how-it-drafts diagram, the speed-up by
task chart and the per-answer copy-vs-speed-up scatter, all as webp.
"""
import json
import os
import statistics

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DATA = os.path.join(ROOT, "scripts", "data")
OUT_HEAD = os.path.join(ROOT, "assets", "img", "headers", "performance")
OUT_POSTS = os.path.join(ROOT, "assets", "img", "posts", "performance")
F_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
F_REG = "/System/Library/Fonts/Supplemental/Arial.ttf"
F_MONO = "/System/Library/Fonts/Menlo.ttc"

BG = (13, 17, 23)
PANEL = (22, 27, 34)
BORDER = (48, 54, 61)
FG = (230, 237, 243)
MUTED = (139, 148, 158)
RED = (248, 81, 73)
GREEN = (63, 185, 80)
BLUE = (88, 166, 255)
YELLOW = (227, 179, 65)
PURPLE = (188, 140, 255)

CONFIGS = ["none", "ngram-simple", "ngram-map-k", "ngram-mod"]
CFG_COLOR = {"none": MUTED, "ngram-simple": GREEN, "ngram-map-k": YELLOW, "ngram-mod": BLUE}
KIND_LABEL = {"whole": "whole-file rewrite", "sr": "SEARCH/REPLACE edit", "fresh": "new code"}
MODELS = [("qwen2.5-coder-1.5b", "Qwen2.5-Coder-1.5B Q8_0"), ("qwen2.5-0.5b", "Qwen2.5-0.5B F16")]


def font(path, size):
    return ImageFont.truetype(path, size)


def save(img, path, quality=90):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.convert("RGB").save(path, "WEBP", quality=quality, method=6)
    print("wrote", os.path.relpath(path, ROOT), img.size, os.path.getsize(path), "bytes")


def load():
    out = {}
    for key, _ in MODELS:
        out[key] = json.load(open(os.path.join(DATA, "ngram-speculative-edits-%s.json" % key)))
    return out


def fmt(x):
    return "%.1fx" % x


def header(runs):
    W, H = 1600, 840
    img = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(img)
    dr.text((80, 52), "Copying is almost free: n-gram speculation", font=font(F_BOLD, 58), fill=FG)
    dr.text((80, 128), "llama-server --spec-type, no draft model. Generation speed-up over --spec-type none, "
            "same answers.", font=font(F_REG, 29), fill=MUTED)
    panel_w = (W - 160 - 40) // 2
    for pi, (key, label) in enumerate(MODELS):
        s = runs[key]["summary"]
        x0 = 80 + pi * (panel_w + 40)
        y0 = 200
        dr.rounded_rectangle((x0, y0, x0 + panel_w, y0 + 560), radius=14, fill=PANEL, outline=BORDER, width=2)
        dr.text((x0 + 28, y0 + 22), label, font=font(F_BOLD, 32), fill=FG)
        base = s["none|whole"]["gen_tps"]
        dr.text((x0 + 28, y0 + 66), "baseline %.0f tok/s, Apple M2 Pro, Metal" % base, font=font(F_REG, 24), fill=MUTED)
        top = max(s["%s|%s" % (c, k)]["speedup_gen"] for c in CONFIGS for k in ("whole", "sr", "fresh"))
        top = max(top, 2)
        groups = ["whole", "sr", "fresh"]
        gx = x0 + 40
        gw = (panel_w - 80) // 3
        bar_area_top, bar_area_bot = y0 + 150, y0 + 470
        for gi, kind in enumerate(groups):
            bx = gx + gi * gw
            bw = (gw - 30) // 4
            for ci, cfg in enumerate(CONFIGS):
                v = s["%s|%s" % (cfg, kind)]["speedup_gen"]
                h = int((bar_area_bot - bar_area_top) * v / top)
                x = bx + ci * bw
                dr.rectangle((x + 3, bar_area_bot - h, x + bw - 3, bar_area_bot), fill=CFG_COLOR[cfg])
                if cfg != "none":
                    dr.text((x + bw // 2, bar_area_bot - h - 6), fmt(v), font=font(F_BOLD, 19), fill=FG, anchor="mb")
            dr.text((bx + (bw * 4) // 2, bar_area_bot + 14), KIND_LABEL[kind].replace(" edit", "").replace(" rewrite", ""),
                    font=font(F_REG, 23), fill=FG, anchor="ma")
        dr.line((gx, bar_area_bot, x0 + panel_w - 30, bar_area_bot), fill=BORDER, width=2)
        ok = s["none|whole"]
        dr.text((x0 + 28, y0 + 520), "whole-file answers: rename complete %d/%d, file exact %d/%d" % (
            ok["rename_ok"], ok["n"], ok["correct"], ok["n"]),
                font=font(F_REG, 22), fill=MUTED)
    lx = 80
    for cfg in CONFIGS:
        dr.rectangle((lx, 786, lx + 22, 808), fill=CFG_COLOR[cfg])
        dr.text((lx + 32, 797), cfg if cfg != "none" else "none (baseline 1.0x)", font=font(F_REG, 24), fill=FG, anchor="lm")
        lx += 330
    save(img, os.path.join(OUT_HEAD, "ngram-speculative-decoding-agent-edits.webp"))


def diagram():
    W, H = 1600, 840
    img = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(img)
    dr.text((60, 40), "How ngram-simple drafts without a draft model", font=font(F_BOLD, 44), fill=FG)
    dr.text((60, 102), "Task: rename clean to clean_frame in fold_sample.py and write the whole file back. "
            "History = prompt + output so far.", font=font(F_REG, 26), fill=MUTED)
    mono = font(F_MONO, 26)
    key = "stack.append((depth, "
    cont = "clean(m[\"frame\"]), count, 0))"
    # 1. history
    y = 160
    dr.rounded_rectangle((60, y, W - 60, y + 190), radius=12, fill=PANEL, outline=BORDER, width=2)
    dr.text((84, y + 16), "1. Find the last n output tokens (n = 12 by default; their end is boxed) earlier in the history: here, in the prompt", font=font(F_BOLD, 26), fill=FG)
    ty = y + 70
    dr.text((84, ty), "            stack[-1] = (d, n, c, child + count)", font=mono, fill=MUTED)
    ty += 42
    kx = 84 + dr.textlength("        ", font=mono)
    kw = dr.textlength(key, font=mono)
    dr.rectangle((kx - 3, ty - 4, kx + kw + 3, ty + 34), outline=YELLOW, width=3)
    dr.text((kx, ty), key, font=mono, fill=YELLOW)
    cx = kx + kw + 4
    cw = dr.textlength(cont, font=mono)
    dr.rectangle((cx, ty - 4, cx + cw + 4, ty + 34), fill=(20, 60, 34))
    dr.text((cx + 2, ty), cont, font=mono, fill=GREEN)
    dr.text((cx + cw + 24, ty + 2), "<- the m tokens after the match", font=font(F_REG, 22), fill=GREEN)
    # 2. draft
    y = 380
    dr.rounded_rectangle((60, y, W - 60, y + 190), radius=12, fill=PANEL, outline=BORDER, width=2)
    dr.text((84, y + 16), "2. The output so far ends with the same tokens, so those m tokens become the draft", font=font(F_BOLD, 26), fill=FG)
    ty = y + 80
    dr.text((kx, ty), key, font=mono, fill=FG)
    dx = kx + kw + 4
    dr.rectangle((dx, ty - 4, dx + cw + 4, ty + 34), outline=GREEN, width=3)
    dr.text((dx + 2, ty), cont, font=mono, fill=GREEN)
    dr.text((84, ty + 52), "No second model: the draft is a lookup. Up to --spec-draft-n-max tokens are proposed at once.",
            font=font(F_REG, 22), fill=MUTED)
    # 3. verify
    y = 600
    dr.rounded_rectangle((60, y, W - 60, y + 200), radius=12, fill=PANEL, outline=BORDER, width=2)
    dr.text((84, y + 16), "3. One batched forward pass checks every draft token against the model's own choice", font=font(F_BOLD, 26), fill=FG)
    ty = y + 70
    dr.text((kx, ty), key, font=mono, fill=FG)
    acc = "clean"
    ax = kx + kw + 4
    aw = dr.textlength(acc, font=mono)
    dr.rectangle((ax, ty - 4, ax + aw + 4, ty + 34), fill=(20, 60, 34))
    dr.text((ax + 2, ty), acc, font=mono, fill=GREEN)
    rest = "(m[\"frame\"]), count, 0))"
    rx = ax + aw + 6
    rw = dr.textlength(rest, font=mono)
    dr.text((rx, ty), rest, font=mono, fill=RED)
    dr.line((rx, ty + 16, rx + rw, ty + 16), fill=RED, width=3)
    dr.text((rx + rw + 20, ty + 2), "model wants \"_frame\" here", font=font(F_REG, 22), fill=RED)
    dr.text((84, ty + 52), "Kept up to the first mismatch, the rest is thrown away, the model's own token is used. At temperature 0",
            font=font(F_REG, 22), fill=FG)
    dr.text((84, ty + 84), "the output is the same, token for token. After the edit it decodes normally until the last n tokens match again.",
            font=font(F_REG, 22), fill=FG)
    save(img, os.path.join(OUT_POSTS, "ngram-speculative-how-it-drafts.webp"))


def by_kind(runs):
    W, H = 1600, 820
    img = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(img)
    dr.text((60, 36), "Speed-up depends on how much of the answer is a copy", font=font(F_BOLD, 44), fill=FG)
    dr.text((60, 96), "Generated tokens per second over all answers of a task kind, divided by --spec-type none. "
            "3 rounds x 8 tasks each.", font=font(F_REG, 25), fill=MUTED)
    rows = []
    for key, label in MODELS:
        s = runs[key]["summary"]
        for kind in ["whole", "sr", "fresh"]:
            rows.append((label, kind, s))
    y0 = 160
    rh = 98
    label_w = 520
    xmax = max(s["%s|%s" % (c, k)]["speedup_gen"] for _, k, s in rows for c in CONFIGS[1:])
    xmax = max(2.0, xmax * 1.08)
    plot_x0, plot_x1 = 60 + label_w, W - 60
    scale = (plot_x1 - plot_x0) / xmax
    for i, (label, kind, s) in enumerate(rows):
        y = y0 + i * rh
        if i % 3 == 0:
            dr.text((60, y + 4), label, font=font(F_BOLD, 24), fill=FG)
        dr.text((60, y + 38), KIND_LABEL[kind], font=font(F_REG, 24), fill=MUTED)
        cp = s["none|%s" % kind]["copied_lines_median"]
        dr.text((60, y + 66), "median %d%% of answer lines copied" % round(100 * cp), font=font(F_REG, 19), fill=MUTED)
        for ci, cfg in enumerate(CONFIGS[1:]):
            v = s["%s|%s" % (cfg, kind)]["speedup_gen"]
            by = y + 10 + ci * 26
            dr.rectangle((plot_x0, by, plot_x0 + int(v * scale), by + 20), fill=CFG_COLOR[cfg])
            dr.text((plot_x0 + int(v * scale) + 8, by + 10), fmt(v), font=font(F_REG, 19), fill=FG, anchor="lm")
    x1 = plot_x0 + int(1.0 * scale)
    dr.line((x1, y0 - 10, x1, y0 + len(rows) * rh - 10), fill=RED, width=2)
    dr.text((x1 + 6, y0 - 16), "1.0x = no speculation", font=font(F_REG, 19), fill=RED, anchor="lb")
    lx = 60
    ly = H - 44
    for cfg in CONFIGS[1:]:
        dr.rectangle((lx, ly - 11, lx + 22, ly + 11), fill=CFG_COLOR[cfg])
        dr.text((lx + 32, ly), cfg, font=font(F_REG, 24), fill=FG, anchor="lm")
        lx += 260
    save(img, os.path.join(OUT_POSTS, "ngram-speculative-speedup-by-task.webp"))


def scatter(runs):
    W, H = 1600, 860
    img = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(img)
    dr.text((60, 36), "Each answer: share copied from the prompt vs tokens per model pass", font=font(F_BOLD, 40),
            fill=FG)
    dr.text((60, 92), "ngram-simple, one dot per answer (8 tasks x 3 kinds x 2 models). y = tokens out / forward passes; "
            "1.0 = no draft token accepted.", font=font(F_REG, 24), fill=MUTED)
    px0, py0, px1, py1 = 160, 170, W - 80, H - 130
    pts = []
    ymax = 1
    for key, _ in MODELS:
        rows = runs[key]["rows"]
        for r in rows:
            # draft counts are identical in every round, so round 0 holds every answer once
            if r["config"] != "ngram-simple" or r["round"] != 0 or r["gen_n"] < 16:
                continue
            sp = r["gen_n"] / (r["gen_n"] - r["draft_ok"])
            pts.append((key, r["kind"], r["copied_lines"], sp))
            ymax = max(ymax, sp)
    ymax = (int(ymax) // 4 + 1) * 4
    dr.rectangle((px0, py0, px1, py1), outline=BORDER, width=2)
    for v in [1] + list(range(4, ymax + 1, 4)):
        y = py1 - (py1 - py0) * v / ymax
        dr.line((px0, y, px1, y), fill=(30, 36, 44), width=1)
        dr.text((px0 - 12, y), "%d" % v, font=font(F_REG, 20), fill=MUTED, anchor="rm")
    y1 = py1 - (py1 - py0) * 1 / ymax
    dr.line((px0, y1, px1, y1), fill=RED, width=2)
    for v in range(0, 101, 20):
        x = px0 + (px1 - px0) * v / 100
        dr.text((x, py1 + 12), "%d%%" % v, font=font(F_REG, 20), fill=MUTED, anchor="ma")
    dr.text(((px0 + px1) / 2, py1 + 44), "answer lines copied verbatim from the prompt", font=font(F_REG, 22), fill=FG,
            anchor="ma")
    dr.text((60, py0 - 30), "tokens per pass", font=font(F_REG, 22), fill=FG, anchor="lm")
    kcol = {"whole": GREEN, "sr": YELLOW, "fresh": PURPLE}
    for key, kind, cp, sp in pts:
        x = px0 + (px1 - px0) * cp
        y = py1 - (py1 - py0) * sp / ymax
        r = 8
        if key == "qwen2.5-coder-1.5b":
            dr.ellipse((x - r, y - r, x + r, y + r), fill=kcol[kind])
        else:
            dr.rectangle((x - r + 1, y - r + 1, x + r - 1, y + r - 1), outline=kcol[kind], width=3)
    lx, ly = 60, H - 40
    for kind in ["whole", "sr", "fresh"]:
        dr.ellipse((lx, ly - 9, lx + 18, ly + 9), fill=kcol[kind])
        dr.text((lx + 28, ly), KIND_LABEL[kind], font=font(F_REG, 22), fill=FG, anchor="lm")
        lx += 330
    dr.ellipse((lx, ly - 9, lx + 18, ly + 9), fill=FG)
    dr.text((lx + 28, ly), "Coder-1.5B", font=font(F_REG, 22), fill=FG, anchor="lm")
    lx += 190
    dr.rectangle((lx, ly - 8, lx + 16, ly + 8), outline=FG, width=3)
    dr.text((lx + 28, ly), "0.5B", font=font(F_REG, 22), fill=FG, anchor="lm")
    save(img, os.path.join(OUT_POSTS, "ngram-speculative-copy-vs-speedup.webp"))
    return pts


if __name__ == "__main__":
    runs = load()
    header(runs)
    diagram()
    by_kind(runs)
    scatter(runs)
