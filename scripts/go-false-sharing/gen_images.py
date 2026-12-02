#!/usr/bin/env python3
"""Build the webp images for the "Go false sharing on Apple silicon" post.

Usage: python3 scripts/go-false-sharing/gen_images.py <work-dir>

Reads scripts/data/go-false-sharing-m2pro.json (from summarise.py), plus
layout.txt and the pprof screenshots and text reports that shots.sh saved in
<work-dir>. Charts are drawn from the JSON; terminal panels print captured
lines verbatim (rows selected, not edited). Screenshots are cropped, not
resized. Webp quality 85.
"""
import json
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFont

WORK = sys.argv[1] if len(sys.argv) > 1 else "go-false-sharing-work"
DATA = "scripts/data/go-false-sharing-m2pro.json"
OUT_POSTS = "assets/img/posts/performance"
OUT_HEADER = "assets/img/headers/performance"

F_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
F_REG = "/System/Library/Fonts/Supplemental/Arial.ttf"
F_MONO = "/System/Library/Fonts/Menlo.ttc"

BG = (13, 17, 23)
PANEL = (22, 27, 34)
BORDER = (48, 54, 61)
GRID = (36, 42, 50)
FG = (230, 237, 243)
MUTED = (139, 148, 158)
BLUE = (88, 166, 255)
GREEN = (63, 185, 80)
ORANGE = (240, 136, 62)
RED = (248, 81, 73)
PURPLE = (188, 140, 255)
GO_CYAN = (0, 173, 216)

D = json.load(open(DATA))
C = D["cells"]
R = D["ratios"]

LAYOUT_COL = {"shared": RED, "packed": ORANGE, "pad64": PURPLE, "pad128": GO_CYAN, "local": GREEN,
              "packed-plain": ORANGE, "pad128-plain": GO_CYAN}
LAYOUT_LABEL = {
    "shared": "one shared pair",
    "packed": "packed: 16 B a worker",
    "pad64": "padded to 64 B",
    "pad128": "padded to 128 B",
    "local": "local, flush once",
    "packed-plain": "packed, plain +=",
    "pad128-plain": "128 B, plain +=",
}


def font(path, size):
    return ImageFont.truetype(path, size)


def save(img, path, quality=85):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.convert("RGB").save(path, "WEBP", quality=quality, method=6)
    print("wrote", path, img.size, os.path.getsize(path), "bytes")


def frame(w, h):
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((12, 12, w - 12, h - 12), radius=12, fill=PANEL, outline=BORDER, width=2)
    return img, d


def cell(kind, layout, workers, work):
    return C[f"{kind}/{layout}/{workers}/{work}"]


def fmt(v):
    if v < 10:
        return f"{v:.2f}"
    return f"{v:,.1f}" if v < 100 else f"{v:,.0f}"


def hbars(d, rows, x0, x1, y, bar_h, gap, vmax, label_w, unit, label_font=32, value_font=30):
    """rows: (label, value, colour, note). Bars from x0 to at most x1."""
    for label, val, col, note in rows:
        d.text((x0 - label_w, y + (bar_h - label_font) / 2 - 2), label, font=font(F_REG, label_font), fill=FG)
        w = max(4, (x1 - x0) * val / vmax)
        d.rounded_rectangle((x0, y, x0 + w, y + bar_h), radius=6, fill=col)
        txt = f"{fmt(val)} {unit}" + (f"  {note}" if note else "")
        d.text((x0 + w + 14, y + (bar_h - value_font) / 2 - 2), txt, font=font(F_BOLD, value_font), fill=FG)
        y += bar_h + gap
    return y


# ------------------------------------------------------------ header (40:21)
def header():
    W, H = 1600, 840
    img, d = frame(W, H)
    d.text((64, 50), "False sharing in Go, measured", font=font(F_BOLD, 64), fill=FG)
    d.text((64, 132), "8 goroutines bump their own counters; only the memory layout changes. Apple M2 Pro, go1.27.4",
           font=font(F_REG, 28), fill=MUTED)
    d.text((64, 212), "ns per operation (FNV-hash a 64-byte record, then 2 atomic adds; median of "
           f"{D['reps']} runs)", font=font(F_BOLD, 28), fill=FG)
    base = cell("counters", "pad128", 8, "hash")["ns_per_op_median"]
    rows = []
    for l in ("shared", "packed", "pad64", "pad128", "local"):
        v = cell("counters", l, 8, "hash")["ns_per_op_median"]
        note = "" if l == "pad128" else f"({v / base:.1f}x)"
        rows.append((LAYOUT_LABEL[l], v, LAYOUT_COL[l], note))
    vmax = max(r[1] for r in rows)
    y = hbars(d, rows, 470, W - 330, 280, 70, 32, vmax, 406, "ns")
    ins = [cell("counters", l, 8, "hash")["instructions_per_op_median"] for l in ("shared", "packed", "pad64", "pad128", "local")]
    cyc = [cell("counters", l, 8, "hash")["cycles_per_op_median"] for l in ("shared", "packed", "pad64", "pad128", "local")]
    d.text((64, H - 96), f"Instructions per op: {min(ins):.0f} to {max(ins):.0f} in every layout. Cycles per op: {min(cyc):.0f} to {max(cyc):.0f}. "
           "The difference is one 128-byte line moving between cores.", font=font(F_REG, 23), fill=MUTED)
    save(img, os.path.join(OUT_HEADER, "go-false-sharing-cache-line-padding.webp"))


# ------------------------------------------------------------ scaling chart
def scaling():
    W, H = 1600, 900
    img, d = frame(W, H)
    d.text((56, 44), "Total throughput as goroutines are added (atomic counters, nothing else in the loop)",
           font=font(F_BOLD, 32), fill=FG)
    d.text((56, 92), f"million counter updates per second, all workers together; log scale; median of {D['reps']} runs, "
           f"{D['ops_per_worker']['tight']:,} ops per worker", font=font(F_REG, 24), fill=MUTED)
    x0, x1, y0, y1 = 160, 1180, 170, H - 110
    workers = [1, 2, 4, 8]
    layouts = ["shared", "packed", "pad64", "pad128"]
    vals = {l: [cell("counters", l, w, "tight")["mops_median"] for w in workers] for l in layouts}
    lo, hi = 1, 10 ** math.ceil(math.log10(max(max(v) for v in vals.values())))
    def ypos(v):
        return y1 - (y1 - y0) * (math.log10(v) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))
    def xpos(i):
        return x0 + (x1 - x0) * i / (len(workers) - 1)
    e = 0
    while 10 ** e <= hi:
        y = ypos(10 ** e)
        d.line((x0, y, x1, y), fill=GRID, width=2)
        t = f"{10 ** e:,}"
        d.text((x0 - 20 - d.textlength(t, font=font(F_REG, 24)), y - 14), t, font=font(F_REG, 24), fill=MUTED)
        e += 1
    for i, w in enumerate(workers):
        t = f"{w} goroutine" + ("s" if w > 1 else "")
        d.text((xpos(i) - d.textlength(t, font=font(F_REG, 24)) / 2, y1 + 18), t, font=font(F_REG, 24), fill=MUTED)
    for l in layouts:
        pts = [(xpos(i), ypos(v)) for i, v in enumerate(vals[l])]
        d.line(pts, fill=LAYOUT_COL[l], width=6, joint="curve")
        for p in pts:
            d.ellipse((p[0] - 9, p[1] - 9, p[0] + 9, p[1] + 9), fill=LAYOUT_COL[l])
    # legend with the 8-worker value
    ly = 200
    d.text((1240, ly - 10), "at 8 goroutines:", font=font(F_BOLD, 26), fill=FG)
    ly += 44
    for l in sorted(layouts, key=lambda l: -vals[l][-1]):
        d.rounded_rectangle((1240, ly + 6, 1268, ly + 30), radius=4, fill=LAYOUT_COL[l])
        d.text((1282, ly), LAYOUT_LABEL[l], font=font(F_REG, 26), fill=FG)
        d.text((1282, ly + 34), f"{fmt(vals[l][-1])} M/s", font=font(F_BOLD, 26), fill=LAYOUT_COL[l])
        ly += 96
    save(img, os.path.join(OUT_POSTS, "go-false-sharing-scaling.webp"))


# ------------------------------------------------------------ cycles vs instructions
def cycles():
    W, H = 1600, 760
    img, d = frame(W, H)
    d.text((56, 44), "Where the time goes: cycles, not instructions (8 goroutines, hash workload)",
           font=font(F_BOLD, 32), fill=FG)
    d.text((56, 92), "per operation, whole process, from /usr/bin/time -l (instructions retired, cycles elapsed); "
           f"median of {D['reps']} runs", font=font(F_REG, 24), fill=MUTED)
    layouts = ["shared", "packed", "pad64", "pad128", "local"]
    ins = {l: cell("counters", l, 8, "hash")["instructions_per_op_median"] for l in layouts}
    cyc = {l: cell("counters", l, 8, "hash")["cycles_per_op_median"] for l in layouts}
    vmax = max(max(ins.values()), max(cyc.values()))
    x0, x1 = 400, W - 260
    y = 170
    d.rounded_rectangle((x0, y, x0 + 26, y + 24), radius=4, fill=MUTED)
    d.text((x0 + 38, y - 2), "instructions per op", font=font(F_REG, 24), fill=FG)
    d.rounded_rectangle((x0 + 330, y, x0 + 356, y + 24), radius=4, fill=ORANGE)
    d.text((x0 + 368, y - 2), "cycles per op", font=font(F_REG, 24), fill=FG)
    y = 230
    for l in layouts:
        d.text((56, y + 24), LAYOUT_LABEL[l], font=font(F_REG, 30), fill=FG)
        for val, col in ((ins[l], MUTED), (cyc[l], ORANGE)):
            w = (x1 - x0) * val / vmax
            d.rounded_rectangle((x0, y, x0 + w, y + 32), radius=5, fill=col)
            d.text((x0 + w + 12, y + 1), f"{val:,.0f}", font=font(F_BOLD, 26), fill=FG)
            y += 38
        y += 22
    save(img, os.path.join(OUT_POSTS, "go-false-sharing-cycles-vs-instructions.webp"))


# ------------------------------------------------------------ plain vs atomic
def plain():
    W, H = 1600, 640
    img, d = frame(W, H)
    d.text((56, 44), "It is not an atomics problem: plain += on packed slots slows down too",
           font=font(F_BOLD, 32), fill=FG)
    d.text((56, 92), f"ns per op, 8 goroutines, median of {D['reps']} runs; each worker writes only its own slot, "
           "so the plain versions are race-free", font=font(F_REG, 24), fill=MUTED)
    rows = []
    for l in ("packed-plain", "pad128-plain"):
        rows.append((LAYOUT_LABEL[l] + " (tight)", cell("counters", l, 8, "tight")["ns_per_op_median"], LAYOUT_COL[l], ""))
    for l in ("packed-plain", "pad128-plain"):
        rows.append((LAYOUT_LABEL[l] + " (hash)", cell("counters", l, 8, "hash")["ns_per_op_median"], LAYOUT_COL[l], ""))
    # two groups on separate scales: tight is ~1 ns, hash is ~15-40 ns
    y = 170
    d.text((56, y), "tight loop: two += per op", font=font(F_BOLD, 26), fill=MUTED)
    y = hbars(d, rows[:2], 480, W - 300, y + 44, 56, 20, max(r[1] for r in rows[:2]), 424, "ns", 28, 28)
    y += 20
    d.text((56, y), "hash loop: FNV over 64 bytes, then two += per op", font=font(F_BOLD, 26), fill=MUTED)
    hbars(d, rows[2:], 480, W - 300, y + 44, 56, 20, max(r[1] for r in rows[2:]), 424, "ns", 28, 28)
    save(img, os.path.join(OUT_POSTS, "go-false-sharing-plain-vs-padded.webp"))


# ------------------------------------------------------------ SPSC ring
def ring():
    W, H = 1600, 560
    img, d = frame(W, H)
    d.text((56, 44), "Single-producer single-consumer ring: padding alone is not enough",
           font=font(F_BOLD, 32), fill=FG)
    d.text((56, 92), f"ns per item handed from one goroutine to another ({D['ring_items']:,} items, 1,024-slot ring); "
           f"median of {D['reps']} runs", font=font(F_REG, 24), fill=MUTED)
    rows = []
    labels = {"packed": "head, tail side by side", "padded": "head, tail on own lines",
              "cached": "own lines + cached index"}
    cols = {"packed": ORANGE, "padded": GO_CYAN, "cached": GREEN}
    base = cell("ring", "packed", 2, "spsc")["ns_per_op_median"]
    for v in ("packed", "padded", "cached"):
        val = cell("ring", v, 2, "spsc")["ns_per_op_median"]
        rows.append((labels[v], val, cols[v], "" if v == "packed" else f"({val / base:.2f}x)"))
    hbars(d, rows, 480, W - 330, 180, 70, 36, max(r[1] for r in rows), 424, "ns", 30, 30)
    save(img, os.path.join(OUT_POSTS, "go-false-sharing-spsc-ring.webp"))


# ------------------------------------------------------------ terminal panels
def terminal(lines, out, width=1600, title="zsh", colour=None, size=19):
    mono = font(F_MONO, size)
    line_h = int(size * 1.5)
    top = 56
    height = top + 24 + line_h * len(lines) + 24
    img, d = frame(width, height)
    for i, c in enumerate((RED, ORANGE, GREEN)):
        d.ellipse((34 + i * 26, 30, 48 + i * 26, 44), fill=c)
    tw = d.textlength(title, font=font(F_REG, 18))
    d.text(((width - tw) / 2, 26), title, font=font(F_REG, 18), fill=MUTED)
    y = top + 16
    for ln in lines:
        d.text((36, y), ln, font=mono, fill=colour(ln) if colour else FG)
        y += line_h
    save(img, os.path.join(OUT_POSTS, out))


def read(name):
    with open(os.path.join(WORK, name)) as fh:
        return [l.rstrip("\n") for l in fh]


def webtop():
    """The pprof web UI top table (line granularity) for both profiles, cropped
    to the first rows. Labels are parsed from the pprof -list text reports."""
    shots = os.path.join(WORK, "shots")

    def cum(layout):
        rows = read(os.path.join("shots", f"list-{layout}.txt"))
        total = rows[0].split()[1]
        i = next(k for k, l in enumerate(rows) if f'case "{layout}":' in l)
        adds, fnvl = [], ""
        for l in rows[i:i + 12]:
            f = l.split()
            if "c.n.Add(1)" in l or "c.sum.Add(v)" in l:
                adds.append("0" if f[1] == "." else f[1])
            if "fnv(buf" in l:
                fnvl = f[1]
        return total, adds, fnvl
    tp, ap, fp = cum("packed")
    tq, aq, fq = cum("pad128")
    rows_h = int(os.environ.get("TOP_CROP_H", "250"))
    parts = []
    for name, label in (
        ("top-packed.png", f"packed (16-byte slots, 8 per line): the two atomic adds hold {ap[0]} + {ap[1]} "
                           f"of {tp} CPU samples, fnv {fp}"),
        ("top-pad128.png", f"padded to 128 bytes: the same two adds hold {aq[0]} + {aq[1]} of {tq}, fnv {fq}"),
    ):
        im = Image.open(os.path.join(shots, name)).convert("RGB")
        parts.append((label, im.crop((0, 0, 1440, rows_h))))
    pad, lab = 24, 50
    H = pad + sum(lab + a.height + pad for _, a in parts)
    img = Image.new("RGB", (1440 + 2 * pad, H), BG)
    d = ImageDraw.Draw(img)
    y = pad
    for label, a in parts:
        d.text((pad, y + 8), label, font=font(F_BOLD, 24), fill=FG)
        y += lab
        img.paste(a, (pad, y))
        y += a.height + pad
    save(img, os.path.join(OUT_POSTS, "go-false-sharing-pprof-top.webp"))


if __name__ == "__main__":
    header()
    scaling()
    cycles()
    plain()
    ring()
    webtop()
