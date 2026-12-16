#!/usr/bin/env python3
"""Draw the post images from scripts/data/url-parser-differential.json.

    python3 scripts/url-parser-differential/gen_images.py --work <bench work dir>

Writes the header card (1600x840, 40:21), the guard-parser x client heat map and,
when shots.sh has run, the report screenshot as webp.
"""
import argparse
import json
import os

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DATA = os.path.join(ROOT, "scripts", "data", "url-parser-differential.json")
OUT_HEAD = os.path.join(ROOT, "assets", "img", "headers", "ai")
OUT_POSTS = os.path.join(ROOT, "assets", "img", "posts", "ai")
F_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
F_REG = "/System/Library/Fonts/Supplemental/Arial.ttf"
F_MONO = "/System/Library/Fonts/Menlo.ttc"

BG = (13, 17, 23)
PANEL = (22, 27, 34)
BORDER = (48, 54, 61)
FG = (230, 237, 243)
MUTED = (139, 148, 158)
RED = (248, 81, 73)
GREEN = (63, 185, 80)
BLUE = (88, 166, 255)
YELLOW = (227, 179, 65)

CLIENT_LABEL = {"requests": "requests", "httpx": "httpx", "aiohttp": "aiohttp", "urllib": "urllib",
                "node-fetch": "fetch", "node-http": "http.get", "axios": "axios", "go-net/http": "net/http",
                "curl": "curl"}
GUARD_LABEL = {"py-urlsplit": "Python urlsplit", "py-urllib3": "urllib3 parse_url", "py-httpx": "httpx.URL",
               "py-yarl": "yarl.URL", "node-URL": "Node new URL()", "node-url.parse": "Node url.parse",
               "go-net/url": "Go net/url", "strict": "fix: strict RFC 3986", "whatwg+href": "fix: URL() + send href"}


def font(path, size):
    return ImageFont.truetype(path, size)


def save(img, path, quality=88):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.convert("RGB").save(path, "WEBP", quality=quality, method=6)
    print("wrote", os.path.relpath(path, ROOT), img.size, os.path.getsize(path), "bytes")


def heat(v):
    if v == 0:
        return (18, 54, 31)
    t = min(v / 4.0, 1.0)
    return (int(90 + 80 * t), int(30 - 10 * t), int(30 - 10 * t))


def header(d):
    W, H = 1600, 840
    img = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(img)
    m = d["matrix"]
    cell = next(c for c in d["cells"] if c["label"] == "\\ before @")
    dr.text((80, 58), "One URL, two hosts", font=font(F_BOLD, 66), fill=FG)
    dr.text((80, 146), "The guard parses it, the HTTP client parses it again. %d odd URLs, 7 parsers, 9 clients."
            % m["attacks"], font=font(F_REG, 30), fill=MUTED)
    # the URL, split into its two readings
    y = 230
    dr.rounded_rectangle((80, y, W - 80, y + 92), radius=14, fill=PANEL, outline=BORDER, width=2)
    mono = font(F_MONO, 40)
    parts = [("http://", FG), ("127.0.0.1:ADM", RED), ("\\", YELLOW), ("@", FG), ("docs.example.test", GREEN),
             (":PUB/a", FG)]
    x = 112
    for t, col in parts:
        dr.text((x, y + 46), t, font=mono, fill=col, anchor="lm")
        x += dr.textlength(t, font=mono)
    y += 130
    rows = [
        ("Python urlsplit, httpx.URL", "host = docs.example.test", GREEN, "guard says: allowed"),
        ("Node URL, url.parse, urllib3", "host = 127.0.0.1", RED, "\\ ends the host, the rest is path"),
        ("Go net/url, yarl, aiohttp", "error", YELLOW, "invalid userinfo: refused"),
    ]
    for who, what, col, note in rows:
        dr.text((80, y), who, font=font(F_REG, 32), fill=FG)
        dr.text((620, y), what, font=font(F_BOLD, 32), fill=col)
        dr.text((1060, y), note, font=font(F_REG, 28), fill=MUTED)
        y += 58
    y += 26
    leaks = [CLIENT_LABEL[c] for c in d["clients"] if cell["fetch"][c]["where"] == "internal"]
    dr.text((80, y), "urlsplit says allowed, and these clients returned the internal canary:", font=font(F_REG, 30),
            fill=MUTED)
    y += 50
    dr.text((80, y), "  ".join(leaks), font=font(F_BOLD, 40), fill=RED)
    y += 76
    dr.text((80, y), "Strict RFC 3986 check before any parser: 0 leaks. Parse with URL() and send its href: 0 leaks.",
            font=font(F_REG, 30), fill=GREEN)
    dr.text((80, H - 52), "Measured on loopback, Python 3.13 / Node 22 / Go 1.27 / curl 8.7. scripts/url-parser-differential",
            font=font(F_REG, 22), fill=MUTED)
    save(img, os.path.join(OUT_HEAD, "ai-security-url-parser-differential.webp"))


def matrix(d):
    m = d["matrix"]
    guards = d["parsers"] + ["strict", "whatwg+href"]
    W, H = 1600, 880
    img = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(img)
    dr.text((60, 40), "Attack URLs the guard allowed and the client fetched from 127.0.0.1", font=font(F_BOLD, 40),
            fill=FG)
    dr.text((60, 96), "Rows: the parser the guard checks the host with. Columns: the client that sends the request. "
            "Of %d attack URLs." % m["attacks"], font=font(F_REG, 25), fill=MUTED)
    x0, y0, cw, ch = 380, 220, 130, 58
    for j, c in enumerate(d["clients"]):
        dr.text((x0 + j * cw + cw / 2, y0 - 22), CLIENT_LABEL[c], font=font(F_BOLD, 24), fill=FG, anchor="mm")
    lang = ["Python"] * 4 + ["Node"] * 3 + ["Go", "CLI"]
    for j, l in enumerate(lang):
        dr.text((x0 + j * cw + cw / 2, y0 - 54), l, font=font(F_REG, 20), fill=MUTED, anchor="mm")
    for i, g in enumerate(guards):
        y = y0 + i * ch + (18 if i >= len(d["parsers"]) else 0)
        v_row = m["fix"][g] if g in m["fix"] else m["leak"][g]
        dr.text((60, y + ch / 2), GUARD_LABEL[g], font=font(F_REG, 27), fill=BLUE if g in m["fix"] else FG,
                anchor="lm")
        for j, c in enumerate(d["clients"]):
            v = v_row[c]
            bx, by = x0 + j * cw, y
            dr.rectangle((bx + 3, by + 3, bx + cw - 3, by + ch - 3), fill=heat(v))
            dr.text((bx + cw / 2, by + ch / 2), str(v), font=font(F_BOLD, 28),
                    fill=(255, 190, 185) if v else (126, 231, 135), anchor="mm")
    y = y0 + len(guards) * ch + 50
    tot = {g: sum(m["leak"][g].values()) for g in d["parsers"]}
    dr.text((60, y), "Leaking guard and client pairs: urlsplit %d, httpx.URL %d, urllib3 / URL() / url.parse %d each, "
            "yarl and Go net/url 0." % (tot["py-urlsplit"], tot["py-httpx"], tot["node-URL"]),
            font=font(F_REG, 25), fill=MUTED)
    dr.text((60, y + 38), "Every pair where guard and client share a parser: 0. The two fixes keep the allowed host "
            "working and leak nothing.", font=font(F_REG, 25), fill=MUTED)
    save(img, os.path.join(OUT_POSTS, "url-parser-differential-matrix.webp"))


def screenshot(work):
    p = os.path.join(work, "shots", "report.png")
    if os.path.exists(p):
        save(Image.open(p), os.path.join(OUT_POSTS, "url-parser-differential-report.webp"), quality=90)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", required=True)
    a = ap.parse_args()
    d = json.load(open(DATA))
    header(d)
    matrix(d)
    screenshot(os.path.abspath(a.work))


if __name__ == "__main__":
    main()
