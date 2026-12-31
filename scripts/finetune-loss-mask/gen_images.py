#!/usr/bin/env python3
"""Draw the webp images of the loss-mask post from scripts/data/finetune-loss-mask.json.

    python3 scripts/finetune-loss-mask/gen_images.py --labels .tmp/mask/labels.txt

--labels is the captured stdout of check_labels.py, drawn verbatim. Needs Pillow and the macOS fonts.
"""
import argparse
import json
import os

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
D = json.load(open(os.path.join(HERE, "..", "data", "finetune-loss-mask.json")))
POSTS, HEADERS, SLUG = "assets/img/posts/ai", "assets/img/headers/ai", "fine-tuning-loss-mask"
ARIAL = "/System/Library/Fonts/Supplemental/Arial%s.ttf"
BG, PANEL, BORDER = (13, 17, 23), (22, 27, 34), (48, 54, 61)
FG, MUTED, BLUE, ORANGE, GREEN, RED = (230, 237, 243), (157, 167, 177), (88, 166, 255), (240, 136, 62), (63, 185, 80), (248, 81, 73)
COL = {"all": BLUE, "0.1": GREEN, "answer": ORANGE}
NAME = {"all": "loss on every token", "0.1": "prompt tokens at weight 0.1", "answer": "loss on the answer only"}
# the first short training e-mail with a PO number, two lines left out
EXAMPLE = [("E-mail:\nplease find attached invoice PI-21876 from\nProseware, Inc. for security audit.\n"
            "Payment is due on 2026-02-10.\nPO number PO-810126.\nJSON:", False),
           (' {"vendor": "Proseware, Inc.", "invoice_number": "PI-21876", ..., "due_date": "2026-02-10", "po_number": "PO-810126"}', True)]


def font(size, bold=False, mono=False):
    return ImageFont.truetype("/System/Library/Fonts/Menlo.ttc" if mono else ARIAL % (" Bold" if bold else ""), size)


def canvas(w, h):
    im = Image.new("RGB", (w, h), BG)
    return im, ImageDraw.Draw(im)


def save(im, folder, name):
    os.makedirs(folder, exist_ok=True)
    p = os.path.join(folder, name + ".webp")
    im.save(p, "WEBP", quality=90, method=6)
    print(p, im.size, os.path.getsize(p))


def group(tag, lr, n, data):
    g = {}
    for r in D["runs"]:
        if (r["tag"], r["lr"], r["n"], r["data"]) == (tag, lr, n, data):
            g.setdefault(r["loss"], []).append(r)
    return {k: sorted(v, key=lambda r: r["seed"]) for k, v in g.items()}


def last(r, s="test_shift"):
    return r["epochs_scored"][-1]["sets"][s]


def wrap(d, text, f, width):
    out = []
    for para in text.split("\n"):
        line = ""
        for w in para.split(" "):
            t = (line + " " + w) if line else w
            if d.textlength(t, font=f) > width and line:
                out.append(line)
                line = w
            else:
                line = t
        out.append(line)
    return out


def example_panel(d, x, y, w, mode, size=22, lh=34):
    """The example, with the text that counts in the loss on a coloured ground."""
    f = font(size, mono=True)
    for text, is_answer in EXAMPLE:
        on = is_answer or mode == "all"
        for line in wrap(d, text.strip(), f, w):
            tw = d.textlength(line, font=f)
            if on:
                d.rectangle([x - 5, y - 3, x + tw + 5, y + lh - 7], fill=tuple(c // 3 for c in COL[mode]))
            d.text((x, y), line, font=f, fill=FG if on else MUTED)
            y += lh
    return y


RATES = ["1e-05", "3e-05", "0.0001", "0.0003", "0.001"]
RATE_LABEL = {"1e-05": "1e-5", "3e-05": "3e-5", "0.0001": "1e-4", "0.0003": "3e-4", "0.001": "1e-3"}


def rate_plot(d, x0, y0, x1, y1, size, dots=True):
    """Fully right answers on new suppliers against the learning rate; line = mean, dot = one seed."""
    rates = [r for r in RATES if group("smol", r, 400, "fixed")]
    X = lambda i: x0 + (x1 - x0) * (i + 0.5) / len(rates)
    Y = lambda v: y1 - (y1 - y0) * v / 60
    for t in range(0, 61, 15):
        d.line([x0, Y(t), x1, Y(t)], fill=BORDER, width=2)
        d.text((x0 - 14, Y(t)), str(t), font=font(size), fill=MUTED, anchor="rm")
    for i, r in enumerate(rates):
        d.text((X(i), y1 + 14), RATE_LABEL[r], font=font(size), fill=FG, anchor="ma")
    for mode, dx in (("all", -9), ("answer", 9)):
        pts = []
        for i, r in enumerate(rates):
            v = [last(q)["all_ok"] for q in group("smol", r, 400, "fixed").get(mode, [])]
            if not v:
                continue
            pts.append((X(i) + dx, Y(sum(v) / len(v))))
            for q in v if dots else []:
                d.ellipse([X(i) + dx - 7, Y(q) - 7, X(i) + dx + 7, Y(q) + 7], fill=tuple(c * 2 // 3 for c in COL[mode]))
        d.line(pts, fill=COL[mode], width=6, joint="curve")
        for x, y in pts:
            d.rectangle([x - 9, y - 9, x + 9, y + 9], fill=COL[mode], outline=BG, width=2)


def key(d, x, y, size, step):
    for mode in ("all", "answer"):
        d.rectangle([x, y + 4, x + 22, y + 26], fill=COL[mode])
        d.text((x + 34, y), NAME[mode][0].upper() + NAME[mode][1:], font=font(size, True), fill=COL[mode])
        x, y = x + step[0], y + step[1]


def header():
    """Home cards crop the sides of a header, so everything stays inside x = 150..1450."""
    im, d = canvas(1600, 840)
    d.text((150, 58), "Which tokens go in the loss?", font=font(72, True), fill=FG)
    d.text((150, 150), "Fine-tuning SmolLM2-135M on 400 invoice e-mails, at five learning rates", font=font(33), fill=MUTED)
    for i, mode in enumerate(("all", "answer")):
        y = 222 + i * 290
        d.rounded_rectangle([150, y, 790, y + 274], 18, fill=PANEL, outline=BORDER, width=2)
        d.text((176, y + 14), NAME[mode][0].upper() + NAME[mode][1:], font=font(30, True), fill=COL[mode])
        example_panel(d, 180, y + 60, 590, mode, 16, 22)
    d.rounded_rectangle([810, 222, 1450, 786], 18, fill=PANEL, outline=BORDER, width=2)
    d.text((838, 240), "New suppliers: fully right, of 60", font=font(30, True), fill=FG)
    rate_plot(d, 890, 306, 1426, 690, 24)
    d.text((1158, 738), "learning rate", font=font(26), fill=MUTED, anchor="ma")
    save(im, HEADERS, SLUG)


def rates():
    im, d = canvas(1600, 860)
    d.text((60, 36), "New suppliers: e-mails with all six fields right, of 60", font=font(42, True), fill=FG)
    d.text((60, 96), "SmolLM2-135M, 400 e-mails, 3 epochs. Square: mean. Dot: one run (seed).", font=font(28), fill=MUTED)
    key(d, 130, 152, 28, (520, 0))
    rate_plot(d, 130, 220, 1540, 750, 28)
    d.text((835, 804), "peak learning rate", font=font(28), fill=MUTED, anchor="ma")
    save(im, POSTS, SLUG + "-learning-rate")


def two_tests():
    """Every SmolLM2 run once: score on suppliers from training against score on new suppliers."""
    runs = [r for r in D["runs"] if r["tag"] == "smol" and r["loss"] in ("all", "answer")]
    im, d = canvas(1600, 900)
    d.text((60, 36), "The easy test set cannot tell these models apart", font=font(42, True), fill=FG)
    d.text((60, 96), f"All {len(runs)} runs, e-mails fully right of 60. Each run is one dot in each column.", font=font(28), fill=MUTED)
    key(d, 130, 152, 28, (520, 0))
    x0, x1, y0, y1 = 130, 1540, 220, 790
    Y = lambda v: y1 - (y1 - y0) * v / 60
    for t in range(0, 61, 15):
        d.line([x0, Y(t), x1, Y(t)], fill=BORDER, width=2)
        d.text((x0 - 14, Y(t)), str(t), font=font(28), fill=MUTED, anchor="rm")
    for cx, s, label in ((480, "test_in", "suppliers seen in training"), (1190, "test_shift", "new suppliers")):
        seen = {}
        for r in runs:
            seen.setdefault(last(r, s)["all_ok"], []).append(r["loss"])
        for v, modes in seen.items():
            for i, m in enumerate(sorted(modes)):
                x = cx + (i - (len(modes) - 1) / 2) * 26
                d.ellipse([x - 10, Y(v) - 10, x + 10, Y(v) + 10], fill=COL[m], outline=BG, width=2)
        d.text((cx, y1 + 22), label, font=font(30, True), fill=FG, anchor="ma")
    save(im, POSTS, SLUG + "-two-test-sets")


def labels(path):
    lines = ["$ python scripts/finetune-loss-mask/check_labels.py --model HuggingFaceTB/SmolLM2-135M-Instruct", ""]
    lines += open(path).read().rstrip().split("\n")
    im, d = canvas(1600, 60 + 36 * len(lines) + 30)
    d.rounded_rectangle([20, 20, 1580, im.height - 20], 14, fill=PANEL, outline=BORDER, width=2)
    y = 44
    for ln in lines:
        c = BLUE if ln.startswith("$") else FG if ln.startswith(("--loss", "DataC")) else RED if "NO," in ln else GREEN if ln.endswith(" yes") else MUTED
        d.text((50, y), ln, font=font(24, mono=True), fill=c)
        y += 36
    save(im, POSTS, SLUG + "-check-labels")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels")
    a = ap.parse_args()
    header()
    rates()
    two_tests()
    if a.labels:
        labels(a.labels)
