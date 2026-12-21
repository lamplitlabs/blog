#!/usr/bin/env python3
"""Draw the post images from scripts/data/go-json-v2.json.

    python3 scripts/go-json-v2/gen_images.py [--work <run.sh work dir>]

Writes the header card (1600x840, 40:21), the behaviour matrix, the speed
chart and, with --work, a terminal panel of the error texts that changed and
the option-cost chart (when optcost.txt exists there), all as webp.
"""
import argparse
import json
import os
import re
import statistics
from collections import defaultdict

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DATA = os.path.join(ROOT, "scripts", "data", "go-json-v2.json")
OUT_HEAD = os.path.join(ROOT, "assets", "img", "headers", "languages")
OUT_POSTS = os.path.join(ROOT, "assets", "img", "posts", "languages")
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
GOBLUE = (0, 173, 216)

CORPUS = {"canada_geometry": "canada (floats)", "citm_catalog": "citm (objects)", "golang_source": "golang (tree)",
          "string_escaped": "string escaped", "string_unicode": "string unicode", "synthea_fhir": "synthea FHIR",
          "twitter_status": "twitter"}


def font(path, size):
    return ImageFont.truetype(path, size)


def save(img, name, head=False, quality=88):
    path = os.path.join(OUT_HEAD if head else OUT_POSTS, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.convert("RGB").save(path, "WEBP", quality=quality, method=6)
    print("wrote", os.path.relpath(path, ROOT), img.size, os.path.getsize(path), "bytes")


def geo(d, key):
    return d["bench_geomean_speedup"][key]


def header(d):
    W, H = 1600, 840
    img = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(img)
    s = d["behaviour_summary"]
    dr.text((80, 56), "Go 1.27: encoding/json now runs on v2", font=font(F_BOLD, 62), fill=FG)
    dr.text((80, 138), "Same v1 API, new engine. What changed for your code, and what changes if you switch to json/v2.",
            font=font(F_REG, 29), fill=MUTED)
    # left: behaviour
    dr.rounded_rectangle((80, 210, 770, 700), radius=16, fill=PANEL, outline=BORDER, width=2)
    dr.text((112, 236), "Behaviour, %d payloads" % s["payloads"], font=font(F_BOLD, 32), fill=FG)
    rows = [
        ("v1 API, 1.27 vs old v1 code", "%d / %d same" % (s["v1_on_v2_same_as_legacy"], s["payloads"]), GREEN),
        ("v1 error texts", "%d / %d same" % (d["error_texts_same"], len(d["error_texts"])), YELLOW),
        ("json/v2 defaults", "%d / %d differ" % (s["v2_differs_from_legacy"], s["payloads"]), RED),
        ("  of which now an error", "%d" % s["v2_errors_where_legacy_did_not"], RED),
        ("v2 + the one named option", "%d / %d restored" % (s["v2_plus_one_option_restores"], s["v2_differs_from_legacy"]),
         BLUE),
    ]
    y = 306
    for label, val, col in rows:
        dr.text((112, y), label, font=font(F_REG, 28), fill=FG)
        dr.text((738, y), val, font=font(F_BOLD, 30), fill=col, anchor="ra")
        y += 74
    # right: speed
    dr.rounded_rectangle((820, 210, W - 80, 700), radius=16, fill=PANEL, outline=BORDER, width=2)
    dr.text((852, 236), "Speed vs the old v1 code", font=font(F_BOLD, 32), fill=FG)
    dr.text((852, 280), "geomean over Go's 7 JSON corpora, M2 Pro", font=font(F_REG, 22), fill=MUTED)
    bars = [
        ("Unmarshal, struct", "Unmarshal/concrete"),
        ("Decoder, struct", "Decoder/concrete"),
        ("Unmarshal, any", "Unmarshal/any"),
        ("Marshal, struct", "Marshal/concrete"),
    ]
    y = 330
    x0, scale = 1110, 120
    for label, k in bars:
        a = geo(d, k + "/v1_on_v2_speedup")
        b = geo(d, k + "/v2_api_speedup")
        dr.text((852, y + 22), label, font=font(F_REG, 26), fill=FG, anchor="lm")
        for i, (v, col) in enumerate(((a, GOBLUE), (b, BLUE))):
            yy = y + i * 26
            dr.rectangle((x0, yy, x0 + v * scale, yy + 20), fill=col)
            dr.text((x0 + v * scale + 8, yy + 10), "%.2fx" % v, font=font(F_BOLD, 21), fill=col, anchor="lm")
        y += 82
    dr.line((x0 + scale, 322, x0 + scale, y - 22), fill=MUTED, width=1)
    dr.text((x0 + scale + 8, y - 30), "1.0x = old code", font=font(F_REG, 19), fill=MUTED, anchor="la")
    dr.rectangle((852, 660, 872, 676), fill=GOBLUE)
    dr.text((880, 668), "v1 API in 1.27", font=font(F_REG, 21), fill=FG, anchor="lm")
    dr.rectangle((1080, 660, 1100, 676), fill=BLUE)
    dr.text((1108, 668), "encoding/json/v2 API", font=font(F_REG, 21), fill=FG, anchor="lm")
    dr.text((80, 740), "Old code built with GOEXPERIMENT=nojsonv2. Medians of %d alternating rounds." %
            d["bench"][0]["n"], font=font(F_REG, 25), fill=MUTED)
    dr.text((80, H - 52), "%s. Programs and data: scripts/go-json-v2" % d["go"].replace("go version ", ""),
            font=font(F_REG, 22), fill=MUTED)
    save(img, "go-json-v2-engine.webp", head=True)


SHORT = {
    "case-insensitive name": '{"PATH":..} into `json:"path"`',
    "name without the underscore": '{"DRYRUN":..} into `json:"dry_run"`',
    "duplicate names": '{"path":"a","path":"b"}',
    "invalid UTF-8": "string with byte 0xE9",
    "omitempty on bool/int/pointer": "omitempty on 0 / false / nil ptr",
    "string tag on a string": "`json:\",string\"` on a string",
    "nil slice and map": "nil []string and nil map",
    "array of wrong length": "[3]int from a 4-element array",
    "byte array": "[4]byte",
    "slice of a named byte type": "[]myByte (named byte type)",
    "RawMessage with escapes": 'RawMessage "\\u0041\\/b"',
    "pointer-receiver MarshalJSON": "*T MarshalJSON, T in a field",
    "MarshalJSON on a map key": "map key type with MarshalJSON",
    "map key order": "map[string]int, 12 keys, 20x",
    "HTML characters": "<b>a&b</b> + U+2028",
    "null into a set field": '{"n":null} into N=7',
    "merge into slice and map": "decode into a filled slice/map",
    "time.Duration": "time.Duration 1.5s",
    "struct with only unexported fields": "struct with no exported fields",
    "RFC 3339 comma fraction": '"...10:00:00,5Z" time',
    "base64 with a newline": "base64 with \\n inside",
}


def clip(dr, t, f, w):
    if dr.textlength(t, font=f) <= w:
        return t
    while t and dr.textlength(t + "…", font=f) > w:
        t = t[:-1]
    return t + "…"


def short_result(r):
    r = r.replace("\u2028", "\\u2028").replace("\ufffd", "\\ufffd")
    r = r.replace("ERR json: ", "ERR ").replace("ERR jsontext: ", "ERR ")
    r = re.sub(r'within "[^"]*"', "", r)
    r = re.sub(r"cannot (un)?marshal (from |into )?(JSON \w+ into )?Go [\w.\[\]]+ ?:? ?", "", r)
    return r


def matrix(d):
    beh = d["behaviour"]
    W = 1600
    rh = 50
    H = 250 + rh * len(beh) + 90
    img = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(img)
    dr.text((50, 36), "The same payloads under the old v1 code, the v1 API in Go 1.27, and json/v2", font=font(F_BOLD, 36),
            fill=FG)
    dr.text((50, 88), "One row per documented v1/v2 difference. Green: same as the old v1 code. Red: an error or "
            "other output. Blue: v2 plus the one option the docs name.", font=font(F_REG, 22), fill=MUTED)
    cols = [(50, 380, "payload"), (440, 400, "old v1 code (nojsonv2)"), (850, 140, "v1 API 1.27"),
            (1000, 420, "json/v2 defaults"), (1430, 130, "v2 + option")]
    y0 = 160
    for x, w, t in cols:
        dr.text((x, y0), t, font=font(F_BOLD, 22), fill=FG)
    y = y0 + 44
    fm = font(F_MONO, 18)
    for i, b in enumerate(beh):
        if i % 2 == 0:
            dr.rectangle((40, y - 6, W - 40, y + rh - 10), fill=PANEL)
        dr.text((50, y + 16), clip(dr, SHORT.get(b["case"], b["case"]), font(F_REG, 21), 380), font=font(F_REG, 21),
                fill=FG, anchor="lm")
        dr.text((440, y + 16), clip(dr, short_result(b["legacy_v1"]), fm, 395), font=fm, fill=MUTED, anchor="lm")
        ok = b["v1_on_v2_same"]
        dr.text((850, y + 16), "same" if ok else "DIFF", font=font(F_BOLD, 21), fill=GREEN if ok else RED, anchor="lm")
        if b["v2_differs"]:
            col = RED
            txt = short_result(b["v2"])
        else:
            col, txt = GREEN, "same"
        dr.text((1000, y + 16), clip(dr, txt, fm, 415), font=fm, fill=col, anchor="lm")
        if b["v2_differs"]:
            r = b["v2_plus_option_restores"]
            dr.text((1430, y + 16), "restored" if r else "no", font=font(F_BOLD, 21), fill=BLUE if r else YELLOW,
                    anchor="lm")
        else:
            dr.text((1430, y + 16), "-", font=font(F_BOLD, 21), fill=MUTED, anchor="lm")
        y += rh
    s = d["behaviour_summary"]
    dr.text((50, y + 20), "v1 API on the new engine: %d/%d payloads identical. json/v2 defaults: %d/%d differ, %d of them "
            "as errors. One option restores %d of %d." % (s["v1_on_v2_same_as_legacy"], s["payloads"],
                                                           s["v2_differs_from_legacy"], s["payloads"],
                                                           s["v2_errors_where_legacy_did_not"],
                                                           s["v2_plus_one_option_restores"], s["v2_differs_from_legacy"]),
            font=font(F_REG, 23), fill=FG)
    save(img, "go-json-v2-behaviour-matrix.webp")


def speed(d):
    rat = d["bench_ratios"]
    groups = [("Unmarshal", "concrete", "json.Unmarshal into the corpus struct"),
              ("Unmarshal", "any", "json.Unmarshal into any"),
              ("Decoder", "concrete", "json.NewDecoder(r).Decode into the struct"),
              ("Marshal", "concrete", "json.Marshal of the struct")]
    corp = sorted({r["corpus"] for r in rat})
    W, H = 1600, 1040
    img = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(img)
    dr.text((50, 34), "Speed against the old v1 code, per corpus (higher is faster)", font=font(F_BOLD, 38), fill=FG)
    dr.text((50, 88), "Old-code ns/op divided by new ns/op. Medians of %d alternating rounds, %s, Apple M2 Pro." %
            (d["bench"][0]["n"], d["go"].replace("go version ", "")), font=font(F_REG, 23), fill=MUTED)
    pw, ph = 730, 390
    for gi, (op, tgt, title) in enumerate(groups):
        px = 50 + (gi % 2) * (pw + 40)
        py = 150 + (gi // 2) * (ph + 30)
        dr.rounded_rectangle((px, py, px + pw, py + ph), radius=12, fill=PANEL, outline=BORDER, width=2)
        dr.text((px + 20, py + 16), title, font=font(F_BOLD, 24), fill=FG)
        sel = {r["corpus"]: r for r in rat if r["op"] == op and r["target"] == tgt}
        x0 = px + 200
        scale = (pw - 200 - 90) / 4.5
        dr.line((x0 + scale, py + 56, x0 + scale, py + ph - 22), fill=MUTED, width=1)
        dr.text((x0 + scale, py + ph - 20), "1.0x", font=font(F_REG, 17), fill=MUTED, anchor="ma")
        y = py + 62
        for c in corp:
            r = sel.get(c)
            if not r:
                continue
            dr.text((px + 20, y + 18), CORPUS[c], font=font(F_REG, 20), fill=FG, anchor="lm")
            for i, (v, col) in enumerate(((r["v1_on_v2_speedup"], GOBLUE), (r["v2_api_speedup"], BLUE))):
                yy = y + 4 + i * 16
                vv = min(v, 4.5)
                dr.rectangle((x0, yy, x0 + vv * scale, yy + 13), fill=col if v >= 0.97 else RED)
                dr.text((x0 + vv * scale + 6, yy + 6), "%.2f" % v, font=font(F_REG, 15), fill=FG, anchor="lm")
            y += 43
    dr.rectangle((50, H - 40, 70, H - 24), fill=GOBLUE)
    dr.text((78, H - 32), "v1 API (encoding/json) in Go 1.27", font=font(F_REG, 21), fill=FG, anchor="lm")
    dr.rectangle((470, H - 40, 490, H - 24), fill=BLUE)
    dr.text((498, H - 32), "encoding/json/v2 API with its defaults", font=font(F_REG, 21), fill=FG, anchor="lm")
    dr.rectangle((930, H - 40, 950, H - 24), fill=RED)
    dr.text((958, H - 32), "slower than the old code (< 0.97x)", font=font(F_REG, 21), fill=FG, anchor="lm")
    save(img, "go-json-v2-speed-per-corpus.webp")


def errors_panel(d):
    errs = [e for e in d["error_texts"] if not e["same"]]
    W = 1600
    lines = []
    lines.append(("$ go run ./probe   # 15 bad inputs through json.Unmarshal, old code vs Go 1.27", MUTED))
    lines.append(("", FG))
    lines.append(("%d of %d error strings are byte-for-byte the same. These %d are not:" %
                  (d["error_texts_same"], len(d["error_texts"]), len(errs)), FG))
    for e in errs:
        lines.append(("", FG))
        lines.append(("input: " + e["input"], YELLOW))
        lines.append(("  old  " + e["legacy"], RED))
        t = "  1.27 " + e["v1_on_v2"]
        if len(t) > 100:
            cut = t.rfind(": ", 0, 100) + 1
            lines.append((t[:cut], GREEN))
            lines.append(("       " + t[cut:].strip(), GREEN))
        else:
            lines.append((t, GREEN))
    fm = font(F_MONO, 21)
    H = 110 + 34 * len(lines) + 30
    img = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(img)
    dr.rounded_rectangle((30, 30, W - 30, H - 30), radius=14, fill=PANEL, outline=BORDER, width=2)
    for i, c in enumerate((RED, YELLOW, GREEN)):
        dr.ellipse((56 + i * 28, 50, 72 + i * 28, 66), fill=c)
    dr.text((W / 2, 58), "error texts: legacy v1 vs v1 on the v2 engine", font=font(F_REG, 20), fill=MUTED, anchor="mm")
    y = 96
    for t, col in lines:
        dr.text((60, y), clip(dr, t, fm, W - 130), font=fm, fill=col)
        y += 34
    save(img, "go-json-v2-error-texts.webp")


OPT = re.compile(r"^BenchmarkOptionCost/(\w+)/(\w+)/drop=(.+?)-\d+\s+\d+\s+([\d.]+) ns/op")


def optcost(work):
    p = os.path.join(work, "optcost.txt")
    if not os.path.exists(p):
        return None
    acc = defaultdict(list)
    for line in open(p):
        m = OPT.match(line.strip())
        if m:
            c, op, drop, ns = m.groups()
            acc[(c, op, drop)].append(float(ns))
    med = {k: statistics.median(v) for k, v in acc.items()}
    drops = []
    for (c, op, drop) in med:
        if drop not in drops:
            drops.append(drop)
    res = {}
    for op in ("UnmarshalAny", "Marshal"):
        for drop in drops:
            # baseline: mean of the two full-v1 runs (first and last in each corpus)
            vals = [statistics.mean([med[(c, op, "none")], med[(c, op, "none-again")]]) / med[(c, op, drop)]
                    for c in {k[0] for k in med} if (c, op, drop) in med]
            res[(op, drop)] = statistics.geometric_mean(vals)
    W, H = 1600, 670
    img = Image.new("RGB", (W, H), BG)
    dr = ImageDraw.Draw(img)
    dr.text((50, 34), "Which v1 option costs time? DefaultOptionsV1 minus one option", font=font(F_BOLD, 38), fill=FG)
    dr.text((50, 88), "Speed against full DefaultOptionsV1 (1.0x, run first and last), geomean of golang, citm and twitter corpora, medians of "
            "%d rounds." % len(next(iter(acc.values()))), font=font(F_REG, 23), fill=MUTED)
    for j, op in enumerate(("UnmarshalAny", "Marshal")):
        px = 50 + j * 770
        title = "Unmarshal into any" if op == "UnmarshalAny" else "Marshal of the struct"
        dr.text((px, 150), title, font=font(F_BOLD, 28), fill=FG)
        x0, scale = px + 380, 260 / 2.2
        y = 200
        for drop in drops:
            if drop.startswith("none"):
                continue
            v = res[(op, drop)]
            label = "plain v2 (no v1 options)" if drop.startswith("all") else "drop " + drop
            dr.text((px, y + 12), clip(dr, label, font(F_REG, 21), 372), font=font(F_REG, 21), fill=FG, anchor="lm")
            col = GREEN if v > 1.05 else (MUTED if v > 0.95 else RED)
            dr.rectangle((x0, y + 2, x0 + v * scale, y + 22), fill=col)
            dr.text((x0 + v * scale + 8, y + 12), "%.2fx" % v, font=font(F_BOLD, 20), fill=FG, anchor="lm")
            y += 52
        dr.text((x0 + scale, y + 4), "1.0x = full v1 options", font=font(F_REG, 18), fill=MUTED, anchor="ma")
        dr.line((x0 + scale, 196, x0 + scale, y), fill=MUTED, width=1)
    save(img, "go-json-v2-option-cost.webp")
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--work")
    a = ap.parse_args()
    d = json.load(open(DATA))
    header(d)
    matrix(d)
    speed(d)
    errors_panel(d)
    if a.work:
        r = optcost(os.path.abspath(a.work))
        if r:
            for k, v in sorted(r.items()):
                print(k, "%.2f" % v)


if __name__ == "__main__":
    main()
