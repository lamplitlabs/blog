#!/usr/bin/env python3
"""Build the webp images for the "Rust dyn Trait vs enum vs generics" post.

Usage: python3 scripts/rust-dyn-dispatch/gen_images.py <work-dir>

Reads scripts/data/rust-dyn-dispatch-m2pro.json (summarise.py) for the charts
and, from <work-dir> (measure.sh), the otool disassembly in asm/ for the
machine-code panel. Every image is 40:21 (1600x840 header, 1500x788 body),
the theme's .preview-img aspect ratio. Panels print captured lines as they
are; nothing is typed in by hand.
"""
import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont

WORK = sys.argv[1] if len(sys.argv) > 1 else "dd-work"
DATA = "scripts/data/rust-dyn-dispatch-m2pro.json"
OUT_POSTS = "assets/img/posts/performance"
OUT_HEADER = "assets/img/headers/performance"
SLUG = "rust-dyn-trait-vs-enum-vs-generics"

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
RUST = (222, 165, 132)

D = json.load(open(DATA))
COL = {"dyn": RED, "dyn_scattered": ORANGE, "enum": BLUE, "split": GREEN, "generic": GREEN}
NAME = {
    "dyn": "Vec<Box<dyn Score>>",
    "dyn_scattered": "Box<dyn> on a scattered heap",
    "enum": "Vec<enum Item>",
    "split": "one Vec<T> per type, generic fn",
    "generic": "generic Chain<A, B, C, D>",
}


def font(path, size):
    return ImageFont.truetype(path, size)


def save(img, name, quality=88, header=False):
    path = os.path.join(OUT_HEADER if header else OUT_POSTS, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.convert("RGB").save(path, "WEBP", quality=quality, method=6)
    print("wrote", path, img.size, os.path.getsize(path), "bytes")


def cell(cmd, imp, shape, n):
    return next(c for c in D["cells"] if c["cmd"] == cmd and c["impl"] == imp and c["shape"] == shape and c["n"] == n)


def med(cmd, imp, shape, n):
    c = cell(cmd, imp, shape, n)
    return (c.get("ns_per_item") or c.get("ns_per_logit"))["median"]


def us(imp, gran, n=152064):
    return cell("sampler", imp, gran, n)["us_per_pass"]["median"]


def host():
    e = D["env"]
    return f'{e["cpu"]}, {e["os"]}, {e["rustc"].split(" (")[0]}, --release, median of 5 interleaved runs'


def frame(W, H):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((12, 12, W - 12, H - 12), radius=12, fill=PANEL, outline=BORDER, width=2)
    return img, d


def header():
    W, H = 1600, 840  # 40:21, so the theme's preview box crops nothing
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for x in range(0, W, 40):
        d.line((x, 0, x, H), fill=(20, 25, 32), width=1)
    for y in range(0, H, 40):
        d.line((0, y, W, y), fill=(20, 25, 32), width=1)
    d.text((80, 60), "for stage in &stages { x = stage.apply(x) }   // 4 stages, 152,064 logits",
           font=font(F_MONO, 26), fill=RUST)
    d.text((80, 108), "dyn Trait, enum or generics:", font=font(F_BOLD, 64), fill=FG)
    d.text((80, 184), "where you dispatch matters more", font=font(F_BOLD, 64), fill=FG)
    rows = [
        ("dyn", "element", "dyn, per logit"),
        ("enum", "element", "enum, per logit"),
        ("dyn", "slice", "dyn, per slice"),
        ("generic", "element", "generic, per logit"),
    ]
    mx = us("dyn", "element")
    y = 304
    for imp, gran, label in rows:
        v = us(imp, gran)
        d.text((80, y + 6), label, font=font(F_REG, 32), fill=FG)
        bw = max(8, 860 * v / mx)
        colour = GREEN if gran == "slice" or imp == "generic" else COL[imp]
        d.rounded_rectangle((400, y, 400 + bw, y + 48), radius=6, fill=colour)
        d.text((400 + bw + 16, y + 7), f"{v:,.0f} \u00b5s", font=font(F_BOLD, 32), fill=FG)
        y += 76
    d.text((80, y + 24), f"One pass over a Qwen-sized vocab. Moving the dyn call out of the inner loop: "
           f"{us('dyn', 'element') / us('dyn', 'slice'):.0f}x faster", font=font(F_BOLD, 32), fill=GREEN)
    d.text((80, y + 84), host(), font=font(F_REG, 26), fill=MUTED)
    save(img, f"{SLUG}.webp", quality=90, header=True)


def mixed_chart():
    W, H = 1500, 788
    img, d = frame(W, H)
    d.text((40, 34), "Summing 4 kinds of small item: nanoseconds per item", font=font(F_BOLD, 34), fill=FG)
    d.text((40, 82), "Lower is better. Same items, same score() bodies; only the container and the dispatch change.",
           font=font(F_REG, 22), fill=MUTED)
    groups = [
        (16384, "random", "16,384 items, kinds in random order (fits in cache)"),
        (1000000, "random", "1,000,000 items, kinds in random order"),
        (1000000, "sorted", "1,000,000 items, kinds sorted into 4 runs"),
    ]
    imps = ["dyn", "dyn_scattered", "enum", "split"]
    mx = max(med("mixed", i, o, n) for n, o, _ in groups for i in imps)
    y = 132
    row_h = 34
    for n, o, title in groups:
        d.text((40, y), title, font=font(F_BOLD, 24), fill=FG)
        y += 38
        for i in imps:
            v = med("mixed", i, o, n)
            d.text((60, y + 4), NAME[i], font=font(F_MONO, 19), fill=MUTED)
            x0 = 470
            bw = max(4, (W - 220 - x0) * v / mx)
            d.rounded_rectangle((x0, y + 3, x0 + bw, y + row_h - 5), radius=4, fill=COL[i])
            d.text((x0 + bw + 12, y + 4), f"{v:.2f} ns", font=font(F_BOLD, 21), fill=FG)
            y += row_h
        y += 22
        d.line((40, y - 12, W - 40, y - 12), fill=GRID, width=1)
    d.text((40, H - 62), host(), font=font(F_REG, 22), fill=MUTED)
    save(img, f"{SLUG}-mixed.webp")


def asm_panel():
    W, H = 1500, 788
    img, d = frame(W, H)
    for i, c in enumerate((RED, ORANGE, GREEN)):
        d.ellipse((34 + i * 26, 30, 48 + i * 26, 44), fill=c)
    title = "otool -tvV dyndispatch: the inner loops the compiler emitted (rustc 1.95.0, aarch64)"
    tw = d.textlength(title, font=font(F_REG, 19))
    d.text((W / 2 - tw / 2, 26), title, font=font(F_REG, 19), fill=MUTED)

    def body(name):
        lines = open(os.path.join(WORK, "asm", f"{name}.s")).read().splitlines()[1:]
        out = []
        for ln in lines:
            parts = ln.split("\t")
            if len(parts) >= 3:
                out.append((parts[0][-5:], parts[1], parts[2]))
            elif len(parts) == 2:
                out.append((parts[0][-5:], parts[1], ""))
        return out

    mono = font(F_MONO, 17)
    line_h = 23

    def column(x, name, label, pick, colour_of, note):
        d.text((x, 70), label, font=font(F_BOLD, 22), fill=FG)
        y = 108
        for addr, op, args in pick(body(name)):
            d.text((x, y), addr, font=mono, fill=MUTED)
            d.text((x + 70, y), op, font=mono, fill=colour_of(op))
            d.text((x + 200, y), args[:34], font=mono, fill=colour_of(op))
            y += line_h
        y = max(y + 10, 108 + 22 * line_h + 14) if len(note) < 5 else y + 18
        for i, ln in enumerate(note):
            d.text((x, y + i * 28), ln, font=font(F_REG, 21), fill=FG if i == 0 else MUTED)

    def dyn_colour(op):
        return RED if op in ("blr", "ldr", "ldp") else (FG if op.startswith(("cmp", "b.")) else MUTED)

    def dyn_pick(rows):
        # The outer loop: from the logit load to the branch back to it.
        start = next(i for i, r in enumerate(rows) if r[1] == "ldr" and r[2].startswith("s0"))
        head = rows[start][0]
        end = next(i for i, r in enumerate(rows) if i > start and r[1] == "b.ne" and r[2].endswith(head))
        return rows[start:end + 1]

    column(40, "run_dyn_element", "Vec<Box<dyn Stage>>, per logit (whole loop)", dyn_pick,
           dyn_colour,
           ["Inner loop, once per stage per logit: load the", "data and vtable pointers, load apply() from",
            "the vtable, blr (indirect call). The call", "boundary keeps the compiler from inlining or",
            "vectorising anything: "
            f"{med('sampler', 'dyn', 'element', 152064):.2f} ns per logit."])

    def gen_colour(op):
        return GREEN if op.endswith(".4s") or op.endswith(".16b") or op in ("ldp",) else MUTED

    def gen_pick(rows):
        start = next(i for i, r in enumerate(rows) if r[1] == "ldp" and r[2].startswith("q"))
        return rows[start:start + 22]

    column(780, "run_generic_element", "Chain<Temperature, Penalty, Bias, SoftClamp>", gen_pick,
           gen_colour,
           ["All 4 stages inlined into one loop body, 16", "logits per iteration in four 128-bit NEON",
            f"registers (first 22 of its instructions shown).", f"{med('sampler', 'generic', 'element', 152064):.2f} ns per logit."])
    save(img, f"{SLUG}-asm.webp")


if __name__ == "__main__":
    header()
    mixed_chart()
    asm_panel()
