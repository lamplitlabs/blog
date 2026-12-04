#!/usr/bin/env python3
"""Build the webp images for the "Go generics and GC shapes" post.

Usage: python3 scripts/go-generics-shapes/gen_images.py <work-dir>

Reads scripts/data/go-generics-shapes-m2pro.json (from summarise.py), plus
the objdump and -gcflags=-m=2 text that measure.sh saved and the pprof
screenshots that shots.sh saved in <work-dir>. Charts are drawn from the
JSON; terminal panels print captured lines verbatim (rows selected and
columns dropped, not edited). Screenshots are cropped, not resized. The
header is 1600x840 (40:21, the ratio Chirpy's preview box uses). Webp q85.
"""
import json
import os
import re
import sys

from PIL import Image, ImageDraw, ImageFont

WORK = sys.argv[1] if len(sys.argv) > 1 else "go-generics-shapes-work"
DATA = "scripts/data/go-generics-shapes-m2pro.json"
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
YELLOW = (210, 168, 255)

D = json.load(open(DATA))
C = D["cells"]
SCAN_N = D["scan_n"]

LABEL = {
    "concrete": "hand-written loop, []Rec",
    "gen-func": "MaxFunc[Rec] + func literal",
    "gen-key": "MaxKey[Rec, uint64] + key func",
    "gen-method": "MaxBy[Rec], Less method",
    "gen-func-noinl": "MaxFunc[Rec], not inlined",
    "gen-lessof": "LessOf[Rec], inlined, method",
    "iface": "[]LessI interface values",
    "concrete-ptr": "hand-written loop, []*Rec",
    "gen-func-ptr": "MaxFunc[*Rec] + func literal",
    "gen-method-ptr": "MaxByP[*Rec], PLess method",
    "concrete-u64": "hand-written loop, []uint64",
    "ordered-u64": "MaxOrdered[uint64]",
}
COLOUR = {
    "concrete": GREEN, "concrete-ptr": GREEN, "concrete-u64": GREEN,
    "gen-func": GO_CYAN, "gen-key": GO_CYAN, "gen-func-ptr": GO_CYAN, "ordered-u64": GO_CYAN,
    "gen-method": ORANGE, "gen-method-ptr": ORANGE, "gen-lessof": ORANGE,
    "gen-func-noinl": PURPLE, "iface": RED,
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


def scan(v):
    return C[f"scan/{v}/{SCAN_N}"]


def hbars(d, rows, x0, x1, y, bar_h, gap, vmax, label_w, label_font=30, value_font=28):
    """rows: (label, value, colour, note). Bars from x0 to at most x1."""
    for label, val, col, note in rows:
        d.text((x0 - label_w, y + (bar_h - label_font) / 2 - 2), label, font=font(F_REG, label_font), fill=FG)
        w = max(4, (x1 - x0) * val / vmax)
        d.rounded_rectangle((x0, y, x0 + w, y + bar_h), radius=6, fill=col)
        txt = f"{val:.2f}" + (f"  {note}" if note else "")
        d.text((x0 + w + 14, y + (bar_h - value_font) / 2 - 2), txt, font=font(F_BOLD, value_font), fill=FG)
        y += bar_h + gap
    return y


def header():
    W, H = 1600, 840
    img, d = frame(W, H)
    d.text((56, 44), "Go generics: one GC shape, one dictionary call", font=font(F_BOLD, 54), fill=FG)
    d.text((56, 118), f"CPU cycles per element to find the max of {SCAN_N:,} 16-byte records "
           f"(median of {D['reps']} runs, Apple M2 Pro, go1.27.4)", font=font(F_REG, 28), fill=MUTED)
    base = scan("concrete")["cycles_per_op_median"]
    order = ["concrete", "gen-func", "gen-method", "gen-lessof", "iface"]
    rows = []
    for v in order:
        c = scan(v)["cycles_per_op_median"]
        rows.append((LABEL[v], c, COLOUR[v], "" if v == "concrete" else f"({c / base:.1f}x)"))
    vmax = max(r[1] for r in rows)
    y = hbars(d, rows, 560, 1330, 200, 84, 34, vmax, 500, label_font=32, value_font=34)
    d.text((56, y + 4), "Green: hand-written. Cyan: generic, comparison passed as a func and inlined. "
           "Orange: generic, comparison", font=font(F_REG, 24), fill=MUTED)
    d.text((56, y + 38), "through a method of the type parameter, called via the dictionary. "
           "Red: plain interface values.", font=font(F_REG, 24), fill=MUTED)
    save(img, os.path.join(OUT_HEADER, "go-generics-gc-shape-dictionaries.webp"))


def scan_chart():
    W = 1600
    groups = [
        ("16-byte struct values: []Rec",
         ["concrete", "gen-func", "gen-key", "gen-method", "gen-func-noinl", "gen-lessof", "iface"]),
        ("pointers: []*Rec (every pointer type is one GC shape)", ["concrete-ptr", "gen-func-ptr", "gen-method-ptr"]),
        ("basic type: []uint64 (keys only)", ["concrete-u64", "ordered-u64"]),
    ]
    bar_h, gap = 46, 14
    H = 170 + sum(70 + len(vs) * (bar_h + gap) for _, vs in groups) + 70
    img, d = frame(W, H)
    d.text((48, 36), "Cycles per element, find-the-max scan", font=font(F_BOLD, 42), fill=FG)
    d.text((48, 92), f"{SCAN_N:,} elements x 50,000 passes per run, median of {D['reps']} runs; "
           "instructions retired per element in brackets", font=font(F_REG, 26), fill=MUTED)
    vmax = max(scan(v)["cycles_per_op_median"] for _, vs in groups for v in vs)
    y = 160
    for title, vs in groups:
        d.text((48, y + 10), title, font=font(F_BOLD, 28), fill=BLUE)
        y += 60
        rows = [(LABEL[v], scan(v)["cycles_per_op_median"], COLOUR[v],
                 f"[{scan(v)['instructions_per_op_median']:.0f} ins]") for v in vs]
        y = hbars(d, rows, 540, 1300, y, bar_h, gap, vmax, 492, label_font=27, value_font=26)
        y += 10
    allv = [v for _, vs in groups for v in vs]
    spread = max(max(abs(scan(v)["cycles_per_op_min"] / scan(v)["cycles_per_op_median"] - 1),
                     abs(scan(v)["cycles_per_op_max"] / scan(v)["cycles_per_op_median"] - 1)) for v in allv)
    wall = [scan(v)["ns_per_op_max"] / scan(v)["ns_per_op_min"] for v in allv]
    d.text((48, H - 62), f"Every run's cycles per element are within {spread * 100:.0f}% of its row's median; "
           f"wall time per element on the loaded host varied {min(wall):.1f}x to {max(wall):.1f}x between runs.",
           font=font(F_REG, 22), fill=MUTED)
    save(img, os.path.join(OUT_POSTS, "go-generics-scan-cycles.webp"))


def sort_chart():
    W = 1600
    order = ["slices-func", "slices-func-ptr", "sort-interface", "sort-slice", "slices-u64"]
    lab = {
        "slices-func": "slices.SortFunc([]Rec, cmp)",
        "slices-func-ptr": "slices.SortFunc([]*Rec, cmp)",
        "sort-interface": "sort.Sort(sort.Interface)",
        "sort-slice": "sort.Slice(less closure)",
        "slices-u64": "slices.Sort([]uint64) keys only",
    }
    col = {"slices-func": GO_CYAN, "slices-func-ptr": GO_CYAN, "sort-interface": ORANGE,
           "sort-slice": RED, "slices-u64": GREEN}
    bar_h, gap = 48, 14
    H = 170 + len(D["sort_n"]) * (70 + len(order) * (bar_h + gap)) + 60
    img, d = frame(W, H)
    d.text((48, 36), "Sorting 16-byte records by key: cycles per element per sort", font=font(F_BOLD, 42), fill=FG)
    d.text((48, 92), f"median of {D['reps']} runs; relative to slices.SortFunc on []Rec in brackets",
           font=font(F_REG, 26), fill=MUTED)
    y = 160
    for n in D["sort_n"]:
        d.text((48, y + 10), f"n = {n:,}", font=font(F_BOLD, 28), fill=BLUE)
        y += 60
        base = C[f"sort/slices-func/{n}"]["cycles_per_op_median"]
        rows = []
        for v in order:
            c = C[f"sort/{v}/{n}"]["cycles_per_op_median"]
            rows.append((lab[v], c / n, col[v], f"({c / base:.2f}x)"))
        vmax = max(r[1] for r in rows)
        y = hbars(d, rows, 560, 1320, y, bar_h, gap, vmax * 1.0, 512, label_font=27, value_font=26)
        y += 10
    save(img, os.path.join(OUT_POSTS, "go-generics-sort-cycles.webp"))


def terminal(lines, out, width=1600, title="zsh", size=19, colour=None):
    f = font(F_MONO, size)
    lh = size + 9
    H = 70 + lh * len(lines) + 30
    img, d = frame(width, H)
    for i, c in enumerate((RED, ORANGE, GREEN)):
        d.ellipse((34 + i * 26, 30, 48 + i * 26, 44), fill=c)
    d.text((width / 2 - len(title) * 5, 26), title, font=font(F_REG, 18), fill=MUTED)
    y = 66
    for line in lines:
        fill = colour(line) if colour else FG
        d.text((34, y), line, font=f, fill=fill)
        y += lh
    save(img, os.path.join(OUT_POSTS, out))


def read(name):
    return open(os.path.join(WORK, name)).read().splitlines()


SHAPE = "go.shape.struct { Key uint64; ID uint32; Score float32 }"


def short(s):
    return s.replace(SHAPE, "go.shape.struct{...}")


def compiler_panel():
    inline = read("inline.txt")
    shapes = read("shapes.txt")

    def pick(pat):
        for line in inline:
            if re.search(pat, line):
                line = re.sub(r" with cost (\d+) as: .*", r" with cost \1 as: ...", line)
                return short(line)
        raise SystemExit("no inline line for " + pat)

    lines = ["$ go tool nm bin/gshape | grep 'rec\\.\\(Max\\|LessOf\\).*\\[' | sed ... | sort -u"]
    lines += ["  " + short(s) for s in shapes]
    lines += ["", "$ go build -gcflags=-m=2 . 2>&1 | grep 'rec\\.\\(Max\\|LessOf\\)'  # selected lines"]
    for pat in (r"cannot inline rec\.MaxBy\[go\.shape\.struct",
                r"cannot inline rec\.MaxByP\[go\.shape",
                r"can inline rec\.MaxFunc\[go\.shape\.struct",
                r"inlining call to rec\.MaxFunc\[go\.shape\.struct",
                r"can inline rec\.LessOf\[go\.shape\.struct",
                r"inlining call to rec\.LessOf\[go\.shape\.struct"):
        lines.append("  " + pick(pat))

    def colour(line):
        if line.startswith("$"):
            return BLUE
        if "cannot inline" in line:
            return ORANGE
        if "inlining call" in line or "can inline" in line:
            return GREEN
        return FG
    terminal(lines, "go-generics-compiler-shapes.webp", title="what the compiler made: shapes and inlining",
             size=18, colour=colour)


def objdump_cols(line):
    # objdump lines: "  file:line\t0xaddr\tenc\t\tINSTR ..." -> (file:line, INSTR)
    f = [x for x in line.split("\t") if x.strip()]
    return f[0].strip(), f[3].strip() if len(f) > 3 else ""


def asm_panel():
    m = [objdump_cols(x) for x in read("asm-maxby-shape.txt")[1:]]
    # The MaxBy loop body: from the element load to the back edge (rec.go:46-48).
    i0 = next(i for i, (_, ins) in enumerate(m) if ins.startswith("CMP $0, R7"))
    i1 = next(i for i in range(i0, len(m)) if m[i][1].startswith("JMP") and m[i][0].endswith(":47"))
    left = m[i0:i1 + 1]
    r = [objdump_cols(x) for x in read("asm-runscan.txt")[1:]]
    j = next(i for i, (loc, ins) in enumerate(r) if ins == "NOOP" and loc.endswith("rec.go:70"))
    j0 = j - 2
    j1 = next(i for i in range(j, len(r)) if r[i][1].startswith("BGT"))
    right = r[j0:j1 + 1]
    f = font(F_MONO, 19)
    lh = 28
    W = 1600
    H = 150 + lh * max(len(left), len(right)) + 70
    img, d = frame(W, H)
    d.text((40, 30), "rec.MaxBy[go.shape.struct{...}]: Less via dictionary", font=font(F_BOLD, 26), fill=ORANGE)
    d.text((40, 66), f"the loop as objdump prints it: {len(left)} instructions, 1 indirect CALL", font=font(F_REG, 22), fill=MUTED)
    d.text((830, 30), "MaxFunc[Rec] inlined into runScan, func literal inlined", font=font(F_BOLD, 26), fill=GO_CYAN)
    d.text((830, 66), f"the whole loop: {len(right)} instructions, no call", font=font(F_REG, 22), fill=MUTED)
    d.line((800, 30, 800, H - 30), fill=BORDER, width=2)
    for col, rows, x in ((0, left, 40), (1, right, 830)):
        y = 116
        for loc, ins in rows:
            hot = ins.startswith("CALL (") or ins.startswith("CSEL") or ins.startswith("MOVD (R0), R4")
            d.text((x, y), f"{loc:<12} {ins}", font=f, fill=(RED if ins.startswith("CALL (") else
                                                             GREEN if ins.startswith("CSEL") else
                                                             YELLOW if hot else FG))
            y += lh
    d.text((40, H - 52), "go tool objdump, go1.27.4 arm64. Left: MOVD (R0), R4 loads Less's address from the "
           "dictionary in R0; CALL (R4) calls it for every element.", font=font(F_REG, 20), fill=MUTED)
    save(img, os.path.join(OUT_POSTS, "go-generics-asm-dictionary-call.webp"))


def flames():
    shots = os.path.join(WORK, "shots")

    def content(im):
        w, h = im.size
        bg = im.getpixel((w - 5, h - 5))
        last = 0
        for y in range(h):
            if any(sum(abs(a - b) for a, b in zip(im.getpixel((x, y)), bg)) > 30 for x in range(0, w, 4)):
                last = y
        return im.crop((0, 0, w, min(h, last + 16)))

    parts = []
    for name, label in (("flame-gen-method.png", "MaxBy[Rec]: Less method through the dictionary"),
                        ("flame-gen-func.png", "MaxFunc[Rec] + func literal: inlined into main.runScan")):
        parts.append((label, content(Image.open(os.path.join(shots, name)).convert("RGB"))))
    pad, lab = 24, 50
    W = parts[0][1].width + 2 * pad
    H = pad + sum(lab + a.height + pad for _, a in parts)
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    y = pad
    for label, a in parts:
        d.text((pad, y + 8), label, font=font(F_BOLD, 24), fill=FG)
        y += lab
        img.paste(a, (pad, y))
        y += a.height + pad
    save(img, os.path.join(OUT_POSTS, "go-generics-pprof-flame-method-vs-func.webp"))
    s = content(Image.open(os.path.join(shots, "flame-sort-slice.png")).convert("RGB"))
    img = Image.new("RGB", (s.width + 2 * pad, s.height + 2 * pad + lab), BG)
    d = ImageDraw.Draw(img)
    d.text((pad, pad + 8), "sort.Slice on 100,000 records: reflectlite.Swapper and typedmemmove", font=font(F_BOLD, 24),
           fill=FG)
    img.paste(s, (pad, pad + lab))
    save(img, os.path.join(OUT_POSTS, "go-generics-pprof-flame-sort-slice.webp"))


if __name__ == "__main__":
    header()
    scan_chart()
    sort_chart()
    compiler_panel()
    asm_panel()
    flames()
