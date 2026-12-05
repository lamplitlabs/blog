#!/usr/bin/env python3
"""Draw the webp images for the "Enterprise AI: a JSON schema makes LLM extraction parseable, not
correct" post.

    python3 scripts/enterprise-ai-structured-extraction/gen_images.py \
        --term .tmp/structured-term.txt .tmp/structured-term-tight.txt --shot .tmp/answer-view.png

Every number comes from scripts/data/enterprise-ai-structured-extraction.json (summarise.py).
--term is the captured stdout of measure.py (rep0 lines), drawn verbatim. --shot is
the headless-browser screenshot of answer_view.py's page, re-encoded as webp unchanged.
"""
import argparse
import json
import os

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data", "enterprise-ai-structured-extraction.json")
OUT_POSTS = "assets/img/posts/ai"
OUT_HEADER = "assets/img/headers/ai"
SLUG = "enterprise-ai-json-schema-extraction"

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

D = json.load(open(DATA))
S = D["setup"]
QWEN, SMOL = S["models"]
MODE_NAME = {"prompt": "Prompt only", "prompt+retry": "Prompt + 1 retry", "json_object": "JSON mode",
             "schema_strict": "Strict schema", "schema_null": "Nullable schema", "schema_tight": "Nullable + patterns"}


def font(path, size):
    return ImageFont.truetype(path, size)


def save(img, path, quality=88, lossless=False):
    img.convert("RGB").save(path, "WEBP", quality=quality, method=6, lossless=lossless)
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


def res(model, mode):
    return next(r for r in D["results"] if r["model"] == model and r["mode"] == mode)


def setup_line():
    return (f'{S["n_emails"]} synthetic supplier e-mails, temperature 0, {S["reps"]} reps (byte-identical)  |  '
            f'{QWEN} on llama-server, Apple M2 Pro')


def header():
    W, H = 1600, 840
    img, d = frame(W, H)
    n = S["n_emails"]
    d.text((70, 62), "ENTERPRISE AI  |  MEASURED", font=font(F_BOLD, 26), fill=BLUE)
    d.text((70, 108), "A JSON schema makes extraction", font=font(F_BOLD, 64), fill=FG)
    d.text((70, 184), "parseable, not correct", font=font(F_BOLD, 64), fill=FG)
    d.text((70, 272), f"{QWEN}, {n} invoice e-mails: answers that pass the schema vs answers fully correct",
           font=font(F_REG, 26), fill=MUTED)
    modes = ["prompt", "json_object", "schema_strict", "schema_null"]
    x0, x1, y = 430, 1440, 340
    bw = (x1 - x0)
    lab = font(F_BOLD, 30)
    num = font(F_BOLD, 28)
    for mode in modes:
        r = res(QWEN, mode)
        d.text((70, y + 14), MODE_NAME[mode], font=lab, fill=FG)
        for k, (val, col) in enumerate(((r["contract_ok"], BLUE), (r["all_ok"], GREEN))):
            yy = y + k * 44
            d.rectangle((x0, yy, x1, yy + 34), fill=GRID)
            d.rectangle((x0, yy, x0 + bw * val / n, yy + 34), fill=col)
            t = f"{val}/{n}"
            tw = d.textlength(t, font=num)
            tx = x0 + bw * val / n + 12
            if tx + tw > x1 - 6:
                tx = x0 + bw * val / n - tw - 12
                d.text((tx, yy + 2), t, font=num, fill=BG)
            else:
                d.text((tx, yy + 2), t, font=num, fill=FG)
        y += 112
    d.rectangle((70, 790, 98, 812), fill=BLUE)
    d.text((110, 786), "valid against the schema", font=font(F_REG, 24), fill=FG)
    d.rectangle((440, 790, 468, 812), fill=GREEN)
    d.text((480, 786), "all 6 fields equal the ground truth", font=font(F_REG, 24), fill=FG)
    save(img, os.path.join(OUT_HEADER, SLUG + ".webp"), quality=90)


def outcomes():
    """Per mode: schema-valid, all fields correct, invented due date, invented PO number."""
    W, H = 1400, 840
    img, d = frame(W, H)
    n = S["n_emails"]
    t = S["truth"]
    d.text((44, 36), "What each response format bought, per answer", font=font(F_BOLD, 34), fill=FG)
    d.text((44, 84), setup_line(), font=font(F_REG, 20), fill=MUTED)
    cols = [("Schema-valid", "contract_ok", n, BLUE), ("All 6 fields right", "all_ok", n, GREEN),
            (f"Invented due date (of {t['due_null']})", "invented_due", t["due_null"], ORANGE),
            (f"Invented PO no. (of {t['po_null']})", "invented_po", t["po_null"], RED)]
    lx, cx0, cw, gap = 44, 340, 240, 14
    hy = 140
    for i, (name, _, _, col) in enumerate(cols):
        d.text((cx0 + i * (cw + gap), hy), name, font=font(F_BOLD, 19), fill=col)
    y = hy + 46
    for mode in S["modes"]:
        r = res(QWEN, mode)
        d.text((lx, y + 8), MODE_NAME[mode], font=font(F_BOLD, 26), fill=FG)
        for i, (_, key, den, col) in enumerate(cols):
            v = r[key]
            x = cx0 + i * (cw + gap)
            d.rectangle((x, y, x + cw, y + 44), fill=GRID)
            d.rectangle((x, y, x + cw * v / den, y + 44), fill=col)
            txt = f"{v}/{den}"
            f = font(F_BOLD, 24)
            tw = d.textlength(txt, font=f)
            if cw * v / den > tw + 20:
                d.text((x + cw * v / den - tw - 10, y + 9), txt, font=f, fill=BG)
            else:
                d.text((x + cw * v / den + 10, y + 9), txt, font=f, fill=FG)
        y += 78
    note = font(F_REG, 20)
    d.text((44, y + 18), f"Ground truth: {t['due_null']} e-mails state no due date ({t['due_net_terms']} only say \"net 30\" or "
           f"\"14 days net\"), {t['po_null']} have no PO number.", font=note, fill=MUTED)
    d.text((44, y + 48), "The system prompt is the same in every row and says \"Use null ... when the e-mail does not "
           "state one. Do not guess.\"", font=note, fill=MUTED)
    d.text((44, y + 78), "Retry: one extra turn quoting the validator error, only for answers that failed the schema.",
           font=note, fill=MUTED)
    save(img, os.path.join(OUT_POSTS, SLUG + "-outcomes.webp"))


def fields():
    """Per field accuracy for the three modes that matter."""
    W, H = 1400, 960
    img, d = frame(W, H)
    n = S["n_emails"]
    d.text((44, 36), "Which fields each mode got right", font=font(F_BOLD, 34), fill=FG)
    d.text((44, 84), setup_line(), font=font(F_REG, 20), fill=MUTED)
    modes = [("prompt", MUTED), ("schema_strict", ORANGE), ("schema_null", GREEN), ("schema_tight", BLUE)]
    names = ["vendor", "invoice_number", "total", "currency", "due_date", "po_number"]
    x0, x1 = 260, 1340
    y = 150
    for i, (mode, col) in enumerate(modes):
        lx = 44 + i * 300
        d.rectangle((lx, y, lx + 24, y + 24), fill=col)
        d.text((lx + 34, y - 1), MODE_NAME[mode], font=font(F_REG, 22), fill=FG)
    y = 206
    bh = 22
    for f in names:
        d.text((44, y + 22), f, font=font(F_MONO, 24), fill=FG)
        for k, (mode, col) in enumerate(modes):
            v = res(QWEN, mode)["fields"][f]
            yy = y + k * (bh + 4)
            d.rectangle((x0, yy, x1, yy + bh), fill=GRID)
            d.rectangle((x0, yy, x0 + (x1 - x0) * v / n, yy + bh), fill=col)
            txt = f"{v}"
            fnt = font(F_BOLD, 17)
            tw = d.textlength(txt, font=fnt)
            d.text((x0 + (x1 - x0) * v / n - tw - 8, yy + 1), txt, font=fnt, fill=BG)
        y += len(modes) * (bh + 4) + 2 + 14
    d.text((44, y + 6), f"Bars out of {n}. A null is right only where the e-mail has no value; currency errors are "
           "SEK and GBP read as EUR.", font=font(F_REG, 20), fill=MUTED)
    save(img, os.path.join(OUT_POSTS, SLUG + "-fields.webp"))


def review():
    """After a grounding check: auto-accepted and right, auto-accepted but wrong, sent to a person."""
    W, H = 1400, 700
    img, d = frame(W, H)
    n = S["n_emails"]
    d.text((44, 36), "Add a grounding check after the schema: where 60 answers end up", font=font(F_BOLD, 34), fill=FG)
    d.text((44, 84), setup_line(), font=font(F_REG, 20), fill=MUTED)
    segs = [("passed_and_all_correct", GREEN, "accepted, all fields right"),
            ("accepted_wrong", RED, "accepted, a field wrong"),
            ("review_queue", ORANGE, "flagged for a person")]
    x = 44
    for _, col, name in segs:
        d.rectangle((x, 140, x + 24, 164), fill=col)
        d.text((x + 34, 138), name, font=font(F_REG, 22), fill=FG)
        x += 34 + d.textlength(name, font=font(F_REG, 22)) + 40
    x0, x1 = 360, 1340
    y = 200
    for mode in S["modes"]:
        g = res(QWEN, mode)["grounding"]
        d.text((44, y + 8), MODE_NAME[mode], font=font(F_BOLD, 26), fill=FG)
        cx = x0
        for key, col, _ in segs:
            v = g[key]
            w = (x1 - x0) * v / n
            d.rectangle((cx, y, cx + w, y + 44), fill=col)
            if v:
                t = str(v)
                f = font(F_BOLD, 22)
                tw = d.textlength(t, font=f)
                if w > tw + 12:
                    d.text((cx + (w - tw) / 2, y + 10), t, font=f, fill=BG)
            cx += w
        y += 70
    note = font(F_REG, 20)
    d.text((44, y + 14), "Grounding check: every value must appear in the e-mail (numbers in any of the 4 formats, ISO code "
           "or its symbol).", font=note, fill=MUTED)
    d.text((44, y + 44), "It runs offline in microseconds and flagged none of the right fields; it cannot see a null "
           "where a value was due.", font=note, fill=MUTED)
    save(img, os.path.join(OUT_POSTS, SLUG + "-review.webp"))


def terminal(paths):
    lines = [ln.rstrip("\n") for p in paths for ln in open(p) if ln.strip() and not ln.startswith("wrote")]
    lines = [ln for ln in lines if "rep0" in ln]
    lines.sort(key=lambda ln: (ln.startswith("Smol"), ))
    f = font(F_MONO, 17)
    W = 1400
    H = 120 + 27 * len(lines) + 40
    img, d = frame(W, H)
    d.text((40, 34), "$ python3 scripts/enterprise-ai-structured-extraction/measure.py --models .tmp --reps 3  (+ schema_tight run)",
           font=font(F_MONO, 18), fill=GREEN)
    d.text((40, 66), "(rep0 lines shown; rep1 and rep2 gave byte-identical answers, only the timings differ)",
           font=font(F_MONO, 16), fill=MUTED)
    y = 104
    for ln in lines:
        ln = ln.replace("Qwen2.5-0.5B-Instruct F16   ", "Qwen2.5-0.5B ").replace("SmolLM2-135M-Instruct F32   ", "SmolLM2-135M ")
        ln = ln.replace(" rep0", "")
        d.text((40, y), ln, font=f, fill=FG)
        y += 27
    save(img, os.path.join(OUT_POSTS, SLUG + "-terminal.webp"))


def shot(path):
    img = Image.open(path)
    save(img, os.path.join(OUT_POSTS, SLUG + "-answers.webp"), quality=90)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--term", nargs="+")
    ap.add_argument("--shot")
    a = ap.parse_args()
    os.makedirs(OUT_POSTS, exist_ok=True)
    os.makedirs(OUT_HEADER, exist_ok=True)
    header()
    outcomes()
    fields()
    review()
    if a.term:
        terminal(a.term)
    if a.shot:
        shot(a.shot)
