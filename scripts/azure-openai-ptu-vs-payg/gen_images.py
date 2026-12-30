#!/usr/bin/env python3
"""Draw the two images of the post enterprise-ai-azure-openai-ptu-vs-pay-as-you-go-sustained-load.

Usage: python3 scripts/azure-openai-ptu-vs-payg/gen_images.py   (from the repo root)

UNPUBLISHED DATA. The latency, 429 and spillover figures are copied from the
first version of the post. No harness or raw data is published for them, so
this script does not compute or check them, and both images say so.

The costs are estimates, computed below from an example workload and Azure list
prices read from the Azure Retail Prices API on 30 December 2026. They are not
bills. The 60 and 40 PTU sizes and the 15 % spill share are the post's
unpublished inputs, not a sizing recommendation.

The canvas and colours come from scripts/rust-vs-go-cpu-bound: a text that
touches another text, a bar or the image margin stops the script. Needs Pillow
and the Arial fonts of macOS.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "rust-vs-go-cpu-bound"))
from gen_images import BOLD, DARK, YELLOW, Canvas  # noqa: E402  (the sibling script, not this file)

HEADER = "assets/img/headers/ai/enterprise-ai-ptu-vs-payg-azure-openai.webp"
CHART = "assets/img/posts/ai/enterprise-ai-ptu-vs-payg-cost-latency-table.webp"
LABEL = "Latency, 429s, spillover: unpublished data. Costs: estimates."
AMBER, RED, BLUE, GREEN = (245, 158, 11), (239, 68, 68), (59, 130, 246), (34, 197, 94)

# Example workload: 60 requests a minute for 30 days, 1,100 tokens in, 250 out.
REQUESTS = 60 * 60 * 24 * 30
# List prices in USD: gpt-4o Global Standard per million tokens; one PTU.
INPUT, OUTPUT = 2.50, 10.00
PTU_HOUR = 2      # Regional, East US 2 (Global is 1)
PTU_MONTH = 260   # Global, one-month reservation
HOURS = 730

# Rounded to 100 first, as in the text: 13,608 -> 13,600.
PAYG = round(REQUESTS * (1100 * INPUT + 250 * OUTPUT) / 1e6, -2)
COST = {
    "payg": PAYG,
    "hourly": 60 * HOURS * PTU_HOUR,
    "reserved": 60 * PTU_MONTH,
    "spill": 40 * PTU_MONTH + 0.15 * PAYG,
    "batch": 0.7 * PAYG + 0.3 * PAYG / 2,
}

# Copied from the first version of the post; nothing in this repository backs them.
P95_S = [("Pay-as-you-go", 4.8, AMBER), ("60 PTU", 1.7, BLUE), ("+ spillover", 2.4, GREEN)]
ROWS = [
    ("payg", "Pay-as-you-go (Global)", "", "1.9 s / 4.8 s", "0.6 %"),
    ("hourly", "60 PTU, hourly", "$2 per PTU-hour x 730 hours", "1.1 s / 1.7 s", "0"),
    ("reserved", "60 PTU, one-month reservation", "$260 per PTU", "1.1 s / 1.7 s", "0"),
    ("spill", "40 PTU reserved + spillover", "15 % spilled to pay-as-you-go", "1.2 s / 2.4 s", "0"),
    ("batch", "Pay-as-you-go + Batch API", "30 % async at half price", "1.9 s / 4.8 s sync", "0.6 %"),
]


def label(c, x, y, w, h, size):
    c.rect((x, y, x + w, y + h), YELLOW, r=8)
    c.text(x + w / 2, y + h / 2, LABEL, size, DARK, BOLD, "mm")


def chart():
    fg, muted, white = (17, 24, 39), (85, 85, 85), (255, 255, 255)
    c = Canvas(1200, 700, white)
    label(c, 40, 24, 1120, 64, 34)
    c.text(40, 132, "Five options for one example gpt-4o workload, per month", 30, fg, BOLD)
    c.rect((40, 156, 1160, 210), (30, 41, 59))
    cols = (56, 500, 680, 850, 1080)
    for x, s in zip(cols, ("Option", "Est. cost", "Est. $/1K", "p50 / p95", "429s")):
        c.text(x, 192, s, 24, white, BOLD)
    for i, (key, name, detail, latency, throttled) in enumerate(ROWS):
        y = 210 + i * 79
        if i % 2:
            c.rect((40, y, 1160, y + 80), (241, 245, 249))
        c.text(cols[0], y + (36 if detail else 48), name, 25, fg, BOLD)
        if detail:
            c.text(cols[0], y + 65, detail, 21, muted)
        c.text(cols[1], y + 48, f"${COST[key]:,.0f}", 25, fg)
        c.text(cols[2], y + 48, f"${COST[key] / REQUESTS * 1000:.2f}", 25, fg)
        c.text(cols[3], y + 48, latency, 25, fg)
        c.text(cols[4], y + 48, throttled, 25, fg)
    c.text(40, 638, "Costs: list prices of 30 December 2026. $2 is the Regional hourly rate, $260 the Global reservation.", 22, muted)
    c.text(40, 668, "Microsoft's sizing table gives about 101 PTU, not 60, for this workload's peak.", 22, muted)
    c.save(CHART)


def header():
    # Home page cards crop the sides, so everything stays inside x = 120..1080.
    fg, muted = (255, 255, 255), (176, 190, 220)
    c = Canvas(1200, 630, (15, 23, 42))
    c.rect((0, 0, 1200, 12), BLUE)
    c.text(120, 94, "PTU vs pay-as-you-go", 64, fg, BOLD)
    c.text(120, 142, "Azure OpenAI gpt-4o, one example workload", 32, muted)
    base = 440
    c.text(120, 194, "Estimated cost per month", 26, fg, BOLD)
    c.text(706, 194, "Reported p95 latency", 26, fg, BOLD)

    def bar(x, h, colour, value, lines):
        c.rect((x, base - h, x + 100, base), colour, what=f"bar {lines[0]} {value}")
        c.text(x + 50, base - h - 9, value, 24, fg, BOLD, "ms")
        for i, s in enumerate(lines):
            c.text(x + 50, base + 28 + i * 27, s, 19, muted, anchor="ms")

    bars = [("payg", AMBER, ("Pay-as-you-go",)), ("hourly", RED, ("60 PTU,", "hourly")),
            ("reserved", BLUE, ("60 PTU,", "reserved")), ("spill", GREEN, ("40 PTU", "+ spillover"))]
    for i, (key, colour, lines) in enumerate(bars):
        bar(132 + i * 136, COST[key] / 440, colour, f"${COST[key]:,.0f}", lines)
    for i, (name, s, colour) in enumerate(P95_S):
        bar(710 + i * 132, s * 40, colour, f"{s} s", (name,))
    label(c, 120, 522, 960, 72, 29)
    c.save(HEADER)


if __name__ == "__main__":
    chart()
    header()
