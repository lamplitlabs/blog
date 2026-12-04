#!/usr/bin/env python3
"""Build the webp images for the "Rust HashMap hashers vs HashDoS" post.

Usage: python3 scripts/rust-hashdos/gen_images.py <work-dir>

Reads scripts/data/rust-hashdos-m2pro.json (summarise.py) for the charts and,
from <work-dir> (measure.sh), keys.txt and the round-1 lines of runs.txt for
the terminal panel plus the flame-graph screenshots in shots/ (headless
chrome --screenshot of fx.svg and foldhash.svg). Terminal panels print the
captured lines as they are; nothing is typed in by hand. Screenshots are
pasted 1:1, not resized.
"""
import json
import math
import os
import sys

from PIL import Image, ImageDraw, ImageFont

WORK = sys.argv[1] if len(sys.argv) > 1 else "hashdos-work"
DATA = "scripts/data/rust-hashdos-m2pro.json"
OUT_POSTS = "assets/img/posts/performance"
OUT_HEADER = "assets/img/headers/performance"
SLUG = "rust-hashmap-hasher-hashdos"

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
HASHERS = ["sip", "fx", "fxseed", "foldhash", "ahash"]
NAME = {
    "sip": "std RandomState (SipHash-1-3)",
    "fx": "rustc_hash::FxBuildHasher",
    "fxseed": "FxSeededState, random seed",
    "foldhash": "foldhash::fast::RandomState",
    "ahash": "ahash::RandomState",
}
SHORT = {"sip": "SipHash (std)", "fx": "FxHash", "fxseed": "FxHash + seed", "foldhash": "foldhash", "ahash": "aHash"}
COL = {"sip": BLUE, "fx": RED, "fxseed": ORANGE, "foldhash": GREEN, "ahash": PURPLE}


def font(path, size):
    return ImageFont.truetype(path, size)


def save(img, name, quality=85, header=False):
    path = os.path.join(OUT_HEADER if header else OUT_POSTS, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.convert("RGB").save(path, "WEBP", quality=quality, method=6)
    print("wrote", path, img.size, os.path.getsize(path), "bytes")


def cell(cmd, h, keys, n):
    return next(c for c in D["cells"] if c["cmd"] == cmd and c["hasher"] == h and c["keys"] == keys and c["n"] == n)


def host():
    e = D["env"]
    return f'{e["cpu"]}, {e["os"]}, {e["rustc"].split(" (")[0]}, --release, median of 5 interleaved runs'


def frame(W, H):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((12, 12, W - 12, H - 12), radius=12, fill=PANEL, outline=BORDER, width=2)
    return img, d


def fmt_ms(ms):
    return f"{ms:,.0f} ms" if ms >= 100 else (f"{ms:.1f} ms" if ms >= 10 else f"{ms:.2f} ms")


def header():
    W, H = 1600, 840  # 40:21, the theme's .preview-img aspect ratio, so nothing is cropped
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for x in range(0, W, 40):
        d.line((x, 0, x, H), fill=(20, 25, 32), width=1)
    for y in range(0, H, 40):
        d.line((0, y, W, y), fill=(20, 25, 32), width=1)
    d.text((80, 64), "serde_json::from_slice::<HashMap<String, HashSet<u64, H>>>(body)", font=font(F_MONO, 28), fill=RUST)
    d.text((80, 112), "A 1 MB JSON body, 50,000 crafted ids:", font=font(F_BOLD, 64), fill=FG)
    d.text((80, 188), "which HashMap hasher survives it?", font=font(F_BOLD, 64), fill=FG)
    rows = ["fx", "sip", "foldhash", "ahash"]
    mx = cell("json", "fx", "crafted", 50000)["parse_ms"]["median"]
    y = 312
    for h in rows:
        ms = cell("json", h, "crafted", 50000)["parse_ms"]["median"]
        d.text((80, y + 6), SHORT[h], font=font(F_REG, 32), fill=FG)
        bw = max(8, 900 * ms / mx)
        d.rounded_rectangle((360, y, 360 + bw, y + 48), radius=6, fill=COL[h])
        d.text((360 + bw + 16, y + 7), fmt_ms(ms), font=font(F_BOLD, 32), fill=FG)
        y += 76
    fx = cell("json", "fx", "crafted", 50000)["parse_ms"]["median"]
    fr = cell("json", "fx", "random", 50000)["parse_ms"]["median"]
    d.text((80, y + 26), f"FxHash: {fx / fr:,.0f}x slower than the same body with random ids ({fmt_ms(fr)})",
           font=font(F_BOLD, 34), fill=RED)
    d.text((80, y + 84), f'{D["env"]["cpu"]}, {D["env"]["rustc"].split(" (")[0]}, serde_json 1.0.154, '
           f"hashbrown via std, median of 5 runs", font=font(F_REG, 26), fill=MUTED)
    save(img, f"{SLUG}.webp", quality=90, header=True)


def benign_chart():
    W = 1500
    groups = [("u64", "1,000,000 random u64 keys"), ("str", "1,000,000 string ids (\"doc_\" + 16 hex digits)")]
    row_h = 40
    H = 150 + len(groups) * (60 + len(HASHERS) * row_h + 30) + 70
    img, d = frame(W, H)
    d.text((40, 36), "Ordinary keys: nanoseconds per insert and per lookup hit, by hasher", font=font(F_BOLD, 32), fill=FG)
    d.text((40, 84), "Lower is better. Same std::collections::HashMap (hashbrown), only the BuildHasher changes.",
           font=font(F_REG, 22), fill=MUTED)
    y = 150
    mx = max(cell("benign", h, k, 1000000)["insert_ns_per_key"]["median"] for h in HASHERS for k, _ in groups)
    x0, bwmax = 470, 420
    for k, title in groups:
        d.text((40, y), title, font=font(F_BOLD, 26), fill=FG)
        d.text((x0, y + 4), "insert", font=font(F_REG, 22), fill=MUTED)
        d.text((x0 + bwmax + 140, y + 4), "lookup (hit)", font=font(F_REG, 22), fill=MUTED)
        y += 48
        for h in HASHERS:
            c = cell("benign", h, k, 1000000)
            ins, look = c["insert_ns_per_key"]["median"], c["lookup_ns_per_key"]["median"]
            d.text((40, y + 6), NAME[h], font=font(F_REG, 23), fill=FG)
            bw = max(4, bwmax * ins / mx)
            d.rounded_rectangle((x0, y + 4, x0 + bw, y + row_h - 6), radius=4, fill=COL[h])
            d.text((x0 + bw + 10, y + 6), f"{ins:.1f} ns", font=font(F_BOLD, 21), fill=FG)
            x1 = x0 + bwmax + 140
            bw = max(4, (W - 160 - x1) * look / mx)
            d.rounded_rectangle((x1, y + 4, x1 + bw, y + row_h - 6), radius=4, fill=COL[h])
            d.text((x1 + bw + 10, y + 6), f"{look:.1f} ns", font=font(F_BOLD, 21), fill=FG)
            y += row_h
        y += 30
        d.line((40, y - 16, W - 40, y - 16), fill=GRID, width=1)
    d.text((40, y + 8), host(), font=font(F_REG, 22), fill=MUTED)
    save(img, f"{SLUG}-benign.webp")


def attack_chart():
    W, H = 1500, 900
    img, d = frame(W, H)
    d.text((40, 36), "Inserting n crafted u64 keys into a HashSet: total time (log scale)", font=font(F_BOLD, 32), fill=FG)
    d.text((40, 84), "Keys k = i * inverse(FxHash multiplier): every key gets the same FxHash bucket and tag. "
           "Dashed: the same n random keys.", font=font(F_REG, 22), fill=MUTED)
    ns = [1000, 2000, 5000, 10000, 20000, 50000]
    L, R, T, B = 150, W - 330, 150, H - 140
    lo, hi = -2, 4  # 0.01 ms .. 10,000 ms

    def X(n):
        return L + (R - L) * (math.log10(n) - 3) / (math.log10(50000) - 3)

    def Y(ms):
        return B - (B - T) * (math.log10(ms) - lo) / (hi - lo)

    for e in range(lo, hi + 1):
        y = Y(10 ** e)
        d.line((L, y, R, y), fill=GRID, width=1)
        lab = f"{10 ** e:,.2f}".rstrip("0").rstrip(".") + " ms"
        d.text((L - 12 - d.textlength(lab, font=font(F_REG, 20)), y - 12), lab, font=font(F_REG, 20), fill=MUTED)
    for n in ns:
        x = X(n)
        d.line((x, T, x, B), fill=GRID, width=1)
        lab = f"{n:,}"
        d.text((x - d.textlength(lab, font=font(F_REG, 20)) / 2, B + 10), lab, font=font(F_REG, 20), fill=MUTED)
    d.text(((L + R) / 2 - 80, B + 44), "keys inserted (n)", font=font(F_REG, 22), fill=MUTED)
    ends = []
    for h in HASHERS:
        for kind in ("random", "crafted"):
            pts = [(X(n), Y(cell("attack", h, kind, n)["insert_ms"]["median"])) for n in ns]
            if kind == "random":
                for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
                    steps = 12
                    for s in range(0, steps, 2):
                        a, b = s / steps, (s + 1) / steps
                        d.line((x1 + (x2 - x1) * a, y1 + (y2 - y1) * a, x1 + (x2 - x1) * b, y1 + (y2 - y1) * b),
                               fill=COL[h], width=2)
            else:
                d.line(pts, fill=COL[h], width=4)
                for x, y in pts:
                    d.ellipse((x - 5, y - 5, x + 5, y + 5), fill=COL[h])
                ends.append((pts[-1][1], h))
    # labels at the right end, nudged apart
    ends.sort()
    last = -100
    for y, h in ends:
        y = max(y, last + 30)
        ms = cell("attack", h, "crafted", 50000)["insert_ms"]["median"]
        d.text((R + 16, y - 12), f"{SHORT[h]}  {fmt_ms(ms)}", font=font(F_BOLD, 21), fill=COL[h])
        last = y
    d.text((40, H - 64), host(), font=font(F_REG, 22), fill=MUTED)
    save(img, f"{SLUG}-attack-scaling.webp")


def terminal(lines, name, width=1500, title="zsh", colour=None, size=18):
    mono = font(F_MONO, size)
    line_h = int(size * 1.45)
    top = 56
    height = top + 24 + line_h * len(lines) + 24
    img, d = frame(width, height)
    for i, c in enumerate((RED, ORANGE, GREEN)):
        d.ellipse((34 + i * 26, 30, 48 + i * 26, 44), fill=c)
    tw = d.textlength(title, font=font(F_REG, 18))
    d.text((width / 2 - tw / 2, 26), title, font=font(F_REG, 18), fill=MUTED)
    y = top + 16
    for ln in lines:
        d.text((36, y), ln, font=mono, fill=colour(ln) if colour else FG)
        y += line_h
    save(img, name)


def keys_panel():
    keys = open(os.path.join(WORK, "keys.txt")).read().splitlines()[:5]
    runs = [ln.split(" ", 1)[1] for ln in open(os.path.join(WORK, "runs.txt"))
            if ln.startswith("rep=1 ") and " n=20000 " in ln and "cmd=attack" in ln]
    runs = [" ".join(p for p in r.split() if not p.startswith(("insert_ns_per_key", "len="))) for r in runs]
    lines = ["$ ./hashdos keys 5      # k = (i+1) * inverse(0xf1357aea2e62a9c5) mod 2^64"] + keys + [
        "", "$ ./hashdos attack <hasher> <random|crafted> 20000   # round 1 of 5"] + runs

    def colour(ln):
        if ln.startswith("$"):
            return BLUE
        if ln.startswith("key="):
            return FG
        if "keys=crafted" in ln and ("hasher=fx " in ln or "hasher=fxseed " in ln):
            return RED
        if "keys=crafted" in ln:
            return GREEN
        return MUTED

    terminal(lines, f"{SLUG}-keys-terminal.webp", width=1500,
             title="crafted keys: FxHash puts every one in the same slot, seeded or not", colour=colour, size=17)


def flames():
    a = Image.open(os.path.join(WORK, "shots", "fx.png")).convert("RGB")
    b = Image.open(os.path.join(WORK, "shots", "foldhash.png")).convert("RGB")
    pad, lab = 24, 50
    W = max(a.width, b.width) + 2 * pad
    H = a.height + b.height + 2 * lab + 3 * pad
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    y = pad
    p = D["profile"]
    fx_ins = p["fx"]["leaf"].get("hashbrown::map::HashMap<K,V,S,A>::insert", 0) / p["fx"]["samples"]
    for im, t in ((a, f"FxHash: {fx_ins:.0%} of samples are inside insert itself, probing the one long chain"),
                  (b, "foldhash, same keys: most time is the table growing (reserve_rehash), as with any keys")):
        d.text((pad, y + 10), t, font=font(F_BOLD, 24), fill=FG)
        y += lab
        img.paste(im, (pad, y))
        y += im.height + pad
    save(img, f"{SLUG}-flamegraphs.webp")


if __name__ == "__main__":
    header()
    benign_chart()
    attack_chart()
    keys_panel()
    flames()
