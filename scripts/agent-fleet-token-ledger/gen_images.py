#!/usr/bin/env python3
"""Draw the webp images for the agent-fleet token ledger post.

Usage:
  python3 scripts/agent-fleet-token-ledger/gen_images.py [--shot hivefleet-budgets.png]

Charts come from scripts/data/agent-fleet-token-ledger.json. --shot is the
browser screenshot of the budgets table on https://hivefleet.dev/docs/how-to/models/
(see README.md); it is saved as webp next to the charts.
"""
import argparse, os

from PIL import Image, ImageDraw, ImageFont
import json

S = json.load(open("scripts/data/agent-fleet-token-ledger.json"))
OUT_POSTS, OUT_HEADER, SLUG = "assets/img/posts/ai", "assets/img/headers/ai", "ai-native-sdlc-agent-fleet-token-ledger-measured"
F_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
F_REG = "/System/Library/Fonts/Supplemental/Arial.ttf"
BG, PANEL, BORDER, GRID = (13, 17, 23), (22, 27, 34), (48, 54, 61), (33, 38, 45)
FG, MUTED = (230, 237, 243), (139, 148, 158)
BLUE, GREEN, ORANGE, RED, PURPLE, YELLOW, TEAL = (88, 166, 255), (63, 185, 80), (240, 136, 62), (248, 81, 73), (188, 140, 255), (210, 168, 70), (45, 212, 191)
KCOL = {"improve": BLUE, "experiment": PURPLE, "task": TEAL, "lead": YELLOW, "review": RED, "reflect": GREEN, "ballot": MUTED}
KIND_LABEL = {"improve": "improve (writes a change)", "experiment": "experiment (RSI loop)", "task": "task (owner's task)",
              "lead": "lead (plans the work)", "review": "review (reads a PR)", "reflect": "reflect (daily check)",
              "ballot": "ballot (votes on cards)"}


def font(p, s):
    return ImageFont.truetype(p, s)


def save(img, path, quality=88):
    img.convert("RGB").save(path, "WEBP", quality=quality, method=6)
    print("wrote", path, img.size, os.path.getsize(path), "bytes")


def frame(W, H):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((12, 12, W - 12, H - 12), radius=12, fill=PANEL, outline=BORDER, width=2)
    return img, d


def M(n):
    return f"{n / 1e6:.1f}M" if n < 1e9 else f"{n / 1e9:.2f}B"


def header():
    W, H = 1500, 788  # 40:21
    img, d = frame(W, H)
    rv = S["review"]
    d.text((70, 60), "AI-native SDLC  |  agent fleet  |  measured on this repo", font=font(F_BOLD, 28), fill=TEAL)
    d.text((70, 110), f"{S['runs']} agent runs, {S['tokens'] / 1e6:.0f}M tokens:", font=font(F_BOLD, 62), fill=FG)
    d.text((70, 186), "where one month of an agent fleet's budget went", font=font(F_BOLD, 46), fill=FG)
    ps = S["per_merged_pr"]
    boxes = [
        (f"{S['by_kind']['improve']['share'] * 100:.0f}%", "of all tokens went to the\n61 runs that write changes", BLUE),
        (f"{rv['loop_share_of_all'] * 100:.1f}%", f"went to one review loop:\n{rv['loop_runs']} re-queued reviews of 1 PR", RED),
        (f"{ps['post']['median'] / 1e6:.1f}M vs {ps['other']['median'] / 1e6:.2f}M", "median tokens: a merged PR\nwith a post vs without", ORANGE),
    ]
    x = 70
    for big, small, col in boxes:
        d.rounded_rectangle((x, 300, x + 430, 560), radius=14, fill=BG, outline=col, width=3)
        d.text((x + 28, 330), big, font=font(F_BOLD, 64 if len(big) < 8 else 50), fill=col)
        d.multiline_text((x + 28, 440), small, font=font(F_REG, 28), fill=FG, spacing=8)
        x += 460
    # one bar: the share of each kind
    x0, x1, y = 70, W - 70, 610
    d.text((x0, y), "Share of the 415M tokens by job kind (9 Nov - 9 Dec 2026)", font=font(F_REG, 24), fill=MUTED)
    cx = x0
    for k in ["improve", "review", "experiment", "lead", "task", "reflect", "ballot"]:
        w = (x1 - x0) * S["by_kind"][k]["share"]
        d.rectangle((cx, y + 40, cx + w, y + 90), fill=KCOL[k])
        if w > 90:
            d.text((cx + 10, y + 52), k, font=font(F_BOLD, 24), fill=BG)
        cx += w
    save(img, f"{OUT_HEADER}/{SLUG}.webp")


def by_kind():
    W, H = 1400, 820
    img, d = frame(W, H)
    d.text((50, 40), "Tokens by job kind, 9 Nov - 9 Dec 2026 (891 runs on this blog)", font=font(F_BOLD, 34), fill=FG)
    d.text((50, 90), "Bar = tokens (prompt + completion). Right: runs, median tokens per run, prompt tokens per model call.",
           font=font(F_REG, 22), fill=MUTED)
    kinds = sorted(S["by_kind"], key=lambda k: -S["by_kind"][k]["tokens"])
    top = max(S["by_kind"][k]["tokens"] for k in kinds)
    x0, xb, y0, rowh = 60, 420, 150, 70
    bw = 520
    d.text((xb + bw + 40, y0 - 32), "runs", font=font(F_BOLD, 20), fill=MUTED)
    d.text((xb + bw + 140, y0 - 32), "median/run", font=font(F_BOLD, 20), fill=MUTED)
    d.text((xb + bw + 290, y0 - 32), "prompt/call", font=font(F_BOLD, 20), fill=MUTED)
    for i, k in enumerate(kinds):
        b = S["by_kind"][k]
        y = y0 + i * rowh
        d.text((x0, y + 14), KIND_LABEL[k], font=font(F_REG, 24), fill=FG)
        w = bw * b["tokens"] / top
        if k == "review":
            loop = S["review"]["loop_tokens"]
            wl = bw * loop / top
            d.rectangle((xb, y + 8, xb + (w - wl), y + 50), fill=KCOL[k])
            d.rectangle((xb + (w - wl), y + 8, xb + w, y + 50), fill=(120, 40, 36), outline=RED, width=2)
        else:
            d.rectangle((xb, y + 8, xb + max(w, 2), y + 50), fill=KCOL[k])
        lab = f"{M(b['tokens'])}  {b['share'] * 100:.1f}%"
        if w > 300:
            d.text((xb + w - 10 - d.textlength(lab, font=font(F_BOLD, 22)), y + 14), lab, font=font(F_BOLD, 22), fill=BG)
        else:
            d.text((xb + max(w, 2) + 10, y + 14), lab, font=font(F_BOLD, 22), fill=FG)
        d.text((xb + bw + 40, y + 14), str(b["runs"]), font=font(F_REG, 22), fill=FG)
        mt = b["median_tokens_per_run"]
        d.text((xb + bw + 140, y + 14), M(mt) if mt >= 1e6 else f"{mt / 1000:.0f}k", font=font(F_REG, 22), fill=FG)
        d.text((xb + bw + 290, y + 14), f"{b['prompt_tokens_per_call'] / 1000:.0f}k", font=font(F_REG, 22), fill=FG)
    rv = S["review"]
    y = y0 + len(kinds) * rowh + 20
    d.text((60, y), f"Dark red: {rv['loop_runs']} review runs of one pull request (#{rv['loop_pr']}) on 2 December, "
           f"{M(rv['loop_tokens'])} = {rv['loop_share_of_review'] * 100:.0f}% of all review tokens.",
           font=font(F_REG, 24), fill=FG)
    d.text((60, y + 36), f"The other {rv['normal_runs']} review runs used {M(rv['normal_tokens'])} together "
           f"(median {rv['normal_median_tokens'] / 1000:.0f}k each).", font=font(F_REG, 24), fill=FG)
    d.text((60, H - 60), "Source: scripts/agent-fleet-token-ledger/summarise.py -> scripts/data/agent-fleet-token-ledger.json",
           font=font(F_REG, 20), fill=MUTED)
    save(img, f"{OUT_POSTS}/{SLUG}-by-kind.webp")


def daily():
    W, H = 1400, 720
    img, d = frame(W, H)
    d.text((50, 40), "Tokens per day by job kind", font=font(F_BOLD, 34), fill=FG)
    d.text((50, 90), "Stacked bars, one per UTC day. The red tower on 2 December is one review job re-queued 505 times.",
           font=font(F_REG, 22), fill=MUTED)
    days = list(S["daily"])
    order = ["improve", "experiment", "task", "lead", "review", "reflect", "ballot"]
    tot = {k: sum(v.values()) for k, v in S["daily"].items()}
    top = 80e6
    x0, x1, yb, yt = 110, W - 60, 600, 150
    for v in range(0, 81, 10):
        y = yb - (yb - yt) * v * 1e6 / top
        d.line((x0, y, x1, y), fill=GRID, width=1)
        d.text((x0 - 70, y - 12), f"{v}M", font=font(F_REG, 20), fill=MUTED)
    bw = (x1 - x0) / len(days)
    for i, day in enumerate(days):
        x = x0 + i * bw
        y = yb
        for k in order:
            v = S["daily"][day].get(k, 0)
            h = (yb - yt) * v / top
            if h > 0:
                d.rectangle((x + 3, y - h, x + bw - 3, y), fill=KCOL[k])
            y -= h
        if day[8:] in ("09", "16", "23", "30") or day.endswith("12-02") or day.endswith("12-07"):
            d.text((x - 6, yb + 10), day[5:].replace("-", "/"), font=font(F_REG, 18), fill=MUTED)
    i2 = days.index("2026-12-02")
    d.text((x0 + i2 * bw + bw + 8, yb - (yb - yt) * tot["2026-12-02"] / top + 8),
           f"{tot['2026-12-02'] / 1e6:.0f}M on 2 Dec,\n{S['review']['loop_tokens'] / 1e6:.0f}M of it the review loop",
           font=font(F_BOLD, 22), fill=RED, spacing=6)
    lx = 110
    for k in order:
        d.rectangle((lx, 650, lx + 22, 672), fill=KCOL[k])
        d.text((lx + 30, 648), k, font=font(F_REG, 22), fill=FG)
        lx += 40 + d.textlength(k, font=font(F_REG, 22)) + 30
    save(img, f"{OUT_POSTS}/{SLUG}-daily.webp")


def per_pr():
    W, H = 1400, 640
    img, d = frame(W, H)
    ps = S["per_merged_pr"]
    d.text((50, 40), f"Tokens per merged pull request ({S['merged_prs']} PRs)", font=font(F_BOLD, 34), fill=FG)
    d.text((50, 90), "Every agent run of the jobs behind each PR, summed. Log scale. Bar = median.",
           font=font(F_REG, 22), fill=MUTED)
    import math
    x0, x1 = 300, W - 80
    lo, hi = 1e5, 1e8
    X = lambda v: x0 + (x1 - x0) * (math.log10(v) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))
    for v, lab in [(1e5, "100k"), (3e5, "300k"), (1e6, "1M"), (3e6, "3M"), (1e7, "10M"), (3e7, "30M"), (1e8, "100M")]:
        d.line((X(v), 150, X(v), 470), fill=GRID, width=1)
        d.text((X(v) - 20, 480), lab, font=font(F_REG, 20), fill=MUTED)
    rows = [("added a post", ps["post"], ps["post_tokens_sorted"], ORANGE, 220),
            ("no new post", ps["other"], ps["other_tokens_sorted"], BLUE, 380)]
    for name, st, xs, col, y in rows:
        d.text((60, y - 30), name, font=font(F_BOLD, 26), fill=FG)
        d.text((60, y + 4), f"n={st['n']}, median {M(st['median'])}", font=font(F_REG, 22), fill=MUTED)
        for j, v in enumerate(xs):
            yy = y + ((j * 37) % 7 - 3) * 9
            d.ellipse((X(v) - 7, yy - 7, X(v) + 7, yy + 7), fill=col)
        d.line((X(st["median"]), y - 50, X(st["median"]), y + 50), fill=FG, width=4)
    ratio = ps["post"]["median"] / ps["other"]["median"]
    d.text((60, 540), f"A merged PR that adds a measured post took a median {ratio:.0f}x the tokens of one that fixes, "
           f"renames or adds a check.", font=font(F_REG, 24), fill=FG)
    d.text((60, H - 55), "Source: scripts/data/agent-fleet-token-ledger.json (per_merged_pr)", font=font(F_REG, 20), fill=MUTED)
    save(img, f"{OUT_POSTS}/{SLUG}-per-pr.webp")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--shot")
    a = ap.parse_args()
    header(); by_kind(); daily(); per_pr()
    if a.shot:
        save(Image.open(a.shot), f"{OUT_POSTS}/{SLUG}-hivefleet-budgets.webp", quality=86)
