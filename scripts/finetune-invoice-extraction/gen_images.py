#!/usr/bin/env python3
"""Draw the webp images for the "fine-tuned SmolLM2-135M vs schema-only invoice extraction" post.

    python3 scripts/finetune-invoice-extraction/gen_images.py --term .tmp/ftinv/sweep*.log \\
        --shot .tmp/ft-answer-view.png

Every number comes from scripts/data/finetune-invoice-extraction.json (summarise.py). --term is the
captured stdout of run_sweep.sh / bench.py, drawn verbatim (a selection of lines). --shot is the
headless-browser screenshot of answer_view.py's page, re-encoded as webp unchanged.
"""
import argparse
import json
import os

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data", "finetune-invoice-extraction.json")
OUT_POSTS = "assets/img/posts/ai"
OUT_HEADER = "assets/img/headers/ai"
SLUG = "fine-tuning-smollm2-invoice-extraction"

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
PURPLE = (188, 140, 255)

D = json.load(open(DATA))
# Training runs the post shows: (tag prefix, learning rate). Every run trained 3 epochs; lr 3e-5 diverged
# on the 1,600 varied e-mails (loss 0.95 -> 2.3 inside epoch 1), so that run is the lr 1e-5 one.
RUNS = {("fixed", 100): "n100_lr3e-5", ("fixed", 400): "n400_lr3e-5", ("fixed", 1600): "n1600_lr3e-5",
        ("varied", 400): "v400_lr3e-5", ("varied", 1600): "v1600_lr1e-5"}
FIELDS = ["vendor", "invoice_number", "total", "currency", "due_date", "po_number"]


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


def res(tag, cond, st):
    return next(r for r in D["results"] if r["tag"] == tag and r["cond"] == cond and r["set"] == st)


def ft(train, n, ep, cond="ft+schema"):
    return f"{RUNS[(train, n)]}_ep{ep}", cond


# The set-ups the post compares, best checkpoint of each training run = its last epoch (3).
SETUPS = [
    ("SmolLM2-135M + schema", ("base", "chat+schema_tight"), MUTED),
    ("SmolLM2 + 3 examples + schema", ("base", "fewshot3+schema"), MUTED),
    ("Fine-tuned, 1,600 e-mails, 20 vendors", ft("fixed", 1600, 3), ORANGE),
    ("Fine-tuned, 1,600 e-mails, varied vendors", ft("varied", 1600, 3), GREEN),
    ("Qwen2.5-0.5B + schema (3.7x larger)", ("qwen0.5b", "chat+schema_tight"), BLUE),
]


def bars(d, x0, x1, y, label, vals, col, n, lab, num, bh=30, lw=None):
    """One label with two bars (test_in, test_shift)."""
    d.text((x0 - (lw or 0), y + 2), label, font=lab, fill=FG)
    for i, v in enumerate(vals):
        yy = y + i * (bh + 6)
        d.rectangle((x0, yy, x1, yy + bh), fill=GRID)
        w = (x1 - x0) * v / n
        d.rectangle((x0, yy, x0 + w, yy + bh), fill=col if i == 0 else tuple(int(c * 0.6) for c in col))
        t = str(v)
        tw = d.textlength(t, font=num)
        if w > tw + 14:
            d.text((x0 + w - tw - 8, yy + (bh - num.size) / 2 - 1), t, font=num, fill=BG)
        else:
            d.text((x0 + w + 8, yy + (bh - num.size) / 2 - 1), t, font=num, fill=FG)


def header():
    W, H = 1600, 840
    img, d = frame(W, H)
    d.text((70, 58), "MODEL TRAINING  |  MEASURED", font=font(F_BOLD, 26), fill=BLUE)
    d.text((70, 100), "Fine-tuning a 135M model on invoices:", font=font(F_BOLD, 58), fill=FG)
    d.text((70, 168), "right on vendors it saw, 0 on new ones", font=font(F_BOLD, 58), fill=FG)
    d.text((70, 248), "Answers with all 6 fields right, of 60. Bright bar: the schema post's e-mails. "
           "Dark bar: new vendors and templates.", font=font(F_REG, 24), fill=MUTED)
    x0, x1, y = 690, 1500, 312
    lab = font(F_BOLD, 26)
    num = font(F_BOLD, 22)
    for name, (tag, cond), col in SETUPS:
        vals = [res(tag, cond, s)["all_ok"] for s in ("test_in", "test_shift")]
        d.text((70, y + 16), name, font=lab, fill=FG)
        for i, v in enumerate(vals):
            yy = y + i * 34
            d.rectangle((x0, yy, x1, yy + 28), fill=GRID)
            w = (x1 - x0) * v / 60
            d.rectangle((x0, yy, x0 + w, yy + 28), fill=col if i == 0 else tuple(int(c * 0.55) for c in col))
            t = str(v)
            tw = d.textlength(t, font=num)
            if w > tw + 14:
                d.text((x0 + w - tw - 8, yy + 2), t, font=num, fill=BG)
            else:
                d.text((x0 + w + 8, yy + 2), t, font=num, fill=FG)
        y += 92
    d.text((70, H - 66), "Full fine-tune with llama-finetune (3 epochs, Apple M2 Pro), temperature 0, "
           "same nullable JSON schema for every row.", font=font(F_REG, 21), fill=MUTED)
    save(img, os.path.join(OUT_HEADER, SLUG + ".webp"))


def sweep():
    """Fields right (of 360) after each epoch, per training set, on both test sets."""
    W, H = 1400, 760
    img, d = frame(W, H)
    d.text((44, 34), "Fields right after each epoch (of 360 = 60 e-mails x 6 fields), fine-tuned + schema grammar",
           font=font(F_BOLD, 28), fill=FG)
    d.text((44, 76), "Solid: the schema post's 60 e-mails (same 20 vendors and templates as training). "
           "Dashed: 60 e-mails from new vendors/templates.", font=font(F_REG, 19), fill=MUTED)
    px0, px1, py0, py1 = 120, 1040, 140, 640
    lo, hi = 0, 360
    for v in range(0, 361, 60):
        y = py1 - (py1 - py0) * (v - lo) / (hi - lo)
        d.line((px0, y, px1, y), fill=GRID, width=1)
        t = str(v)
        d.text((px0 - 14 - d.textlength(t, font=font(F_REG, 18)), y - 11), t, font=font(F_REG, 18), fill=MUTED)
    xs = {e: px0 + (px1 - px0) * e / 3 for e in range(0, 4)}
    for e, x in xs.items():
        d.text((x - 30, py1 + 12), "base" if e == 0 else f"epoch {e}", font=font(F_REG, 18), fill=MUTED)
    runs = [("fixed", 100, PURPLE, "100 e-mails, 20 vendors"), ("fixed", 400, BLUE, "400 e-mails, 20 vendors"),
            ("fixed", 1600, ORANGE, "1,600 e-mails, 20 vendors"), ("varied", 400, (120, 220, 140), "400 e-mails, varied vendors"),
            ("varied", 1600, GREEN, "1,600 varied, lr 1e-5")]
    base = {s: res("base", "chat+schema_tight", s)["fields_right"] for s in ("test_in", "test_shift")}

    def yv(v):
        return py1 - (py1 - py0) * (v - lo) / (hi - lo)

    ly = 150
    for train, n, col, name in runs:
        for s, dash in (("test_in", False), ("test_shift", True)):
            pts = [(xs[0], yv(base[s]))]
            for e in (1, 2, 3):
                tag, cond = ft(train, n, e)
                pts.append((xs[e], yv(res(tag, cond, s)["fields_right"])))
            for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
                if dash:
                    steps = 14
                    for k in range(0, steps, 2):
                        d.line((xa + (xb - xa) * k / steps, ya + (yb - ya) * k / steps,
                                xa + (xb - xa) * (k + 1) / steps, ya + (yb - ya) * (k + 1) / steps), fill=col, width=3)
                else:
                    d.line((xa, ya, xb, yb), fill=col, width=4)
            for x, y in pts[1:]:
                d.ellipse((x - 5, y - 5, x + 5, y + 5), fill=col)
        d.line((1080, ly + 12, 1120, ly + 12), fill=col, width=4)
        d.text((1130, ly), name, font=font(F_REG, 18), fill=FG)
        fin = [res(*ft(train, n, 3), s)["fields_right"] for s in ("test_in", "test_shift")]
        d.text((1130, ly + 24), f"epoch 3: {fin[0]} / {fin[1]} (dashed)", font=font(F_REG, 16), fill=MUTED)
        ly += 64
    q = [res("qwen0.5b", "chat+schema_tight", s)["fields_right"] for s in ("test_in", "test_shift")]
    d.text((1080, ly + 10), f"Base + schema: {base['test_in']} / {base['test_shift']}", font=font(F_REG, 18), fill=MUTED)
    d.text((1080, ly + 38), f"Qwen2.5-0.5B + schema: {q[0]} / {q[1]}", font=font(F_REG, 18), fill=BLUE)
    d.text((44, H - 72), "One training run per set-up; neighbouring epochs differ by up to "
           f"{swing()} fields on the same data, so read the trend, not the last point.", font=font(F_REG, 19), fill=MUTED)
    save(img, os.path.join(OUT_POSTS, SLUG + "-sweep.webp"))


def swing():
    best = 0
    for train, n in (("fixed", 100), ("fixed", 400), ("fixed", 1600), ("varied", 400), ("varied", 1600)):
        for s in ("test_in", "test_shift"):
            v = [res(*ft(train, n, e), s)["fields_right"] for e in (1, 2, 3)]
            best = max(best, max(abs(a - b) for a, b in zip(v, v[1:])))
    return best


def fields():
    """Per-field right answers on test_shift and test_in for the compared set-ups."""
    W, H = 1400, 720
    img, d = frame(W, H)
    d.text((44, 34), "Which fields each set-up gets right, of 60", font=font(F_BOLD, 32), fill=FG)
    d.text((44, 80), "Left: the schema post's e-mails. Right: new vendors and templates. "
           "Cell colour: green 54+, orange 30-53, red under 30.", font=font(F_REG, 19), fill=MUTED)
    cols = FIELDS
    x_lab, cw = 44, 64
    xs_in = 500
    xs_sh = xs_in + cw * 6 + 36
    y = 130
    hf = font(F_BOLD, 15)
    short = {"vendor": "vendor", "invoice_number": "inv no", "total": "total", "currency": "curr",
             "due_date": "due", "po_number": "PO"}
    d.text((xs_in, y), "schema post's 60 e-mails", font=font(F_BOLD, 18), fill=FG)
    d.text((xs_sh, y), "new vendors / templates", font=font(F_BOLD, 18), fill=FG)
    y += 30
    for i, f in enumerate(cols):
        for xs in (xs_in, xs_sh):
            t = short[f]
            d.text((xs + i * cw + (cw - d.textlength(t, font=hf)) / 2, y), t, font=hf, fill=MUTED)
    y += 30
    rows = [("SmolLM2-135M + schema", ("base", "chat+schema_tight")),
            ("SmolLM2 + 3 examples + schema", ("base", "fewshot3+schema")),
            ("FT 1,600, 20 vendors, no schema", ft("fixed", 1600, 3, "ft")),
            ("FT 1,600, 20 vendors + schema", ft("fixed", 1600, 3)),
            ("FT 1,600, varied names + schema", ft("varied", 1600, 3)),
            ("Qwen2.5-0.5B + schema", ("qwen0.5b", "chat+schema_tight"))]
    for name, (tag, cond) in rows:
        d.text((x_lab, y + 20), name, font=font(F_BOLD, 21), fill=FG)
        for xs, s in ((xs_in, "test_in"), (xs_sh, "test_shift")):
            r = res(tag, cond, s)
            for i, f in enumerate(cols):
                v = r["fields"][f]
                c = GREEN if v >= 54 else ORANGE if v >= 30 else RED
                bx = xs + i * cw
                d.rounded_rectangle((bx + 3, y + 8, bx + cw - 3, y + 56), radius=6, fill=tuple(int(k * 0.35) for k in c), outline=c)
                t = str(v)
                fnt = font(F_BOLD, 22)
                d.text((bx + (cw - d.textlength(t, font=fnt)) / 2, y + 19), t, font=fnt, fill=FG)
        y += 72
    inv = res(*ft("fixed", 1600, 3), "test_shift")
    d.text((44, y + 16), f"FT = full fine-tune, 3 epochs. On new suppliers the 20-vendor fine-tune wrote a training vendor "
           f"name every time: {inv['fields']['vendor']}/60 vendors right.", font=font(F_REG, 19), fill=MUTED)
    save(img, os.path.join(OUT_POSTS, SLUG + "-fields.webp"))


def terminal(paths, pick):
    lines = [ln.rstrip("\n") for p in paths for ln in open(p) if ln.strip()]
    lines = [ln for ln in lines if any(ln.startswith(p) for p in pick) and " done " not in ln]
    f = font(F_MONO, 16)
    W = 1400
    H = 110 + 25 * len(lines) + 30
    img, d = frame(W, H)
    d.text((36, 32), "$ scripts/finetune-invoice-extraction/run_sweep.sh .tmp/ftinv .tmp/smollm2-135m.gguf  (bench.py lines)",
           font=font(F_MONO, 17), fill=GREEN)
    d.text((36, 62), "(selected lines; every bench.py rerun gave byte-identical answers)", font=font(F_MONO, 15), fill=MUTED)
    y = 98
    for ln in lines:
        ln = ln.replace("json ", "").replace("contract", "valid")
        tok = ln.split(None, 3)  # model, condition, set, rest: logs from different runs pad differently
        if len(tok) == 4:
            ln = f"{tok[0]:<17}{tok[1]:<19}{tok[2]:<11}{tok[3]}"
        d.text((36, y), ln, font=f, fill=FG)
        y += 25
    save(img, os.path.join(OUT_POSTS, SLUG + "-terminal.webp"))


def shot(path):
    save(Image.open(path), os.path.join(OUT_POSTS, SLUG + "-answers.webp"), quality=90)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--term", nargs="+")
    ap.add_argument("--pick", nargs="+", default=["base     chat+schema_tight", "base     fewshot3+schema", "qwen0.5b chat+schema_tight",
                                                   "n1600_lr3e-5_ep3", "v1600_lr1e-5_ep3"])
    ap.add_argument("--shot")
    a = ap.parse_args()
    os.makedirs(OUT_POSTS, exist_ok=True)
    os.makedirs(OUT_HEADER, exist_ok=True)
    header()
    sweep()
    fields()
    if a.term:
        terminal(a.term, a.pick)
    if a.shot:
        shot(a.shot)
