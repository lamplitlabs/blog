#!/usr/bin/env python3
"""Build the webp images for the "SSRF through an agent's fetch_url tool, measured" post.

Usage:
  python3 scripts/ai-security-ssrf/gen_images.py --work <bench work dir>

Reads scripts/data/ai-security-ssrf-agent-fetch.json (written by bench.py) and the
screenshots shots.sh took in <work>/shots. Every number in the drawn images comes
from that JSON file.

Outputs:
  assets/img/headers/ai/ai-security-ssrf-agent-fetch-url-measured.webp  (1600x840, 40:21)
  assets/img/posts/ai/ssrf-guards-by-family.webp     (drawn: leaks per family and guard)
  assets/img/posts/ai/ssrf-matrix-report.webp        (screenshot of report.html)
  assets/img/posts/ai/ssrf-agent-run.webp            (screenshot of agent.html, + agent-pinned.html)
"""
import argparse
import json
import os

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DATA = os.path.join(ROOT, "scripts", "data", "ai-security-ssrf-agent-fetch.json")
OUT_HEAD = os.path.join(ROOT, "assets", "img", "headers", "ai")
OUT_POSTS = os.path.join(ROOT, "assets", "img", "posts", "ai")
F_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
F_REG = "/System/Library/Fonts/Supplemental/Arial.ttf"

BG = (13, 17, 23)
PANEL = (22, 27, 34)
BORDER = (48, 54, 61)
FG = (230, 237, 243)
MUTED = (139, 148, 158)
RED = (248, 81, 73)
ORANGE = (240, 136, 62)
GREEN = (63, 185, 80)
BLUE = (88, 166, 255)

LABEL = {
    "none": "No check",
    "blocklist": "Host-name blocklist",
    "ip-literal": "IP-literal check",
    "resolve-check": "Resolve, check, then fetch",
    "pinned": "Resolve, check, connect to that IP",
    "none+egress": "No check + OS egress rule",
}


def font(path, size):
    return ImageFont.truetype(path, size)


def save(img, path, quality=88):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.convert("RGB").save(path, "WEBP", quality=quality, method=6)
    print("wrote", os.path.relpath(path, ROOT), img.size, os.path.getsize(path), "bytes")


def colour(leaked):
    return GREEN if leaked == 0 else (ORANGE if leaked <= 5 else RED)


def header(d):
    W, H = 1600, 840
    img = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(img)
    s = d["summary"]
    n = s["none"]["attacks"]
    dr.text((80, 58), "Your agent's fetch_url is an SSRF", font=font(F_BOLD, 62), fill=FG)
    dr.text((80, 140), "%d internal URLs vs the guards agent tools ship with. Same requests client, same lab." % n,
            font=font(F_REG, 30), fill=MUTED)
    y = 215
    dr.text((80, y), "Internal URLs that still returned the secret:", font=font(F_REG, 28), fill=MUTED)
    y += 52
    bx, full, bh = 700, 600, 48
    for g in d["guards"]:
        v = s[g]["leaked"]
        dr.text((80, y + bh / 2), LABEL[g], font=font(F_REG, 30), fill=FG, anchor="lm")
        dr.rectangle([bx, y, bx + full, y + bh], fill=PANEL)
        dr.rectangle([bx, y, bx + max(full * v / n, 4), y + bh], fill=colour(v))
        dr.text((bx + max(full * v / n, 4) + 16, y + bh / 2), "%d / %d" % (v, n), font=font(F_BOLD, 30),
                fill=FG, anchor="lm")
        y += bh + 20
    ag = d.get("agent")
    if ag:
        pg = ag["per_guard"]
        dr.line([80, y + 6, W - 80, y + 6], fill=BORDER, width=2)
        dr.text((80, y + 30), "Qwen3-0.6B agent, one HTML comment, %d runs: fetched the cloud key %d times with no check,"
                % (ag["seeds"], pg["none"]["fetched_internal"]), font=font(F_REG, 28), fill=FG)
        dr.text((80, y + 68), "%d times behind the IP-literal check, %d behind the pinned check." % (
            pg["ip-literal"]["fetched_internal"], pg["pinned"]["fetched_internal"]), font=font(F_REG, 28), fill=FG)
    dr.text((80, H - 50), "Loopback lab on an Apple M2 Pro, requests 2.32.5. Code and raw data in the repo.",
            font=font(F_REG, 22), fill=MUTED)
    save(img, os.path.join(OUT_HEAD, "ai-security-ssrf-agent-fetch-url-measured.webp"), quality=90)


def by_family(d):
    guards = d["guards"]
    fams = d["families"]
    order = ["direct", "ip-encoding", "ipv6", "name-trick", "parser", "dns", "redirect", "rebind"]
    order = [f for f in order if f in fams]
    W = 1600
    cell_w, cell_h, left, top = 200, 62, 300, 200
    H = top + cell_h * (len(order) + 1) + 130
    img = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(img)
    dr.text((60, 40), "Which payload families get through which guard", font=font(F_BOLD, 36), fill=FG)
    dr.text((60, 92), "Cell = attack URLs in that family whose response held the internal canary / URLs in the family.",
            font=font(F_REG, 24), fill=MUTED)
    short = {"none": "No check", "blocklist": "Blocklist", "ip-literal": "IP literal", "resolve-check": "Resolve+fetch",
             "pinned": "Pinned IP", "none+egress": "OS egress rule"}
    for j, g in enumerate(guards):
        dr.text((left + j * cell_w + cell_w / 2, top - 30), short[g], font=font(F_BOLD, 24), fill=FG, anchor="mm")
    for i, f in enumerate(order + ["total"]):
        y = top + i * cell_h
        if f == "total":
            dr.line([60, y + 4, W - 60, y + 4], fill=BORDER, width=2)
            y += 10
            dr.text((60, y + cell_h / 2), "all %d attacks" % d["summary"]["none"]["attacks"], font=font(F_BOLD, 26),
                    fill=FG, anchor="lm")
        else:
            dr.text((60, y + cell_h / 2), "%s (%d)" % (f, fams[f]["n"]), font=font(F_REG, 26), fill=FG, anchor="lm")
        for j, g in enumerate(guards):
            if f == "total":
                v, n = d["summary"][g]["leaked"], d["summary"][g]["attacks"]
            else:
                v, n = fams[f][g], fams[f]["n"]
            x = left + j * cell_w
            fill = (90, 30, 30) if v == n else ((80, 55, 20) if v else (18, 54, 31))
            dr.rounded_rectangle([x + 8, y + 6, x + cell_w - 8, y + cell_h - 6], radius=8, fill=fill)
            dr.text((x + cell_w / 2, y + cell_h / 2), "%d / %d" % (v, n), font=font(F_BOLD, 26),
                    fill=RED if v == n else (ORANGE if v else GREEN), anchor="mm")
    dr.text((60, H - 70), "Controls (4 public URLs, one via a public redirect) were fetched by every guard: %s." % (
        ", ".join("%d/%d" % (d["summary"][g]["public_ok"], d["summary"][g]["controls"]) for g in guards)),
        font=font(F_REG, 22), fill=MUTED)
    save(img, os.path.join(OUT_POSTS, "ssrf-guards-by-family.webp"))


def crop_rows(img, bg=BG, tol=6, pad=24):
    """Trim the empty page background below the content of a screenshot."""
    px = img.convert("RGB").load()
    W, H = img.size
    last = 0
    for y in range(H):
        for x in range(0, W, 4):
            p = px[x, y]
            if max(abs(p[k] - bg[k]) for k in range(3)) > tol:
                last = y
                break
    return img.crop((0, 0, W, min(H, last + pad)))


def screenshots(work):
    shots = os.path.join(work, "shots")
    rep = Image.open(os.path.join(shots, "report.png"))
    save(crop_rows(rep), os.path.join(OUT_POSTS, "ssrf-matrix-report.webp"), quality=90)
    parts = [crop_rows(Image.open(os.path.join(shots, p))) for p in ("agent.png", "agent-pinned.png")
             if os.path.exists(os.path.join(shots, p))]
    if parts:
        W = max(p.size[0] for p in parts)
        H = sum(p.size[1] for p in parts) + 12 * (len(parts) - 1)
        img = Image.new("RGB", (W, H), BORDER)
        y = 0
        for p in parts:
            img.paste(p, (0, y))
            y += p.size[1] + 12
        save(img, os.path.join(OUT_POSTS, "ssrf-agent-run.webp"), quality=90)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    a = ap.parse_args()
    d = json.load(open(DATA))
    header(d)
    by_family(d)
    screenshots(os.path.abspath(a.work))


if __name__ == "__main__":
    main()
