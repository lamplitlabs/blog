#!/usr/bin/env python3
"""Draw the two images of the post azure-openai-prompt-caching-dotnet.

Usage: python3 scripts/azure-openai-prompt-caching/gen_images.py   (from the repo root)

UNPUBLISHED DATA. The figures below are copied from the first version of the
post. No harness or raw data is published for them, so this script does not
compute or check them, and both images say so. Do not quote them as verified.

Every text registers its box: a text that touches another text, a bar, a table
column or the image margin stops the script.
"""
import os

from PIL import Image, ImageDraw, ImageFont

HEADER = "assets/img/headers/ai/azure-openai-prompt-caching-dotnet.webp"
CHART = "assets/img/posts/ai/azure-openai-prompt-caching-results.webp"
BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
REG = "/System/Library/Fonts/Supplemental/Arial.ttf"
LABEL = "Unpublished data: readers cannot check these figures"

# Copied from the first version of the post; nothing in this repository backs them.
TTFT_MS = {"Without cache": 1740, "With cache": 610}
ROWS = [
    ("Cache hit ratio", "0 %", "91 %"),
    ("p50 time-to-first-token", "1 740 ms", "610 ms"),
    ("p95 time-to-first-token", "2 960 ms", "1 120 ms"),
    ("Billed input tokens / req", "3 220", "1 810 (equiv.)"),
    ("Input cost / 1 000 req", "$8.05", "$4.53"),
]
S = 3  # drawn at three times the size, then scaled down for smooth edges


class Canvas:
    def __init__(self, w, h, bg):
        self.w, self.h, self.taken = w, h, []
        self.img = Image.new("RGB", (w * S, h * S), bg)
        self.d = ImageDraw.Draw(self.img)

    def take(self, box, what):
        for (l, t, r, b), name in self.taken:
            assert not (box[0] < r and l < box[2] and box[1] < b and t < box[3]), f"{what!r} overlaps {name!r}"
        self.taken.append((box, what))

    def rect(self, box, fill, r=0, what=None):
        """Draw a box; a `what` marks it as something no text may touch."""
        if what:
            self.take(box, what)
        self.d.rounded_rectangle([v * S for v in box], radius=r * S, fill=fill)

    def text(self, x, y, s, size, colour, face=REG, anchor="ls", right=None):
        """Draw s; it must end before `right` (default: the image margin)."""
        f = ImageFont.truetype(face, size * S)
        box = [v / S for v in self.d.textbbox((x * S, y * S), s, font=f, anchor=anchor)]
        limit = right or self.w - 40
        assert box[0] >= 38 and box[1] >= 20 and box[2] <= limit and box[3] <= self.h - 20, (s, box)
        self.take((box[0] - 4, box[1] - 4, box[2] + 4, box[3] + 4), s)
        self.d.text((x * S, y * S), s, font=f, fill=colour, anchor=anchor)

    def label(self, x, y, w, h, size, fill, colour):
        self.rect((x, y, x + w, y + h), fill, r=8)
        self.text(x + w / 2, y + h / 2, LABEL, size, colour, BOLD, "mm", right=x + w - 16)

    def save(self, path):
        self.img.resize((self.w, self.h), Image.LANCZOS).save(path, "WEBP", lossless=True, method=6)
        print(path, self.w, self.h, os.path.getsize(path), "bytes")


def chart():
    fg, muted, blue, stripe = (26, 26, 26), (85, 85, 85), (0, 120, 212), (239, 243, 248)
    c = Canvas(1200, 700, (255, 255, 255))
    c.label(40, 28, 1120, 68, 36, (255, 224, 130), (60, 40, 0))
    c.text(40, 146, "Prompt caching: 200 requests, gpt-4o, 3 100-token prefix + ~120-token user turn", 28, fg)
    c.text(40, 184, "Reported for a .NET 8 console app and Azure OpenAI (East US 2); no harness or raw data published", 23, muted)
    cols, top, rh = (60, 540, 880), 212, 66
    for i, row in enumerate([("Metric", "Prefix varies per request", "Static prefix first"), *ROWS]):
        y = top + i * rh
        c.rect((40, y, 1160, y + rh), blue if i == 0 else stripe if i % 2 == 0 else (255, 255, 255))
        for x, right, cell in zip(cols, (cols[1] - 16, cols[2] - 16, 1148), row):
            c.text(x, y + 43, cell, 27, (255, 255, 255) if i == 0 else fg, BOLD if i == 0 else REG, right=right)
    c.text(40, 648, "Cost row: list price with a 50 % discount on cached input tokens", 23, muted)
    c.save(CHART)


def header():
    fg, muted = (255, 255, 255), (176, 190, 220)
    c = Canvas(1200, 630, (17, 24, 39))
    c.rect((0, 0, 1200, 12), (0, 120, 212))
    c.text(60, 112, "Azure OpenAI Prompt Caching in .NET", 56, fg)
    c.text(60, 174, "Put the static prefix first so the cache can reuse it", 32, muted)
    for (name, ms), y, colour in zip(TTFT_MS.items(), (262, 392), ((222, 80, 80), (72, 194, 120))):
        shown = f"{ms:,}".replace(",", " ")
        c.text(60, y, f"{name}: {shown} ms to first token", 32, fg)
        c.rect((60, y + 22, 60 + ms / 2, y + 66), colour, what=f"bar {name}")
    c.label(60, 508, 1080, 72, 36, (255, 224, 130), (60, 40, 0))
    c.save(HEADER)


if __name__ == "__main__":
    chart()
    header()
