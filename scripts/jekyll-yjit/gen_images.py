#!/usr/bin/env python3
"""Draw the images for the "Ruby YJIT on a Jekyll build" post.

Usage: python3 scripts/jekyll-yjit/gen_images.py

Every number comes from scripts/data/jekyll-yjit.json (summarise.py). Images
are 40:21, the theme's .preview-img aspect ratio, so nothing is cropped.
"""
import json
import os

from PIL import Image, ImageDraw, ImageFont

D = json.load(open("scripts/data/jekyll-yjit.json"))
SLUG = "ruby-yjit-jekyll-build"
F_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
F_REG = "/System/Library/Fonts/Supplemental/Arial.ttf"
F_MONO = "/System/Library/Fonts/Menlo.ttc"
BG, PANEL, BORDER, GRID = (13, 17, 23), (22, 27, 34), (48, 54, 61), (33, 38, 45)
FG, MUTED = (230, 237, 243), (139, 148, 158)
GREY, RED, GREEN = (110, 118, 129), (224, 82, 82), (63, 185, 80)
E = D["env"]
HOST = f'{E["cpu"]}, {E["os"]}, Ruby 3.3.5, {E["jekyll"].replace("jekyll", "Jekyll")}, {E["posts"]} posts'


def font(path, size):
    return ImageFont.truetype(path, size)


def save(img, folder, name):
    path = f"assets/img/{folder}/performance/{name}.webp"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.save(path, "WEBP", quality=90, method=6)
    print("wrote", path, img.size, os.path.getsize(path), "bytes")


def frame(W, H, title, sub):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((12, 12, W - 12, H - 12), radius=12, fill=PANEL, outline=BORDER, width=2)
    d.text((50, 38), title, font=font(F_BOLD, 38), fill=FG)
    d.text((50, 90), sub, font=font(F_REG, 25), fill=MUTED)
    return img, d


def pct(ratio):
    return f"{abs(1 - ratio) * 100:.0f}% {'less' if ratio < 1 else 'more'} time"


def header():
    W, H = 1600, 840
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for x in range(0, W, 40):
        d.line((x, 0, x, H), fill=(20, 25, 32))
    for y in range(0, H, 40):
        d.line((0, y, W, y), fill=(20, 25, 32))
    d.text((80, 64), "RUBY_YJIT_ENABLE=1 bundle exec jekyll build", font=font(F_MONO, 34), fill=RED)
    d.text((80, 122), "Ruby YJIT on a Jekyll build", font=font(F_BOLD, 72), fill=FG)
    b = D["build"]
    top = b["cold"]["interp"]["wall_s"]
    y = 252
    for state, label in (("cold", "Cold build (empty cache)"), ("warm", "Warm build (.jekyll-cache kept)")):
        d.text((80, y), label, font=font(F_BOLD, 34), fill=FG)
        y += 52
        for arm, name, colour in (("interp", "interpreter", GREY), ("yjit", "YJIT", RED)):
            v = b[state][arm]["wall_s"]
            w = 900 * v / top
            d.text((80, y + 9), name, font=font(F_REG, 32), fill=MUTED)
            d.rounded_rectangle((280, y, 280 + w, y + 54), radius=6, fill=colour)
            tail = "" if arm == "interp" else "   " + pct(b[state][arm]["vs"]["wall_s"]["median"])
            d.text((280 + w + 18, y + 8), f"{v:.1f} s{tail}", font=font(F_BOLD, 34), fill=FG)
            y += 66
        y += 28
    d.text((80, H - 122), "Same HTML out. Wall time, median of "
           f"{b['cold']['interp']['runs']} paired rounds.", font=font(F_REG, 32), fill=FG)
    d.text((80, H - 72), HOST, font=font(F_REG, 27), fill=MUTED)
    save(img, "headers", SLUG)


def scale():
    W, H = 1500, 788
    s = D["scale"]["cold"]
    ns = sorted({int(a.split(":")[1]) for a in s})
    img, d = frame(W, H, "Cold build time with YJIT, relative to the interpreter",
                   "Newest N posts of the same site. Dot: median round. Bar: lowest to highest round. Below 1.0 YJIT wins.")
    v = {n: s[f"yjit:{n}"]["vs"]["wall_s"] for n in ns}
    lo = min(0.6, min(x["min"] for x in v.values()) - 0.03)
    hi = max(1.3, max(x["max"] for x in v.values()) + 0.03)
    x0, x1, y0, y1 = 130, W - 60, 160, 590

    def yy(r):
        return y1 - (r - lo) / (hi - lo) * (y1 - y0)
    tick = round(lo + 0.049, 1)
    while tick <= hi:
        one = abs(tick - 1) < 1e-6
        d.line((x0, yy(tick), x1, yy(tick)), fill=FG if one else GRID, width=3 if one else 1)
        d.text((60, yy(tick) - 14), f"{tick:.1f}", font=font(F_BOLD if one else F_REG, 26), fill=FG if one else MUTED)
        tick = round(tick + 0.1, 1)
    step = (x1 - x0) / len(ns)
    for i, n in enumerate(ns):
        x = x0 + step * (i + 0.5)
        r = v[n]
        c = GREEN if r["median"] < 1 else RED
        d.line((x, yy(r["min"]), x, yy(r["max"])), fill=c, width=8)
        d.ellipse((x - 14, yy(r["median"]) - 14, x + 14, yy(r["median"]) + 14), fill=c)
        d.text((x + 24, yy(r["median"]) - 17 + (22 if abs(r["median"] - 1) < 0.03 else 0)), f"{r['median']:.2f}", font=font(F_BOLD, 30), fill=FG)
        a, b = s[f"interp:{n}"]["wall_s"], s[f"yjit:{n}"]["wall_s"]
        for j, (t, f, col) in enumerate(((f"{n} post{'s' * (n > 1)}", font(F_BOLD, 27), FG),
                                         (f"{a:.2f} s", font(F_REG, 25), MUTED), (f"{b:.2f} s", font(F_REG, 25), c))):
            d.text((x - d.textlength(t, font=f) / 2, 612 + j * 34), t, font=f, fill=col)
    d.text((24, 646), "interp.", font=font(F_REG, 23), fill=MUTED)
    d.text((24, 680), "YJIT", font=font(F_REG, 23), fill=MUTED)
    d.text((50, H - 54), HOST.rsplit(",", 1)[0] + f"; {s[f'interp:{ns[0]}']['runs']} rounds",
           font=font(F_REG, 24), fill=MUTED)
    save(img, "posts", SLUG + "-scale")


def trap():
    W, H = 1500, 788
    t = D["trap"]["warm"]
    img, d = frame(W, H, "One extra flag makes the next Jekyll build cold",
                   f"Four builds in a row, no file changed, YJIT on. Median of {t['1 plain']['runs']} rounds. Lower is better.")
    names = {"1 plain": "1. jekyll build", "2 --future": "2. jekyll build --future",
             "3 --future": "3. jekyll build --future", "4 plain": "4. jekyll build"}
    top, y = max(x["wall_s"] for x in t.values()), 180
    for arm, label in names.items():
        v, switched = t[arm]["wall_s"], arm[0] in "24"
        w = 590 * v / top
        d.text((50, y + 16), label, font=font(F_MONO, 27), fill=FG)
        d.rounded_rectangle((520, y, 520 + w, y + 64), radius=6, fill=RED if switched else GREY)
        d.text((520 + w + 18, y + 13), f"{v:.1f} s" + ("  cache cleared" if switched else ""),
               font=font(F_BOLD, 30), fill=FG)
        y += 118
    d.text((50, H - 54), HOST, font=font(F_REG, 24), fill=MUTED)
    save(img, "posts", SLUG + "-trap")


header()
scale()
trap()
