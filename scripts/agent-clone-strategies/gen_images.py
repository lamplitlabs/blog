#!/usr/bin/env python3
"""Draw the webp images for the "how should an agent clone" post.

    python3 scripts/agent-clone-strategies/gen_images.py --demo <demo.txt>

Reads scripts/data/agent-clone-strategies.json (summarise.py --build ...).
--demo is the output of demo.sh, printed as captured. Header 1600x840 and
charts 1500x788 are 40:21, the theme's preview aspect ratio.
"""
import argparse
import json
import os

from PIL import Image, ImageDraw, ImageFont

DATA = "scripts/data/agent-clone-strategies.json"
OUT_POSTS = "assets/img/posts/ai"
OUT_HEADER = "assets/img/headers/ai"
SLUG = "ai-native-sdlc-git-clone-strategies-agent-jobs-measured"

F_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
F_REG = "/System/Library/Fonts/Supplemental/Arial.ttf"
F_MONO = "/System/Library/Fonts/Menlo.ttc"

BG = (13, 17, 23)
PANEL = (22, 27, 34)
BORDER = (48, 54, 61)
FG = (230, 237, 243)
MUTED = (139, 148, 158)
BLUE = (88, 166, 255)
GREEN = (63, 185, 80)
ORANGE = (240, 136, 62)
RED = (248, 81, 73)
YELLOW = (210, 153, 34)

D = json.load(open(DATA))
R = D["repos"]
ORDER = ["full", "depth1", "blobless", "blobless_bf", "treeless", "reference", "worktree"]
LABEL = {
    "full": "git clone",
    "depth1": "--depth 1",
    "blobless": "--filter=blob:none",
    "blobless_bf": "blob:none + git backfill",
    "treeless": "--filter=tree:0",
    "reference": "--reference <local clone>",
    "worktree": "git worktree add",
}
REPO = {"blog": "this blog (337 commits, 273 MB)", "brew": "Homebrew/brew (54k commits, 140 MB)"}
SHORT = {"blog": "This blog", "brew": "Homebrew/brew"}
QUESTIONS = {
    "blog": [("log_path", "git log -- tools/test.sh"), ("blame", "git blame tools/test.sh"),
             ("lastmod", "site build's git log -- _posts"), ("sync", "fetch + merge main")],
    "brew": [("log_path", "git log -- dev-cmd/bump.rb"), ("blame", "git blame dev-cmd/bump.rb"),
             ("describe", "git describe --tags"), ("sync", "fetch + merge main")],
}


def font(path, size):
    return ImageFont.truetype(path, size)


def save(img, name, quality=88, header=False):
    path = os.path.join(OUT_HEADER if header else OUT_POSTS, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.convert("RGB").save(path, "WEBP", quality=quality, method=6)
    print("wrote", path, img.size, os.path.getsize(path), "bytes")


def host():
    e = D["env"][0]
    n = R["brew"]["full"]["clone"]["n"]
    return (f'{e["git"].replace("git version ", "git ")}, Apple M2 Pro ({e["cpus"]} cores, shared, load ~30), '
            f'clones over file:// from a local mirror, median of {n} rounds')


def frame(W, H):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((12, 12, W - 12, H - 12), radius=12, fill=PANEL, outline=BORDER, width=2)
    return img, d


def total(repo, strat):
    return R[repo][strat]["total"]["median_s"]


def timeouts(repo, strat):
    return sum(o.get("timeouts", 0) for k, o in R[repo][strat].items() if k != "total")


def wrong(repo, strat):
    """Questions answered wrong in at least one round (timeouts count apart)."""
    bad = []
    for op, _ in QUESTIONS[repo]:
        o = R[repo][strat].get(op)
        if o and o["correct"] < o["n"] - o["timeouts"]:
            bad.append(op)
    return bad


def header():
    W, H = 1600, 840
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for x in range(0, W, 40):
        d.line((x, 0, x, H), fill=(20, 25, 32), width=1)
    for y in range(0, H, 40):
        d.line((0, y, W, y), fill=(20, 25, 32), width=1)
    d.text((80, 50), "$ git clone ??? && git log && git blame && git fetch && git merge",
           font=font(F_MONO, 26), fill=MUTED)
    d.text((80, 96), "Which clone should an agent job get?", font=font(F_BOLD, 60), fill=FG)
    d.text((80, 168), "Homebrew/brew, 54k commits: seconds for clone + the git questions after it",
           font=font(F_REG, 30), fill=MUTED)
    rows = ["full", "depth1", "blobless", "blobless_bf", "treeless", "reference", "worktree"]
    vals = {s: total("brew", s) for s in rows}
    mx = max(vals.values())
    y = 232
    for s in rows:
        v = vals[s]
        to = timeouts("brew", s)
        bad = wrong("brew", s)
        col = RED if bad else (ORANGE if to else (GREEN if v < vals["full"] else BLUE))
        d.text((80, y + 6), LABEL[s], font=font(F_MONO, 27), fill=FG)
        bw = max(8, 560 * v / mx)
        d.rounded_rectangle((560, y, 560 + bw, y + 44), radius=6, fill=col)
        note = f"{v:.1f} s"
        if bad:
            note += "  wrong history"
        elif to:
            note = f">{v:.0f} s, still fetching"
        d.text((560 + bw + 16, y + 6), note, font=font(F_BOLD, 30), fill=FG)
        y += 62
    d.text((80, y + 14), "Red = wrong answers to log, blame and describe. Orange = steps cut off at 120 s each.",
           font=font(F_REG, 28), fill=MUTED)
    d.text((80, H - 54), host(), font=font(F_REG, 22), fill=MUTED)
    save(img, f"{SLUG}.webp", quality=90, header=True)


def matrix():
    """Strategy x question grid: right / wrong / slow, both repos."""
    W, H = 1500, 788
    img, d = frame(W, H)
    d.text((40, 30), "Did the agent get the right answer, and how long did it take?", font=font(F_BOLD, 34), fill=FG)
    d.text((40, 78), "Each cell: median seconds, on-demand fetches in brackets. Green = same answer as the full history. "
           "Red = wrong.", font=font(F_REG, 21), fill=MUTED)
    x0, cw, rh = 370, 140, 38
    y = 116
    for repo in ("blog", "brew"):
        d.text((40, y), SHORT[repo], font=font(F_BOLD, 24), fill=BLUE)
        qs = [("clone", "clone")] + QUESTIONS[repo]
        for i, (op, lab) in enumerate(qs):
            short = {"clone": "clone", "log_path": "log -- file", "blame": "blame",
                     "lastmod": "site lastmod", "describe": "describe", "sync": "fetch+merge"}[op]
            d.text((x0 + i * (cw + 8) + 8, y + 4), short, font=font(F_REG, 20), fill=MUTED)
        d.text((x0 + 5 * (cw + 8) + 8, y + 4), "total", font=font(F_REG, 20), fill=MUTED)
        y += 34
        for s in ORDER:
            S = R[repo][s]
            d.text((40, y + 8), LABEL[s], font=font(F_MONO, 19), fill=FG)
            for i, (op, _) in enumerate(qs):
                o = S.get(op)
                if op == "clone" and "backfill" in S:
                    sec = o["median_s"] + S["backfill"]["median_s"]
                    fx = None
                else:
                    sec = o["median_s"]
                    fx = o["fetches_median"]
                if o["timeouts"]:
                    col, txt = ORANGE, f">{int(sec)} s"
                elif o["correct"] < o["n"]:
                    col, txt = RED, f"{sec:.2f} s"
                else:
                    col, txt = (36, 82, 48), f"{sec:.2f} s" if sec < 10 else f"{sec:.0f} s"
                if op == "clone":
                    col = (40, 46, 56)
                bx = x0 + i * (cw + 8)
                d.rounded_rectangle((bx, y, bx + cw, y + rh - 4), radius=5, fill=col)
                if fx:
                    txt += f" ({fx:.0f})"
                d.text((bx + 8, y + 7), txt, font=font(F_BOLD, 19), fill=FG)
            bx = x0 + 5 * (cw + 8)
            tt = S["total"]["median_s"]
            d.text((bx + 8, y + 7), (">" if timeouts(repo, s) else "") + f"{tt:.1f} s", font=font(F_BOLD, 20), fill=FG)
            y += rh
        y += 12
    d.text((40, H - 42), host(), font=font(F_REG, 18), fill=MUTED)
    save(img, f"{SLUG}-matrix.webp")


def disk_chart():
    W, H = 1500, 788
    img, d = frame(W, H)
    d.text((40, 34), "Disk per job clone: .git folder after the job synced with main", font=font(F_BOLD, 34), fill=FG)
    d.text((40, 82), "MB, lower is better. reference and worktree borrow objects from one full clone the machine keeps "
           "(not counted).", font=font(F_REG, 21), fill=MUTED)
    y = 140
    mx = max(R[r][s]["sync"].get("git_kb_after", 0) for r in R for s in ORDER) / 1024
    for repo in ("blog", "brew"):
        d.text((40, y), REPO[repo], font=font(F_BOLD, 26), fill=BLUE)
        y += 42
        for s in ORDER:
            sync = R[repo][s]["sync"]
            mb = sync.get("git_kb_after", 0) / 1024
            at_clone = R[repo][s]["clone"].get("git_kb", 0) / 1024
            d.text((60, y + 2), LABEL[s], font=font(F_MONO, 20), fill=FG)
            bw = max(4, 720 * mb / mx)
            col = ORANGE if s == "depth1" and mb > 3 * at_clone + 1 else (GREEN if mb < 20 else BLUE)
            d.rounded_rectangle((440, y, 440 + bw, y + 26), radius=4, fill=col)
            extra = ""
            if s == "depth1" and mb > 3 * at_clone + 1:
                extra = f"  (was {at_clone:.0f} MB at clone; the fetch of main unshallowed it)"
            d.text((440 + bw + 12, y + 1), f"{mb:.1f} MB{extra}", font=font(F_BOLD, 20), fill=FG)
            y += 34
        y += 20
    d.text((40, H - 50), host(), font=font(F_REG, 19), fill=MUTED)
    save(img, f"{SLUG}-disk.webp")


def demo_card(demo_txt):
    lines = open(demo_txt).read().rstrip().splitlines()
    W, H = 1500, 788
    img, d = frame(W, H)
    d.text((40, 30), "The same questions in a full and in a --depth 1 clone of Homebrew/brew", font=font(F_BOLD, 32), fill=FG)
    d.text((40, 76), "demo.sh output as captured. Exit status 0 for every line but the last.", font=font(F_REG, 21), fill=MUTED)
    half = lines.index("== depth1 clone ==")
    cols = [lines[:half], lines[half:]]
    fm = font(F_MONO, 19)
    for ci, block in enumerate(cols):
        x = 40 + ci * 720
        d.rounded_rectangle((x, 118, x + 700, H - 70), radius=8, fill=BG, outline=BORDER)
        y = 136
        for ln in block:
            if not ln.strip():
                continue
            if ln.startswith("=="):
                d.text((x + 16, y), ln.strip("= "), font=font(F_BOLD, 22), fill=GREEN if ci == 0 else RED)
                y += 40
                continue
            col = BLUE if ln.startswith("$") else (RED if ln.startswith("fatal") else FG)
            text = ln.replace("Library/Homebrew/", "")
            while text:
                d.text((x + 16, y), text[:58], font=fm, fill=col)
                text = text[58:]
                y += 28
            if not ln.startswith("$"):
                y += 10
    d.text((40, H - 50), "Every command answers, and nothing warns that history is missing: 246 commits become 1, "
           "blame's 108 commits become 1.", font=font(F_REG, 20), fill=MUTED)
    save(img, f"{SLUG}-depth1-demo.webp")


def site_chart():
    b = D["site_build"]
    W, H = 1500, 788
    img, d = frame(W, H)
    d.text((40, 34), "This blog built from a --depth 1 checkout: the build passes, the dates change",
           font=font(F_BOLD, 32), fill=FG)
    d.text((40, 80), f"jekyll build of commit {b['sha'][:7]} ({b['posts']} posts) from a full clone and from a depth-1 clone. "
           "Both builds exit 0.", font=font(F_REG, 21), fill=MUTED)
    rows = [
        ("Posts showing an \"Updated\" date", b["updated_posts_full"], b["updated_posts_depth1"]),
        ("sitemap.xml lastmod values that changed", 0, b["sitemap_lastmod_differs"]),
    ]
    y = 150
    mx = max(max(r[1], r[2]) for r in rows)
    for lab, full, shallow in rows:
        d.text((40, y), lab, font=font(F_BOLD, 26), fill=FG)
        y += 44
        for name, v, col in (("full clone", full, GREEN), ("--depth 1", shallow, RED)):
            d.text((60, y + 4), name, font=font(F_MONO, 22), fill=FG)
            bw = max(6, 900 * v / mx)
            d.rounded_rectangle((300, y, 300 + bw, y + 36), radius=5, fill=col)
            d.text((300 + bw + 14, y + 3), f"{v}", font=font(F_BOLD, 26), fill=FG)
            y += 48
        y += 20
    d.text((40, y + 4), "Sidebar \"Recently Updated\", full clone vs depth 1:", font=font(F_BOLD, 24), fill=FG)
    y += 44
    for i in range(5):
        a = b["recently_updated_full"][i].strip("/").split("/")[-1][:44]
        c = b["recently_updated_depth1"][i].strip("/").split("/")[-1][:44]
        d.text((60, y), f"{i + 1}. {a}", font=font(F_MONO, 18), fill=FG)
        d.text((760, y), f"{i + 1}. {c}", font=font(F_MONO, 18), fill=FG if a == c else ORANGE)
        y += 30
    d.text((40, H - 50), "The site's _plugins/posts-lastmod-hook.rb reads git log; in one commit every post has one commit.",
           font=font(F_REG, 20), fill=MUTED)
    save(img, f"{SLUG}-site-build.webp")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", required=True)
    a = ap.parse_args()
    header()
    matrix()
    disk_chart()
    demo_card(a.demo)
    site_chart()
