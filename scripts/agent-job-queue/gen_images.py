#!/usr/bin/env python3
"""Draw the post's images from the recorded data.

    python3 scripts/agent-job-queue/gen_images.py            # writes into assets/img/
    python3 scripts/agent-job-queue/gen_images.py --png DIR  # PNG copies, to look at

Needs only the system's libgd (libgd3, with FreeType and WebP) and the DejaVu fonts;
libgd is called through ctypes, so there is nothing to pip install.
"""
import argparse
import ctypes
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DATA = os.path.join(ROOT, "scripts/data/agent-job-queue")
SLUG = "agent-job-queue-sqlite-leases-fencing-measured"
FONTS = "/usr/share/fonts/truetype/dejavu/"
BG, PANEL, BORDER = 0x0D1117, 0x161B22, 0x30363D
TEXT, MUTED, BLUE, RED, ORANGE, GREEN = 0xE6EDF3, 0x9AA4AF, 0x58A6FF, 0xF85149, 0xF0883E, 0x3FB950

gd = ctypes.CDLL("libgd.so.3")
P, I = ctypes.c_void_p, ctypes.c_int
for fn, res, args in (
    ("gdImageCreateTrueColor", P, [I, I]), ("gdImageDestroy", None, [P]),
    ("gdImageFilledRectangle", None, [P, I, I, I, I, I]), ("gdImageFilledEllipse", None, [P, I, I, I, I, I]),
    ("gdImageCopyResampled", None, [P, P] + [I] * 8), ("gdFree", None, [P]),
    ("gdImageWebpPtrEx", P, [P, ctypes.POINTER(I), I]), ("gdImagePngPtr", P, [P, ctypes.POINTER(I)]),
    ("gdImageStringFT", ctypes.c_char_p, [P, ctypes.POINTER(I), I, ctypes.c_char_p, ctypes.c_double, ctypes.c_double, I, I, ctypes.c_char_p]),
):
    getattr(gd, fn).restype, getattr(gd, fn).argtypes = res, args
S = 2  # drawn at twice the size, then scaled down, so that edges are smooth


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.im = gd.gdImageCreateTrueColor(w * S, h * S)
        self.rect(0, 0, w, h, BG)

    def rect(self, x, y, w, h, color):
        if w > 0 and h > 0:
            gd.gdImageFilledRectangle(self.im, round(x * S), round(y * S), round((x + w) * S) - 1, round((y + h) * S) - 1, color)

    def box(self, x, y, w, h, color, r=6):
        r = min(r, w / 2, h / 2)
        self.rect(x + r, y, w - 2 * r, h, color)
        self.rect(x, y + r, w, h - 2 * r, color)
        d = round(2 * r * S)
        for cx in (x + r, x + w - r):
            for cy in (y + r, y + h - r):
                gd.gdImageFilledEllipse(self.im, round(cx * S), round(cy * S), d, d, color)

    def panel(self, x, y, w, h, color=PANEL, border=BORDER):
        self.box(x, y, w, h, border)
        self.box(x + 1, y + 1, w - 2, h - 2, color, 5)

    def text(self, x, y, s, size=22, color=TEXT, bold=False, mono=False, anchor="l"):
        """y is the baseline. Returns the width in pixels."""
        font = (FONTS + "DejaVuSans" + ("Mono" if mono else "") + ("-Bold" if bold else "") + ".ttf").encode()
        box, pt = (I * 8)(), size * 0.75 * S
        err = gd.gdImageStringFT(None, box, color, font, pt, 0.0, 0, 0, s.encode())
        if err:
            raise RuntimeError(err)
        w = (box[2] - box[0]) / S
        x -= {"l": 0, "m": w / 2, "r": w}[anchor]
        gd.gdImageStringFT(self.im, box, color, font, pt, 0.0, round(x * S), round(y * S), s.encode())
        if x < 0 or x + w > self.w:
            raise ValueError(f"text runs off the image: {s!r}")
        return w

    def save(self, path, png=None):
        out = gd.gdImageCreateTrueColor(self.w, self.h)
        gd.gdImageCopyResampled(out, self.im, 0, 0, 0, 0, self.w, self.h, self.w * S, self.h * S)
        n = I()
        for target, p in ((path, gd.gdImageWebpPtrEx(out, ctypes.byref(n), 88) if not png else None),
                          (png, gd.gdImagePngPtr(out, ctypes.byref(n)) if png else None)):
            if p:
                with open(target, "wb") as f:
                    f.write(ctypes.string_at(p, n.value))
                gd.gdFree(p)
        gd.gdImageDestroy(out)
        gd.gdImageDestroy(self.im)
        print(png or os.path.relpath(path, ROOT), n.value)


def load(name):
    with open(os.path.join(DATA, name)) as f:
        return json.load(f)


NAMES = {"claim-only": "claim, no lease", "lease": "+ lease", "lease+renew": "+ renewal", "agentq": "+ attempt check"}


def header(chaos):
    c = Canvas(1600, 840)
    c.rect(0, 0, 1600, 8, BLUE)
    c.text(80, 118, "AI-NATIVE SDLC, HANDS-ON", 28, BLUE, bold=True)
    c.text(80, 204, "A job queue for coding agents", 66, bold=True)
    c.text(80, 284, "in one SQLite file", 66, bold=True)
    n = chaos["summary"][0]
    c.text(80, 350, f"{n['jobs']} jobs per version, {n['kills']} workers killed, {n['pauses']} frozen", 28, MUTED)
    c.text(760, 432, "jobs never finished", 23, MUTED, anchor="m")
    c.text(1240, 432, "late results accepted", 23, MUTED, anchor="m")
    for i, s in enumerate(chaos["summary"]):
        y = 456 + i * 88
        c.text(80, y + 47, NAMES[s["variant"]], 30)
        for x, v in ((560, s["never_done"]), (1040, s["stale_results_accepted"])):
            c.panel(x, y, 400, 70, 0x3A1A1D if v else 0x12291A)
            c.text(x + 200, y + 48, str(v), 36, RED if v else GREEN, bold=True, anchor="m")
    return c


def claims(data):
    c = Canvas(1500, 900)
    c.text(60, 62, "Five ways to claim a job, 1 to 16 workers", 32, bold=True)
    s0 = data["summary"][0]
    c.text(60, 102, f"{s0['trials']} queues of {s0['jobs'] // s0['trials']:,} jobs per cell, SQLite {data['env']['sqlite']} in WAL mode, 2 vCPUs. Top: totals. Bottom: median of the {s0['trials']} runs.", 21, MUTED)
    rows = [("naive", "SELECT, then UPDATE"), ("begin-deferred", "the same, inside BEGIN"), ("begin-immediate", "inside BEGIN IMMEDIATE"),
            ("compare-and-set", "UPDATE ... AND state='queued'"), ("one-statement", "one UPDATE ... RETURNING")]
    ws = sorted({x["workers"] for x in data["summary"]})
    get = {(x["strategy"], x["workers"]): x for x in data["summary"] if x["mode"] == "wal"}
    parts = (("Extra hand-outs of a taken job", "extra_claims", lambda v: f"{v:,}", lambda v: v > 0),
             ("99th percentile claim time", "p99_ms", lambda v: f"{v:.2f} ms" if v < 10 else f"{v:.0f} ms", lambda v: v >= 20))
    y = 158
    for title, key, fmt, bad in parts:
        c.text(60, y, title, 24, bold=True)
        for j, w in enumerate(ws):
            c.text(626 + j * 172, y, f"{w} worker" + ("s" if w > 1 else ""), 19, MUTED, anchor="m")
        for i, (k, label) in enumerate(rows):
            yy = y + 18 + i * 60
            c.text(60, yy + 34, label, 21, mono=False)
            for j, w in enumerate(ws):
                v = get[(k, w)][key]
                c.panel(545 + j * 172, yy, 162, 52, 0x4A1D20 if bad(v) else 0x12291A)
                c.text(626 + j * 172, yy + 34, fmt(v), 21, bold=True, anchor="m")
        y += 374
    return c


def chaos_matrix(data):
    c = Canvas(1500, 640)
    n = data["summary"][0]
    st = data["settings"]
    c.text(60, 62, "What each version gets wrong when workers die or freeze", 32, bold=True)
    c.text(60, 102, f"Totals of {n['runs']} runs: {n['jobs']} jobs, {n['kills']} kills, {n['pauses']} freezes of {st['pause']:g} s, lease {st['lease']:g} s, {st['workers']} workers.", 21, MUTED)
    cols = (("never_done", "never", "finished"), ("extra_executions", "extra", "runs"), ("overlapping_attempts", "two attempts", "at once"),
            ("stale_results_accepted", "late result", "accepted"), ("stale_results_refused", "late result", "refused"), ("stopped_after_lost_lease", "stopped after", "losing lease"))
    for j, (_, a, b) in enumerate(cols):
        c.text(421 + j * 182, 158, a, 20, MUTED, anchor="m")
        c.text(421 + j * 182, 184, b, 20, MUTED, anchor="m")
    for i, s in enumerate(data["summary"]):
        y = 204 + i * 84
        c.text(60, y + 47, NAMES[s["variant"]], 24)
        for j, (k, _, _) in enumerate(cols):
            v = s[k]
            wrong, safe = k in ("never_done", "stale_results_accepted"), j > 3
            fill = (0x4A1D20 if v else 0x12291A) if wrong else PANEL if safe or not v else 0x3A2A17
            c.panel(335 + j * 182, y, 172, 74, fill)
            c.text(421 + j * 182, y + 48, str(v), 30, bold=True, anchor="m")
    c.text(60, 576, "Red: a lost job, or a result from a replaced attempt. Orange: repeated work, which a lease limits but cannot rule out.", 20, MUTED)
    c.text(60, 606, "Each row adds one rule to the row above it.", 20, MUTED)
    return c


def timeline(lines):
    """Drawn from the real log of demo_pause.sh."""
    ev = {}
    for line in lines:
        m = re.match(r"\[(\d+):(\d+):([\d.]+) (\S+)\] (.*)", line)
        if m:
            t = int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])
            for key, text in (("s1", "attempt 1: start"), ("s2", "attempt 2: start"), ("stop", "-STOP"), ("cont", "-CONT"),
                              ("refused", "REFUSED"), ("end", "attempt 2: exit 0")):
                if text in m[5]:
                    ev[key] = t
    t0 = ev["s1"]
    ev = {k: v - t0 for k, v in ev.items()}
    c = Canvas(1500, 620)
    c.text(60, 62, "A frozen worker wakes up with a result nobody wants", 32, bold=True)
    c.text(60, 102, "Times from one run of demo_pause.sh: one 4 s job, a 3 s lease, renewed every second.", 21, MUTED)
    x = lambda t: 200 + t * 138
    for s in range(0, 10):
        c.rect(x(s), 150, 1, 350, BORDER)
        c.text(x(s), 528, f"{s} s", 18, MUTED, anchor="m")
    c.text(60, 226, "w2", 28, bold=True)
    c.text(60, 416, "w1", 28, bold=True)
    c.box(x(0), 180, x(ev["stop"]) - x(0), 74, 0x1F6FEB)
    c.text(x(0) + 14, 225, "attempt 1", 21, bold=True)
    c.panel(x(ev["stop"]), 180, x(ev["cont"]) - x(ev["stop"]), 74)
    c.text((x(ev["stop"]) + x(ev["cont"])) / 2, 225, "w2 frozen; its job runs on and ends at 4 s", 21, MUTED, anchor="m")
    c.box(x(ev["refused"]) - 3, 170, 6, 94, RED, 3)
    c.text(x(ev["refused"]) + 14, 212, "exit 0 for attempt 1", 21, RED, bold=True)
    c.text(x(ev["refused"]) + 14, 242, "refused", 21, RED, bold=True)
    c.box(x(ev["s2"]) - 2, 254, 4, 116, ORANGE, 2)
    c.text(x(ev["s2"]) - 14, 318, "lease ran out, w1 claims attempt 2", 21, ORANGE, anchor="r")
    c.box(x(ev["s2"]), 370, x(ev["end"]) - x(ev["s2"]), 74, 0x238636)
    c.text(x(ev["s2"]) + 14, 415, "attempt 2", 21, bold=True)
    c.text(x(ev["end"]) - 14, 415, "exit 0, accepted", 21, bold=True, anchor="r")
    c.text(60, 580, "The write says which attempt it belongs to, and the row has moved on to attempt 2.", 21, MUTED)
    return c


def terminal(lines):
    """The real output of demo.sh, drawn as a terminal."""
    lines = [x.replace('echo "tests pass" > job-$AGENTQ_JOB.$AGENTQ_ATTEMPT.log', "...") for x in lines]
    c = Canvas(1500, 90 + 31 * len(lines) + 24)
    c.panel(20, 16, 1460, c.h - 32)
    for i, col in enumerate((RED, ORANGE, GREEN)):
        c.box(44 + i * 26, 34, 14, 14, col, 7)
    c.text(750, 48, "sh scripts/agent-job-queue/demo.sh", 19, MUTED, mono=True, anchor="m")
    for i, line in enumerate(lines):
        color = RED if line.startswith("---") or " failed " in line else BLUE if "attempt 2" in line or line.startswith("  2 ") else TEXT
        if line:
            c.text(48, 92 + i * 31, line, 20, color, mono=True)
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--png", help="write PNG copies into this directory instead of the WebP files")
    o = ap.parse_args()
    read = lambda n: open(os.path.join(DATA, n)).read().rstrip("\n").split("\n")
    ch, cl = load("chaos.json"), load("claims.json")
    for sub, canvas in (("", header(ch)), ("claims", claims(cl)), ("chaos", chaos_matrix(ch)),
                        ("frozen-worker", timeline(read("demo_pause.txt"))), ("demo", terminal(read("demo.txt")))):
        folder = "posts" if sub else "headers"
        name = SLUG + ("-" + sub if sub else "")
        path = os.path.join(ROOT, "assets/img", folder, "ai", name + ".webp")
        canvas.save(path, os.path.join(o.png, (sub or "header") + ".png") if o.png else None)


if __name__ == "__main__":
    main()
