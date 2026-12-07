#!/usr/bin/env python3
"""Draw the webp images for the "Hive's self-improvement loop on this blog, measured" post.

Usage:
  python3 scripts/hive-rsi-loop/gen_images.py --shots DIR

Charts come from scripts/data/hive-rsi-loop-blog.json and
scripts/hive-rsi-loop/experiments.json. DIR holds the browser screenshots
(funnel.png, loop.png, experiments.png from the local Hive console, and
hivefleet-rsi.png from https://hivefleet.dev/rsi/); see README.md.
"""
import argparse, collections, json, os

from PIL import Image, ImageDraw, ImageFont

S = json.load(open("scripts/data/hive-rsi-loop-blog.json"))
ROWS = [r for r in json.load(open("scripts/hive-rsi-loop/experiments.json")) if r["hypothesis"] != "baseline"]
OUT_POSTS, OUT_HEADER, SLUG = "assets/img/posts/ai", "assets/img/headers/ai", "hive-rsi-loop-blog-experiments-measured"
F_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
F_REG = "/System/Library/Fonts/Supplemental/Arial.ttf"
BG, PANEL, BORDER, GRID = (13, 17, 23), (22, 27, 34), (48, 54, 61), (33, 38, 45)
FG, MUTED = (230, 237, 243), (139, 148, 158)
BLUE, GREEN, ORANGE, RED, PURPLE, YELLOW, TEAL = (88, 166, 255), (63, 185, 80), (240, 136, 62), (248, 81, 73), (188, 140, 255), (210, 168, 70), (45, 212, 191)


def font(p, s):
    return ImageFont.truetype(p, s)


def save(img, path, quality=88, lossless=False):
    img.convert("RGB").save(path, "WEBP", quality=quality, method=6, lossless=lossless)
    print("wrote", path, img.size, os.path.getsize(path), "bytes")


def frame(W, H):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((12, 12, W - 12, H - 12), radius=12, fill=PANEL, outline=BORDER, width=2)
    return img, d


def era(r):
    return "card" if any(f["name"] == "card-check" for f in r["baseline"]) else "old"


def stats():
    n = S["experiments"]
    o = S["outcomes"]
    old = [r for r in ROWS if era(r) == "old"]
    card = [r for r in ROWS if era(r) == "card"]
    imp = lambda rs: sum(r["outcome"] == "improved" for r in rs)
    return n, o, old, card, imp


def header():
    W, H = 1500, 788
    img, d = frame(W, H)
    n, o, old, card, imp = stats()
    d.text((70, 60), "AI-native SDLC  |  RSI  |  measured on this repo", font=font(F_BOLD, 28), fill=TEAL)
    d.text((70, 110), f"{n} self-improvement experiments", font=font(F_BOLD, 62), fill=FG)
    d.text((70, 186), "on one blog, and what decided each one.", font=font(F_BOLD, 46), fill=FG)
    boxes = [
        (f'{o["neutral"]} of {n}', "were ties: no test case moved", MUTED),
        (f"{imp(old)} of {len(old)}  ->  {imp(card)} of {len(card)}", "improved: before, then after the\nloop scored each card's check", GREEN),
        (f'{S["judge_repeats"]["disagreed_within_3_runs"]} of {S["judge_repeats"]["fixture_scorings"]}', "LLM-judged scorings disagreed\nwith themselves across 3 runs", ORANGE),
    ]
    x = 70
    for big, small, col in boxes:
        d.rounded_rectangle((x, 300, x + 430, 560), radius=14, fill=BG, outline=BORDER, width=2)
        d.text((x + 28, 328), big, font=font(F_BOLD, 46), fill=col)
        d.multiline_text((x + 28, 412), small, font=font(F_REG, 25), fill=FG, spacing=10)
        x += 455
    d.text((70, 610), "Suggest -> vote -> build -> measure -> archive -> pull request.", font=font(F_BOLD, 32), fill=FG)
    d.text((70, 662), "Hive, open source from Lamplit Labs: hivefleet.dev", font=font(F_REG, 30), fill=BLUE)
    save(img, f"{OUT_HEADER}/{SLUG}.webp", quality=90)


def monthly():
    W, H = 1400, 760
    img, d = frame(W, H)
    d.text((50, 40), "Every experiment by month and outcome", font=font(F_BOLD, 38), fill=FG)
    d.text((50, 92), f'{S["experiments"]} experiments, {S["first"][:10]} to {S["last"][:10]}. Neutral = a tie, no test case moved.', font=font(F_REG, 24), fill=MUTED)
    cats = [("improved", True, "improved, landed", GREEN), ("neutral", True, "neutral, landed anyway", BLUE),
            ("neutral", False, "neutral, not landed", MUTED), ("discarded", False, "discarded", RED)]
    m = collections.defaultdict(collections.Counter)
    for r in ROWS:
        m[r["at"][:7]][(r["outcome"], r["kept"])] += 1
    months = sorted(m)
    names = {"2026-09": "September", "2026-10": "October", "2026-11": "November", "2026-12": "December 1-7"}
    top = max(sum(c.values()) for c in m.values())
    x0, y0, y1 = 120, 160, 620
    scale = (y1 - y0) / (top + 4)
    for v in range(0, top + 5, 10):
        y = y1 - v * scale
        d.line((x0, y, W - 330, y), fill=GRID, width=1)
        d.text((x0 - 50, y - 12), str(v), font=font(F_REG, 20), fill=MUTED)
    bw, gap = 150, 80
    for i, mo in enumerate(months):
        x = x0 + 40 + i * (bw + gap)
        y = y1
        for key0, key1, _, col in cats:
            v = m[mo][(key0, key1)]
            if not v:
                continue
            h = v * scale
            d.rectangle((x, y - h, x + bw, y), fill=col)
            if h >= 26:
                d.text((x + bw / 2, y - h / 2), str(v), font=font(F_BOLD, 22), fill=BG, anchor="mm")
            y -= h
        d.text((x + bw / 2, y - 22), str(sum(m[mo].values())), font=font(F_BOLD, 24), fill=FG, anchor="mm")
        d.text((x + bw / 2, y1 + 28), names.get(mo, mo), font=font(F_REG, 22), fill=FG, anchor="mm")
    ly = 200
    for _, _, label, col in cats:
        d.rectangle((W - 300, ly, W - 276, ly + 24), fill=col)
        d.text((W - 264, ly), label, font=font(F_REG, 22), fill=FG)
        ly += 44
    d.text((50, 690), "Source: hive evolve archive --project blog, scripts/data/hive-rsi-loop-blog.json", font=font(F_REG, 20), fill=MUTED)
    save(img, f"{OUT_POSTS}/{SLUG}-by-month.webp")


def decided():
    W, H = 1400, 720
    img, d = frame(W, H)
    n, o, old, card, imp = stats()
    d.text((50, 40), "What decided the experiments that were not ties", font=font(F_BOLD, 38), fill=FG)
    d.text((50, 92), "One row per experiment. Card check = the command named on the suggestion itself.", font=font(F_REG, 24), fill=MUTED)
    groups = [("Card check not scored", f"{len(old)} experiments, 17 Sep - 31 Oct", old),
              ("Card check scored", f"{len(card)} experiments, 31 Oct - 7 Dec", card)]
    dec = {x["id"]: x for x in S["decisive"]}
    y = 170
    for title, sub, rs in groups:
        d.text((50, y), title, font=font(F_BOLD, 30), fill=FG)
        d.text((50, y + 40), sub, font=font(F_REG, 22), fill=MUTED)
        cnt = collections.Counter()
        for r in rs:
            if r["id"] in dec:
                x = dec[r["id"]]
                cnt[(x["what"], x["outcome"])] += 1
        cnt[("tie", "neutral")] = sum(r["outcome"] == "neutral" for r in rs)
        segs = [(("judged fixture only", "improved"), "improved by an LLM-judged case", YELLOW),
                (("judged fixture only", "discarded"), "discarded by an LLM-judged case", ORANGE),
                (("count or card check", "improved"), "improved by its card check or a count", GREEN),
                (("count or card check", "discarded"), "discarded by its card check", RED),
                (("tie", "neutral"), "tie (no case moved)", (70, 78, 90))]
        x0, bar_w = 430, 900
        x = x0
        for key, label, col in segs:
            v = cnt[key]
            if not v:
                continue
            w = bar_w * v / len(rs)
            d.rectangle((x, y + 4, x + w - 2, y + 64), fill=col)
            if w > 30:
                d.text((x + w / 2, y + 34), str(v), font=font(F_BOLD, 24), fill=BG if col != (70, 78, 90) else FG, anchor="mm")
            x += w
        y += 130
    ly = 450
    for key, label, col in segs:
        d.rectangle((60, ly, 84, ly + 24), fill=col)
        d.text((98, ly), label, font=font(F_REG, 22), fill=FG)
        ly += 40
    t = S["tier2_fixture_alone"]
    d.multiline_text((700, 450), f'{t["decided"]} of the 16 early decisions came from one\njudged case flipping 0 <-> 1 '
                     f'({t["outcomes"]["discarded"]} discards,\n{t["outcomes"]["improved"]} gains). After card checks, '
                     f'every decision\ncame from a deterministic command.', font=font(F_REG, 24), fill=FG, spacing=10)
    d.text((50, 670), "Source: scripts/hive-rsi-loop/summarise.py -> scripts/data/hive-rsi-loop-blog.json", font=font(F_REG, 20), fill=MUTED)
    save(img, f"{OUT_POSTS}/{SLUG}-what-decided.webp")


def shots(src):
    for name in ("funnel", "loop", "experiments", "hivefleet-rsi"):
        im = Image.open(os.path.join(src, name + ".png"))
        save(im, f"{OUT_POSTS}/{SLUG}-{name}.webp", quality=86)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots")
    a = ap.parse_args()
    header(); monthly(); decided()
    if a.shots:
        shots(a.shots)
