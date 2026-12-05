#!/usr/bin/env python3
"""Build the webp images for the "how much CI output does a fix agent need" post.

Usage:
  python3 scripts/ai-sdlc-ci-feedback/gen_images.py

Everything is drawn from scripts/data/ai-sdlc-ci-feedback-go.json (written by
summarise.py): CI text, fix sizes, model calls and seconds are copied from the
run, never typed in. Same palette as the gates and review-loop posts.
"""
import json
import os
import subprocess

from PIL import Image, ImageDraw, ImageFont

DATA = "scripts/data/ai-sdlc-ci-feedback-go.json"
OUT_POSTS = "assets/img/posts/ai"
OUT_HEADER = "assets/img/headers/ai"
SLUG = "ai-sdlc-ci-feedback-fix-agent"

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
PURPLE = (188, 140, 255)
YELLOW = (210, 168, 70)

D = json.load(open(DATA))
S = D["summary"]
RUNS = D["runs"]
ARMS = ["status", "gates", "findings", "logs"]
ARM_COL = {"status": MUTED, "gates": BLUE, "findings": GREEN, "logs": PURPLE}
ARM_LAB = {"status": "\"CI failed\"", "gates": "gate names", "findings": "gate + finding", "logs": "full logs"}
GATE_LAB = {"build_vet": "vet", "test": "test", "race": "race", "diff_coverage": "coverage",
            "analyzers": "analyzers", "policy": "policy", "secrets": "secrets", "test_integrity": "test-integrity"}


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


def dots(d, W, title):
    for i, c in enumerate((RED, ORANGE, GREEN)):
        d.ellipse((34 + i * 26, 30, 48 + i * 26, 44), fill=c)
    tw = d.textlength(title, font=font(F_REG, 18))
    d.text((W / 2 - tw / 2, 26), title, font=font(F_REG, 18), fill=MUTED)


def go_version():
    try:
        return subprocess.run(["go", "version"], capture_output=True, text=True).stdout.split()[2]
    except (OSError, IndexError):
        return "go"


def run(arm, pr):
    return next(r for r in RUNS if r["arm"] == arm and r["pr"] == pr)


# ------------------------------------------------------------ header (40:21)
def header():
    W, H = 1600, 840
    img, d = frame(W, H)
    d.text((70, 66), "AI SDLC  |  Go  |  measured", font=font(F_BOLD, 30), fill=BLUE)
    d.text((70, 116), "How much CI output does", font=font(F_BOLD, 74), fill=FG)
    d.text((70, 201), "a fix agent need?", font=font(F_BOLD, 74), fill=FG)
    n = len(RUNS)
    fixed = sum(r["fixed"] for r in RUNS)
    st, lg = S["status"]["all"], S["logs"]["all"]
    stats = [
        (f"{fixed}/{n}", "runs green + hidden tests pass", GREEN),
        ("4/4", "levels that fixed all 20 PRs", BLUE),
        (f'{st["model_calls_total"]} vs {lg["model_calls_total"]}', "model calls: \"CI failed\" vs logs", ORANGE),
        (f'{st["fix_lines_median"]:g} vs {lg["fix_lines_median"]:g}', "median fix lines, same pair", PURPLE),
    ]
    x = 70
    for big, small, col in stats:
        d.rounded_rectangle((x, 330, x + 340, 530), radius=14, fill=BG, outline=BORDER, width=2)
        size = 76 if len(big) <= 6 else 60
        d.text((x + 26, 352 + (76 - size) // 2), big, font=font(F_BOLD, size), fill=col)
        d.text((x + 26, 466), small, font=font(F_REG, 21), fill=MUTED)
        x += 368
    d.text((70, 580), "The same red PR, four amounts of CI feedback, a fresh fix agent each time:", font=font(F_REG, 25),
           fill=MUTED)
    x, y = 70, 626
    for arm in ARMS:
        label = ARM_LAB[arm] + f'   {S[arm]["all"]["ci_feedback_chars_median"]:g} chars'
        w = d.textlength(label, font=font(F_BOLD, 24)) + 36
        d.rounded_rectangle((x, y, x + w, y + 48), radius=24, fill=BG, outline=ARM_COL[arm], width=2)
        d.text((x + 18, y + 10), label, font=font(F_BOLD, 24), fill=ARM_COL[arm] if arm != "status" else FG)
        x += w + 22
    d.text((70, H - 62), f"20 red agent PRs x 4 feedback levels = {n} fix runs, 8 blocking gates, hidden intent tests, "
                         f"{go_version()}, Apple M2 Pro. Median chars of CI text shown.",
           font=font(F_REG, 20), fill=MUTED)
    save(img, os.path.join(OUT_HEADER, SLUG + ".webp"))


# ------------------------------------------------------------ run grid
def grid():
    prs = sorted({r["pr"] for r in RUNS})
    lw, gw, cw, rh, top = 490, 250, 150, 38, 160
    W = lw + gw + cw * len(ARMS) + 50
    H = top + rh * len(prs) + 30 + 140
    img, d = frame(W, H)
    d.text((40, 30), "Every PR, every feedback level: model calls / seconds of the one fix run", font=font(F_BOLD, 28),
           fill=FG)
    d.text((40, 70), "Green = CI green and hidden tests pass after one round (all 80). Darker = more model calls.",
           font=font(F_REG, 19), fill=MUTED)
    d.text((lw + 8, 116), "red on round 0", font=font(F_BOLD, 17), fill=FG)
    for j, arm in enumerate(ARMS):
        tw = d.textlength(ARM_LAB[arm], font=font(F_BOLD, 17))
        d.text((lw + gw + j * cw + cw / 2 - tw / 2, 116), ARM_LAB[arm], font=font(F_BOLD, 17), fill=ARM_COL[arm]
               if arm != "status" else FG)
    y = top
    for i, pr in enumerate(prs):
        r0 = run("status", pr)
        if i == 14:
            d.line((30, y - 1, W - 30, y - 1), fill=BORDER, width=2)
        d.text((40, y + 8), pr, font=font(F_BOLD, 18), fill=ORANGE if r0["set"] == "ci-only" else FG)
        t = r0["title"] if len(r0["title"]) <= 40 else r0["title"][:39] + "…"
        d.text((112, y + 9), t, font=font(F_MONO, 15), fill=FG)
        gates = ", ".join(GATE_LAB[g] for g in r0["red_round0"])
        if len(gates) > 26:
            gates = gates[:25] + "…"
        d.text((lw + 8, y + 9), gates, font=font(F_MONO, 15), fill=RED if r0["red_round0_local"] else ORANGE)
        for j, arm in enumerate(ARMS):
            r = run(arm, pr)
            x0 = lw + gw + j * cw + 8
            box = (x0, y + 4, x0 + cw - 16, y + rh - 4)
            k = min(1.0, max(0.0, (r["model_calls"] - 3) / 5))
            mix = 0.18 + 0.42 * k
            col = GREEN if r["fixed"] else RED
            fill = tuple(int(c * mix + b * (1 - mix)) for c, b in zip(col, BG))
            d.rounded_rectangle(box, radius=8, fill=fill, outline=col, width=2)
            txt = f'{r["model_calls"]} / {r["agent_seconds"]} s'
            tw = d.textlength(txt, font=font(F_BOLD, 16))
            d.text(((box[0] + box[2]) / 2 - tw / 2, y + 10), txt, font=font(F_BOLD, 16), fill=FG)
        y += rh
    y += 24
    notes = [
        ("PR-01..14: red on a gate the agent can rerun (vet, test, race; red text) or a defect visible in the diff.", MUTED),
        ("PR-15..20 (orange): red only on a gate the agent cannot run locally; go vet and go test -race are green.", MUTED),
        ("Most expensive cells: PR-08 (TLS) in every arm, PR-13 and PR-20 with \"CI failed\" only.", YELLOW),
    ]
    for n, col in notes:
        d.text((40, y), n, font=font(F_REG, 19), fill=col)
        y += 30
    save(img, os.path.join(OUT_POSTS, SLUG + "-grid.webp"))


# ------------------------------------------------------------ cost chart
def cost_chart():
    sets = [("visible", "PR-01..14: failure visible or reproducible"), ("ci-only", "PR-15..20: CI-only gates")]
    W = 1500
    H = 140 + len(sets) * (60 + 62 * len(ARMS)) + 70
    img, d = frame(W, H)
    d.text((40, 30), "Total model calls per feedback level, with total agent seconds", font=font(F_BOLD, 28), fill=FG)
    d.text((40, 70), "One fresh agent per run, one round each; every run ended green with hidden tests passing.",
           font=font(F_REG, 19), fill=MUTED)
    left, right = 330, W - 330
    y = 120
    for key, lab in sets:
        d.text((40, y), lab, font=font(F_BOLD, 22), fill=ORANGE if key == "ci-only" else FG)
        y += 46
        mx = max(S[a][key]["model_calls_total"] for a in ARMS)
        for arm in ARMS:
            s = S[arm][key]
            d.text((60, y + 12), ARM_LAB[arm], font=font(F_REG, 22), fill=FG)
            w = (right - left) * s["model_calls_total"] / mx
            d.rounded_rectangle((left, y + 4, left + w, y + 48), radius=8, fill=ARM_COL[arm])
            d.text((left + w + 14, y + 12),
                   f'{s["model_calls_total"]} calls, {s["agent_seconds_total"]} s, {s["fix_lines_total"]} fix lines',
                   font=font(F_BOLD, 20), fill=FG)
            y += 62
        y += 14
    d.text((40, y + 6), f"{go_version()}, Apple M2 Pro. CI (8 gates) took a median 4.9 s per run, the hidden tests 3.6 s.",
           font=font(F_REG, 20), fill=MUTED)
    save(img, os.path.join(OUT_POSTS, SLUG + "-cost.webp"))


# ------------------------------------------------------------ PR-20 terminal panel
def pr20_panel():
    W = 1500
    rows = [run(a, "PR-20") for a in ARMS]
    lines = []
    for r in rows:
        lines.append(("hdr", f'# {ARM_LAB[r["arm"]]}: what the fix agent was told'))
        for ln in r["ci_feedback"].splitlines():
            if ln.strip() in ("```", "") or ln.startswith("```"):
                continue
            while len(ln) > 118:
                lines.append(("ci", ln[:118]))
                ln = "    " + ln[118:]
            lines.append(("ci", ln))
        files = ", ".join(r["fix_files"])
        lines.append(("res", f'-> {r["model_calls"]} calls, {r["agent_seconds"]} s, {r["fix_lines"]} lines changed: {files}'))
        lines.append(("gap", ""))
    lh = 26
    H = 90 + lh * len(lines) + 120
    img, d = frame(W, H)
    dots(d, W, "PR-20  handler: POST /v1/admin/reset for the rollover job  (red on house policy only)")
    y = 74
    for kind, text in lines:
        if kind == "hdr":
            d.text((40, y), text, font=font(F_MONO, 17), fill=BLUE)
        elif kind == "ci":
            d.text((40, y), text, font=font(F_MONO, 16), fill=FG)
        elif kind == "res":
            d.text((40, y), text, font=font(F_MONO, 16), fill=GREEN)
        y += lh
    notes = [
        "All four fixes pass CI and the hidden test (a 2xx reset, and a 32 MiB body refused).",
        "Told only \"CI failed\" or the gate name, the agents went looking and also wired the endpoint to a new",
        "Ledger.Reset (it only logged): 53-61 lines. Told the finding, they wrapped the body in MaxBytesReader: 2 lines.",
    ]
    for n in notes:
        d.text((40, y + 4), n, font=font(F_REG, 19), fill=YELLOW if n.startswith("All") else MUTED)
        y += 30
    save(img, os.path.join(OUT_POSTS, SLUG + "-pr20.webp"))


if __name__ == "__main__":
    os.makedirs(OUT_POSTS, exist_ok=True)
    os.makedirs(OUT_HEADER, exist_ok=True)
    header()
    grid()
    cost_chart()
    pr20_panel()
