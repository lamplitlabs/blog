#!/usr/bin/env python3
"""Draw the post's images from the recorded results: python3 gen_images.py (Pillow, macOS fonts)"""
import json
import pathlib

from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parents[2]
DATA = ROOT / "scripts/data/pii-placeholders/results.json"
SLUG = "enterprise-ai-personal-data-placeholders-measured"
BG, PANEL, BORDER = "#0d1117", "#161b22", "#30363d"
TEXT, MUTED, BLUE, RED, GREEN, AMBER = "#e6edf3", "#9aa4af", "#58a6ff", "#f85149", "#3fb950", "#d29922"
S = 2
MAIN = "qwen3-4b-instruct-2507-q4_k_m"
NAMES = {"raw": ("Real names", "Anna Keller"), "tag": ("Numbered tag", "<PERSON_1>"),
         "tag-no-note": ("Numbered tag, model not told", "<PERSON_1>"),
         "random tag": ("Random id in a tag", "<PERSON_7daa494addf1>"), "random id": ("Random id", "PERSON_7daa494addf1"),
         "type only": ("Type only", "<PERSON>"), "fake": ("Fake name, full name mapped", "Clara Brandt"),
         "fake+parts": ("Fake name, parts mapped too", "Clara Brandt")}


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.im = Image.new("RGB", (w * S, h * S), BG)
        self.d = ImageDraw.Draw(self.im)

    def text(self, x, y, s, size=24, color=TEXT, bold=False, mono=False, anchor="ls"):
        name = "/System/Library/Fonts/Menlo.ttc" if mono else f"/System/Library/Fonts/Supplemental/Arial{' Bold' if bold else ''}.ttf"
        font = ImageFont.truetype(name, size * S)
        self.d.text((x * S, y * S), s, font=font, fill=color, anchor=anchor)
        return self.d.textlength(s, font=font) / S

    def box(self, x, y, w, h, color, r=6, outline=None):
        self.d.rounded_rectangle([x * S, y * S, (x + w) * S, (y + h) * S], r * S, fill=color, outline=outline, width=S)

    def spans(self, x, y, parts, size):
        for s, color in parts:
            x += self.text(x, y, s, size, color, mono=True)

    def save(self, kind):
        out = ROOT / f"assets/img/{kind}.webp"
        out.parent.mkdir(parents=True, exist_ok=True)
        self.im.resize((self.w, self.h), Image.LANCZOS).save(out, "WEBP", quality=90, method=6)
        print(out.relative_to(ROOT), self.w, self.h)


def header(get):
    c = Canvas(1600, 840)
    c.text(80, 118, "Hide the names,", 66, bold=True)
    c.text(80, 196, "then put them back", 66, bold=True)
    c.text(80, 256, "Replies with every name and number right, out of 150 (Qwen3 4B)", 28, MUTED)
    rows = ["raw", "tag", "random tag", "random id", "fake", "fake+parts", "type only"]
    for i, style in enumerate(rows):
        y, right = 296 + i * 72, get("reply", style)["right"]
        c.text(80, y + 40, NAMES[style][0], 30)
        c.box(560, y + 8, 860, 44, PANEL)
        color = BLUE if style == "raw" else GREEN if right >= 145 else AMBER if right else RED
        if right:
            c.box(560, y + 8, 860 * right / 150, 44, color)
        c.text(1445, y + 42, str(right), 34, color, bold=True)
    return c


def stream():
    c = Canvas(1500, 660)
    c.text(50, 62, "One answer, arriving in pieces", 38, bold=True)
    c.text(50, 104, "The model wrote: Hi <PERSON_1>, we will ask <PERSON_2>.", 24, MUTED)
    chunks = ["Hi <", "PERSON", "_", "1", ">, we", " will ask <", "PERSON", "_", "2", ">."]
    x = 50
    for s in chunks:
        w = len(s) * 15.1 + 24
        c.box(x, 134, w, 54, PANEL, outline=BORDER)
        c.text(x + 12, 169, s, 25, mono=True)
        x += w + 10
    c.box(50, 226, 1400, 176, PANEL, 10, BORDER)
    c.text(78, 272, "Replace inside each piece", 27, RED, bold=True)
    c.spans(78, 326, [("Hi ", TEXT), ("<PERSON_1>", RED), (", we will ask ", TEXT), ("<PERSON_2>", RED), (".", TEXT)], 27)
    c.text(78, 374, "No piece holds a whole token, so nothing is ever replaced.", 24, MUTED)
    c.box(50, 430, 1400, 190, PANEL, 10, BORDER)
    c.text(78, 476, "Hold back what could still become a token", 27, GREEN, bold=True)
    c.spans(78, 530, [("Hi ", TEXT), ("Anna Keller", GREEN), (", we will ask ", TEXT), ("Jonas Weber", GREEN), (".", TEXT)], 27)
    c.text(78, 582, "\"Hi \" is shown at once. \"<PERSON_1\" waits until \">\" arrives, then the name is shown.", 24, MUTED)
    return c


def swapped(ticket):
    c = Canvas(1500, 620)
    c.text(50, 62, "A real mix-up with random ids", 38, bold=True)
    c.text(50, 104, "An invented ticket and the 4B model's reply, shortened", 24, MUTED)
    who = [(ticket["agent_id"], "support agent", AMBER), (ticket["neighbour_id"], "neighbour, has the parcel", GREEN)]
    c.box(50, 134, 1400, 220, PANEL, 10, BORDER)
    c.text(78, 180, "What the model read", 27, BLUE, bold=True)
    c.spans(78, 232, [(who[0][0], AMBER), (" from support told me ...", TEXT)], 25)
    c.spans(78, 282, [("... my letterbox, ", TEXT), (who[1][0], GREEN), (" accepted it.", TEXT)], 25)
    c.text(78, 330, "Orange is the support agent. Green is the neighbour.", 23, MUTED)
    c.box(50, 382, 1400, 196, PANEL, 10, BORDER)
    c.text(78, 428, "What it wrote", 27, RED, bold=True)
    c.spans(78, 480, [("we'll check with the neighbour, ", TEXT), (who[0][0], AMBER)], 25)
    c.text(78, 538, "A valid id, so it is filled in without an error: the customer is told the wrong person has the parcel.", 24, MUTED)
    return c


def unknown(get):
    c = Canvas(1500, 590)
    c.text(50, 62, "When the answer is inside the hidden value", 38, bold=True)
    c.text(50, 104, "\"Which country code does the phone number start with? Code only, or UNKNOWN.\" 150 tickets, Qwen3 4B", 24, MUTED)
    x = 50
    for color, label, w in [(GREEN, "right", 130), ("#6e7681", "says UNKNOWN", 240), (RED, "wrong, stated as fact", 300)]:
        c.box(x, 130, 24, 24, color, 4)
        c.text(x + 34, 151, label, 23)
        x += w
    for i, style in enumerate(["raw", "tag", "tag-no-note", "random tag", "random id", "fake"]):
        r, y, x = get("value", style), 178 + i * 66, 500
        c.text(50, y + 35, "Fake number" if style == "fake" else "Real number" if style == "raw" else NAMES[style][0], 26)
        for key, color in (("right", GREEN), ("unknown", "#6e7681"), ("wrong", RED)):
            w = 940 * r.get(key, 0) / 150
            if w:
                c.box(x, y + 6, w - 2, 44, color, 3)
                if w > 24:
                    c.text(x + w / 2, y + 37, str(r[key]), 24 if w > 40 else 18, "#0d1117" if color == GREEN else TEXT, bold=True, anchor="ms")
            x += w
    return c


def main():
    rows = json.loads(DATA.read_text())["answers"]
    table = {(r["task"], r["style"]): r for r in rows if r["model"] == MAIN}

    def get(task, style):
        return table[task, style]
    header(get).save(f"headers/ai/{SLUG}")
    stream().save(f"posts/ai/{SLUG}-stream")
    from tickets import make, ticket
    facts, text = ticket(18)
    swap = make("random id", facts, 18)
    swap.hide(text)
    ids = {v: k for k, v in swap.values.items()}
    swapped(dict(agent_id=ids[facts["agent"]], neighbour_id=ids[facts["neighbour"]])).save(f"posts/ai/{SLUG}-mix-up")
    unknown(get).save(f"posts/ai/{SLUG}-unknown")


if __name__ == "__main__":
    main()
