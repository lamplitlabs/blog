#!/usr/bin/env python3
"""Draw the webp images for the "build cache for agent clones" post.

    python3 scripts/agent-build-cache/gen_images.py --demo <race_demo.txt> --shot <png>

Reads scripts/data/agent-build-cache.json (summarise.py). --demo is the
output of race_demo.sh, printed as captured; --shot is the hivefleet.dev
screenshot from hivefleet_shot.mjs, saved as webp. Header 1600x840 and
charts 1500x788 are 40:21, the theme's preview aspect ratio.
"""
import argparse
import json
import os

from PIL import Image, ImageDraw, ImageFont

DATA = "scripts/data/agent-build-cache.json"
OUT_POSTS = "assets/img/posts/ai"
OUT_HEADER = "assets/img/headers/ai"
SLUG = "ai-native-sdlc-build-cache-agent-clones-rust-go-measured"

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
RUST = (222, 165, 132)
GOC = (0, 173, 216)

D = json.load(open(DATA))
T = D["timing"]
LANG = {"rust": ("Rust", "cargo test", RUST), "go": ("Go", "go test ./...", GOC)}


def font(path, size):
    return ImageFont.truetype(path, size)


def save(img, name, quality=88, header=False):
    path = os.path.join(OUT_HEADER if header else OUT_POSTS, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.convert("RGB").save(path, "WEBP", quality=quality, method=6)
    print("wrote", path, img.size, os.path.getsize(path), "bytes")


def host():
    e = D["env"]
    return (f'{e["cpu"]} ({e["ncpu"]} cores, shared, load ~30), {e["rustc"].split(" (")[0]}, '
            f'{e["go"].split(" ")[2]}, CARGO_BUILD_JOBS={e["cargo_build_jobs"]}, median of {e["reps"]} rounds')


def frame(W, H):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((12, 12, W - 12, H - 12), radius=12, fill=PANEL, outline=BORDER, width=2)
    return img, d


def header():
    W, H = 1600, 840
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for x in range(0, W, 40):
        d.line((x, 0, x, H), fill=(20, 25, 32), width=1)
    for y in range(0, H, 40):
        d.line((0, y, W, y), fill=(20, 25, 32), width=1)
    d.text((80, 56), "$ git clone ... && cargo test   # every agent, every job, a new folder",
           font=font(F_MONO, 26), fill=MUTED)
    d.text((80, 104), "AI-native SDLC: agents verify in", font=font(F_BOLD, 62), fill=FG)
    d.text((80, 178), "throwaway clones. Cache the build.", font=font(F_BOLD, 62), fill=FG)
    mx = max(T[l]["cold"]["median_s"] for l in T)
    y = 296
    for lang in ("rust", "go"):
        name, _, col = LANG[lang]
        for key, label, c in (("cold", "cold clone", RED), ("warm_edit", "warm cache, 1-line edit", GREEN)):
            v = T[lang][key]["median_s"]
            d.text((80, y + 8), f"{name}, {label}", font=font(F_REG, 30), fill=FG)
            bw = max(10, 760 * v / mx)
            d.rounded_rectangle((520, y, 520 + bw, y + 46), radius=6, fill=c)
            d.text((520 + bw + 16, y + 7), f"{v:.1f} s", font=font(F_BOLD, 32), fill=FG)
            y += 64
        y += 14
    r = D["race"]["rust"]["race"]
    d.text((80, y + 14), f"{T['rust']['speedup_cold_over_warm_edit']}x (Rust) and {T['go']['speedup_cold_over_warm_edit']}x (Go) faster verify.",
           font=font(F_BOLD, 34), fill=GREEN)
    d.text((80, y + 62), f"But one shared Cargo target passed a broken clone's tests in {r['trials'] - r['b_tests_failed']} of {r['trials']} trials.",
           font=font(F_BOLD, 34), fill=ORANGE)
    d.text((80, H - 54), host(), font=font(F_REG, 22), fill=MUTED)
    save(img, f"{SLUG}.webp", quality=90, header=True)


def timing_chart():
    W, H = 1500, 788
    img, d = frame(W, H)
    d.text((40, 34), "Seconds for one agent to run the verify command in a new clone", font=font(F_BOLD, 34), fill=FG)
    d.text((40, 82), "Lower is better. Bar = median of 5 rounds, thin line = fastest to slowest round. Same code, same machine.",
           font=font(F_REG, 22), fill=MUTED)
    rows = [
        ("cold", "new clone, empty cache"),
        ("warm_same", "new clone, cache built by a sibling clone"),
        ("warm_edit", "new clone + 1-line edit in the core code"),
        ("rerun", "same clone, run again, no change"),
    ]
    cols = {"cold": RED, "warm_same": BLUE, "warm_edit": GREEN, "rerun": MUTED}
    mx = max(T[l]["cold"]["max_s"] for l in T)
    x0, xw = 600, 760
    y = 140
    for lang in ("rust", "go"):
        name, cmd, col = LANG[lang]
        d.text((40, y), f"{name}: {cmd}", font=font(F_BOLD, 28), fill=col)
        y += 46
        for key, label in rows:
            t = T[lang][key]
            d.text((60, y + 4), label, font=font(F_REG, 24), fill=FG)
            bw = max(6, xw * t["median_s"] / mx)
            d.rounded_rectangle((x0, y, x0 + bw, y + 34), radius=5, fill=cols[key])
            a, b = x0 + xw * t["min_s"] / mx, x0 + xw * t["max_s"] / mx
            d.line((a, y + 17, b, y + 17), fill=FG, width=2)
            d.line((a, y + 9, a, y + 25), fill=FG, width=2)
            d.line((b, y + 9, b, y + 25), fill=FG, width=2)
            d.text((max(x0 + bw, b) + 14, y + 3), f"{t['median_s']:.2f} s", font=font(F_BOLD, 24), fill=FG)
            y += 48
        y += 22
    d.text((40, H - 56), host(), font=font(F_REG, 20), fill=MUTED)
    save(img, f"{SLUG}-timing.webp")


def fleet_chart():
    W, H = 1500, 788
    img, d = frame(W, H)
    d.text((40, 34), "Four agents verify at the same time, each in its own clone", font=font(F_BOLD, 34), fill=FG)
    d.text((40, 82), "Wall seconds until all four are done (median of 5). Each agent has its own cache folder (a lane), so none share one.",
           font=font(F_REG, 22), fill=MUTED)
    mx = max(T[l]["fleet4_cold"]["max_s"] for l in T)
    x0, xw = 520, 800
    y = 150
    for lang in ("rust", "go"):
        name, cmd, col = LANG[lang]
        d.text((40, y), f"{name}: {cmd}", font=font(F_BOLD, 28), fill=col)
        y += 50
        for key, label, c in (("cold", "1 agent, cold", ORANGE), ("fleet4_cold", "4 agents at once, cold", RED),
                              ("fleet4_warm", "4 agents at once, warm lanes", GREEN)):
            t = T[lang][key]
            d.text((60, y + 6), label, font=font(F_REG, 26), fill=FG)
            bw = max(6, xw * t["median_s"] / mx)
            d.rounded_rectangle((x0, y, x0 + bw, y + 40), radius=5, fill=c)
            d.text((x0 + bw + 14, y + 6), f"{t['median_s']:.1f} s", font=font(F_BOLD, 26), fill=FG)
            y += 58
        c = D["cache_mb"][lang]
        d.text((60, y + 2), f"4 cold builds at once took {T[lang]['fleet4_cold_over_single_cold']}x as long as one; the 4 lanes hold {c['fleet4_cold']} MB "
                            f"(one: {c['cold']} MB).", font=font(F_REG, 22), fill=MUTED)
        y += 70
    d.text((40, H - 56), host(), font=font(F_REG, 20), fill=MUTED)
    save(img, f"{SLUG}-fleet.webp")


def race_panel(demo):
    W, H = 1500, 788
    img, d = frame(W, H)
    d.text((40, 34), "One Cargo target folder shared by two clones: clone B's broken code passes", font=font(F_BOLD, 32), fill=FG)
    d.text((40, 80), "Clone B is copied and edited first; clone A, copied earlier, builds into the same CARGO_TARGET_DIR; then B tests.",
           font=font(F_REG, 22), fill=MUTED)
    d.rounded_rectangle((40, 124, W - 40, 470), radius=8, fill=(9, 12, 16), outline=BORDER)
    y = 140
    mono = font(F_MONO, 20)
    for line in open(demo).read().splitlines():
        line = line.replace("0 ignored; 0 measured; 0 filtered out; ", "")
        c = FG
        if line.startswith("$"):
            c = BLUE
        elif "Fresh" in line or '"clone_tag":"a"' in line:
            c = ORANGE
        elif "2.0 *" in line or '"b"' in line:
            c = RED
        elif "ok" in line:
            c = GREEN
        d.text((60, y), line[:118], font=mono, fill=c)
        y += 28
    y = 500
    d.text((40, y), "10 trials of each order, per language", font=font(F_BOLD, 26), fill=FG)
    y += 44
    hdr = ["", "B's broken tests fail", "B's program is B's code"]
    xs = [40, 760, 1110]
    for x, h in zip(xs, hdr):
        d.text((x, y), h, font=font(F_BOLD, 22), fill=MUTED)
    y += 36
    R = D["race"]
    rows = [
        ("Rust, B edited before A builds", R["rust"]["race"]),
        ("Rust, B edited after A builds (control)", R["rust"]["control"]),
        ("Rust, B edited before A builds, B touches its files", R["rust"]["race_touch"]),
        ("Go (GOCACHE shared), B edited before A builds", R["go"]["race"]),
    ]
    for label, r in rows:
        bad = r["b_tests_failed"] < r["trials"]
        d.text((xs[0], y), label, font=font(F_REG, 22), fill=FG)
        d.text((xs[1], y), f"{r['b_tests_failed']} of {r['trials']}", font=font(F_BOLD, 22), fill=RED if bad else GREEN)
        d.text((xs[2], y), f"{r['b_program_tag_b']} of {r['trials']}", font=font(F_BOLD, 22), fill=RED if bad else GREEN)
        y += 34
    save(img, f"{SLUG}-race.webp")


def shot(png):
    im = Image.open(png).convert("RGB")
    save(im, f"{SLUG}-hivefleet-settings.webp", quality=90)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", required=True)
    ap.add_argument("--shot")
    a = ap.parse_args()
    header()
    timing_chart()
    fleet_chart()
    race_panel(a.demo)
    if a.shot:
        shot(a.shot)
