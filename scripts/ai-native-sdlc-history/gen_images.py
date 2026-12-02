#!/usr/bin/env python3
"""Draw the webp images for the "AI-native SDLC, measured on this blog's own history" post.

Usage:
  python3 scripts/ai-native-sdlc-history/gen_images.py [--shot hivefleet.png]

Everything is drawn from scripts/data/ai-native-sdlc-history.json (collect_history.py).
--shot is a 1440x900 browser screenshot of https://hivefleet.dev/ (see README.md); it is
saved as a webp beside the charts. Only titles and labels are typed in by hand.
"""
import argparse, datetime as dt, json, os

from PIL import Image, ImageDraw, ImageFont

D = json.load(open("scripts/data/ai-native-sdlc-history.json"))
S, PRS = D["summary"], D["prs"]
OUT_POSTS = "assets/img/posts/ai"
OUT_HEADER = "assets/img/headers/ai"
SLUG = "ai-native-sdlc-agent-prs-measured"

F_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
F_REG = "/System/Library/Fonts/Supplemental/Arial.ttf"
F_MONO = "/System/Library/Fonts/Menlo.ttc"
BG, PANEL, BORDER, GRID = (13, 17, 23), (22, 27, 34), (48, 54, 61), (33, 38, 45)
FG, MUTED = (230, 237, 243), (139, 148, 158)
BLUE, GREEN, ORANGE, RED, PURPLE, YELLOW = (88, 166, 255), (63, 185, 80), (240, 136, 62), (248, 81, 73), (188, 140, 255), (210, 168, 70)
KIND_COL = {"new post": BLUE, "post fix": PURPLE, "gate (tools/test.sh)": YELLOW, "site/tooling fix": MUTED}


def font(path, size):
    return ImageFont.truetype(path, size)


def save(img, path, quality=88):
    img.convert("RGB").save(path, "WEBP", quality=quality, method=6)
    print("wrote", path, img.size, os.path.getsize(path), "bytes")


def frame(W, H):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((12, 12, W - 12, H - 12), radius=12, fill=PANEL, outline=BORDER, width=2)
    return img, d


def t(iso):
    return dt.datetime.fromisoformat(iso)


def red_today(p, f):
    return bool(set(p.get(f + "_failed", [])) - {"check_old_product_name"})


def header():
    W, H = 1600, 840
    img, d = frame(W, H)
    d.text((70, 62), "AI-native SDLC  |  agent PRs  |  measured on this repo", font=font(F_BOLD, 30), fill=BLUE)
    d.text((70, 112), f'{S["prs"]} agent pull requests in {round(S["window_days"])} days.', font=font(F_BOLD, 64), fill=FG)
    d.text((70, 188), "Where the time went, and what the gates caught.", font=font(F_BOLD, 50), fill=FG)
    o = S["own_rules"]
    stats = [
        (f'{S["agent_hours"]["median"]:.1f} h', "median job created to\nlast agent commit", BLUE),
        (f'{S["review_wait_hours"]["median"]:.1f} h', "median last commit\nto merge (p90 "
         f'{S["review_wait_hours"]["p90"]:.0f} h)', ORANGE),
        (f'{o["red"]}/{o["checked"]}', "merges that left main red\nunder its own tools/test.sh", RED),
        (f'{S["gate_growth"][0]["gates"]}\u2192{S["gate_growth"][-1]["gates"]}', "gates in tools/test.sh,\none per failure class", YELLOW),
    ]
    x = 70
    for big, small, col in stats:
        d.rounded_rectangle((x, 300, x + 340, 530), radius=14, fill=BG, outline=BORDER, width=2)
        d.text((x + 26, 320), big, font=font(F_BOLD, 70), fill=col)
        for k, ln in enumerate(small.split("\n")):
            d.text((x + 26, 426 + k * 32), ln, font=font(F_REG, 24), fill=MUTED)
        x += 368
    # strip: one cell per merge, coloured by its own-rules verdict
    x0, y0, w = 70, 600, (W - 140) / len(PRS)
    d.text((x0, y0 - 40), "Every merge to main, oldest first: green = its own tools/test.sh passed on main afterwards",
           font=font(F_REG, 22), fill=FG)
    for i, p in enumerate(PRS):
        col = GREEN if p.get("own_rules_rc", 0) == 0 else RED
        d.rounded_rectangle((x0 + i * w + 2, y0, x0 + (i + 1) * w - 2, y0 + 56), radius=4, fill=col)
    d.text((x0, y0 + 70), t(PRS[0]["merged_at"]).strftime("%d %b"), font=font(F_REG, 20), fill=MUTED)
    end = t(PRS[-1]["merged_at"]).strftime("%d %b")
    d.text((W - 70 - d.textlength(end, font=font(F_REG, 20)), y0 + 70), end, font=font(F_REG, 20), fill=MUTED)
    d.text((70, H - 66), f'{S["agents"]} agent names, {S["new_posts"]} new posts, {S["new_images"]} new images. '
           "Source: git log --first-parent of this blog's main, replayed on an Apple M2 Pro.",
           font=font(F_REG, 19), fill=MUTED)
    save(img, os.path.join(OUT_HEADER, SLUG + ".webp"), quality=90)


def leadtime():
    rows = [p for p in PRS if p["agent_hours"] is not None]
    rows.sort(key=lambda p: p["lead_hours"])
    W, rh, top, left = 1500, 17, 190, 300
    H = top + rh * len(rows) + 150
    img, d = frame(W, H)
    d.text((40, 30), f"Lead time of {len(rows)} agent pull requests, job start to merge", font=font(F_BOLD, 30), fill=FG)
    d.text((40, 76), "Blue = job created (id timestamp) to last agent commit, queue time included. Orange = last commit to merge. "
           "Log scale.", font=font(F_REG, 20), fill=MUTED)
    import math
    lo, hi = 0.05, 400.0
    span = W - left - 80

    def X(h):
        h = max(lo, min(hi, h))
        return left + span * (math.log10(h) - math.log10(lo)) / (math.log10(hi) - math.log10(lo))

    for h, lab in ((0.1, "6 min"), (1, "1 h"), (8, "8 h"), (24, "1 day"), (72, "3 days"), (168, "1 week")):
        d.line((X(h), top - 20, X(h), top + rh * len(rows)), fill=GRID, width=1)
        d.text((X(h) - d.textlength(lab, font=font(F_REG, 17)) / 2, top - 46), lab, font=font(F_REG, 17), fill=MUTED)
    for i, p in enumerate(rows):
        y = top + i * rh
        name = p["branch"].split("/")[1] if "/" in p["branch"] else p["branch"]
        d.text((40, y), name[:22], font=font(F_MONO, 13), fill=MUTED)
        d.text((200, y), p["kind"].replace(" (tools/test.sh)", "")[:10], font=font(F_REG, 13), fill=KIND_COL[p["kind"]])
        a, l = p["agent_hours"], p["lead_hours"]
        d.rectangle((X(lo), y + 2, X(max(a, lo)), y + rh - 4), fill=BLUE)
        d.rectangle((X(max(a, lo)), y + 2, X(max(l, lo)), y + rh - 4), fill=ORANGE)
    y = top + rh * len(rows) + 30
    ah, wh, lh = S["agent_hours"], S["review_wait_hours"], S["lead_hours"]
    d.text((40, y), f'Median: agent {ah["median"]:.1f} h, waiting {wh["median"]:.1f} h, whole lead time {lh["median"]:.1f} h. '
           f'p90: agent {ah["p90"]:.0f} h, waiting {wh["p90"]:.0f} h, lead {lh["p90"]:.0f} h.', font=font(F_BOLD, 20), fill=FG)
    d.text((40, y + 36), "Six branches without a job id in their name (evolve experiments, a task branch, a chat session) "
           "are left out.", font=font(F_REG, 18), fill=MUTED)
    d.text((40, y + 64), f"Source: git log --first-parent of main at {D['generated_from']}; "
           "scripts/ai-native-sdlc-history/collect_history.py.", font=font(F_REG, 18), fill=MUTED)
    save(img, os.path.join(OUT_POSTS, SLUG + "-lead-time.webp"))


def gates():
    W, top, left = 1500, 200, 380
    cw = (W - left - 60) / len(PRS)
    lanes = [("own_rules", "Main after the merge, its own\ntools/test.sh (full, with build)"),
             ("gates_merge", "Main after the merge,\ntoday's 20 pre-build gates"),
             ("gates_tip", "The PR branch tip,\ntoday's 20 pre-build gates")]
    lh = 96
    H = top + lh * len(lanes) + 230
    img, d = frame(W, H)
    d.text((40, 30), f"{len(PRS)} merges to main, replayed through the gates", font=font(F_BOLD, 30), fill=FG)
    d.text((40, 76), "One column per merge, oldest on the left. Red = a gate fails. The 'Pulse to Hive' rename check "
           "is left out of the two lower rows:", font=font(F_REG, 20), fill=MUTED)
    d.text((40, 104), "every tree before the rename fails it by definition.", font=font(F_REG, 20), fill=MUTED)
    gate_added = {}
    for g in S["gate_growth"]:
        gate_added.setdefault(g["gates"], g)
    for j, (f, lab) in enumerate(lanes):
        y = top + j * lh
        for k, ln in enumerate(lab.split("\n")):
            d.text((40, y + 14 + k * 28), ln, font=font(F_BOLD if k == 0 else F_REG, 20), fill=FG if k == 0 else MUTED)
        for i, p in enumerate(PRS):
            if f == "own_rules":
                bad = p.get("own_rules_rc", 0) != 0
            else:
                bad = red_today(p, f)
            d.rounded_rectangle((left + i * cw + 1, y + 8, left + (i + 1) * cw - 1, y + lh - 16), radius=3,
                                fill=RED if bad else GREEN)
    # x axis: dates
    y = top + lh * len(lanes)
    last = None
    for i, p in enumerate(PRS):
        day = t(p["merged_at"]).strftime("%d %b")
        if day[:2] in ("05", "08", "11", "23", "26", "30") and day != last:
            d.text((left + i * cw, y + 4), day, font=font(F_REG, 16), fill=MUTED)
            last = day
    o, m, tp = S["own_rules"], S["gates_merge"], S["gates_tip"]
    by = m["failed_by_check"]
    d.text((40, y + 50), f'Own rules: {o["red"]} of {o["checked"]} merges left main red. Today\'s gates on main: '
           f'{m["failed_prs_excluding_rename"]} red: old headers not yet 40:21 ({by.get("check_header_aspect_ratio", 0)}), '
           f'header reused in body ({by.get("check_header_not_inline_body_image", 0)}), shared slug '
           f'({by.get("check_post_slug_unique", 0)}).', font=font(F_BOLD, 20), fill=FG)
    d.text((40, y + 86), f'Gates in tools/test.sh main(): {S["gate_growth"][0]["gates"]} on '
           f'{S["gate_growth"][0]["at"][:10]}, {S["gate_growth"][-1]["gates"]} on {S["gate_growth"][-1]["at"][:10]} '
           f'({len(S["gate_growth"])} commits touched the script). Pre-build gates take a median '
           f'{m["seconds_per_tree"]["median"]:.0f} s per tree here;', font=font(F_REG, 19), fill=MUTED)
    d.text((40, y + 114), f'the full own-rules run (jekyll build + html-proofer) a median '
           f'{o["seconds_green_run"]["median"]:.0f} s. Apple M2 Pro, ruby 3.3.5, load average 7-9.',
           font=font(F_REG, 19), fill=MUTED)
    d.text((40, y + 150), "Source: scripts/ai-native-sdlc-history/replay_gates.sh and replay_full.sh.",
           font=font(F_REG, 18), fill=MUTED)
    save(img, os.path.join(OUT_POSTS, SLUG + "-gate-replay.webp"))


def shot(path):
    img = Image.open(path).convert("RGB")
    save(img, os.path.join(OUT_POSTS, SLUG + "-hivefleet.webp"), quality=82)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--shot")
    a = ap.parse_args()
    header()
    leadtime()
    gates()
    if a.shot:
        shot(a.shot)
