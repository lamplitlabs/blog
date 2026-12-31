#!/usr/bin/env python3
"""Draw the retry flow of the post azure-openai-429-rate-limit-retry-dotnet.

Usage: python3 scripts/azure-openai-429-retry/gen_images.py   (from the repo root)

The figure holds no measurement. It draws what the Polly pipeline in the post's
code block does; every number is a setting copied from that block (statuses 429
and 503, MaxRetryAttempts = 6, Delay = 1 s, exponential, jitter). Change both
together.

The canvas comes from scripts/rust-vs-go-cpu-bound: a text that touches another
text, an arrow or the image margin stops the script. Needs Pillow and the Arial
fonts of macOS.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "rust-vs-go-cpu-bound"))
from gen_images import BOLD, REG, S, Canvas  # noqa: E402  (the sibling script, not this file)

FLOW = "assets/img/posts/ai/azure-openai-429-retry-decision-flow.webp"
FG, MUTED, LINE = (17, 24, 39), (75, 85, 99), (100, 116, 139)
SLATE, BLUE = ((226, 232, 240), (71, 85, 105)), ((219, 234, 254), (37, 99, 235))
GREEN, RED = ((220, 252, 231), (22, 163, 74)), ((254, 226, 226), (220, 38, 38))
AMBER = ((254, 243, 199), (217, 119, 6))

LEFT, RIGHT = (100, 460), (560, 870)  # x ranges of the two columns
MID = sum(LEFT) / 2
H = 92


def box(c, xs, y, colours, title, detail, question=False):
    (l, r), (fill, edge) = xs, colours
    if question:  # a hexagon marks a decision
        pts = [(l, y + H / 2), (l + 28, y), (r - 28, y), (r, y + H / 2), (r - 28, y + H), (l + 28, y + H)]
        pts = [(px * S, py * S) for px, py in pts]
        c.d.polygon(pts, fill=fill)
        c.d.line(pts + pts[:2], fill=edge, width=3 * S, joint="curve")
    else:
        c.d.rounded_rectangle([v * S for v in (l, y, r, y + H)], radius=12 * S, fill=fill, outline=edge, width=3 * S)
    c.text((l + r) / 2, y + 40, title, 28, FG, BOLD, "ms")
    c.text((l + r) / 2, y + 72, detail, 23, FG, REG, "ms")


def arrow(c, *pts):
    """A line through pts with a head at the last one; no text may touch it."""
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        seg = (min(x0, x1) - 2, min(y0, y1) - 2, max(x0, x1) + 2, max(y0, y1) + 2)
        c.rect(seg, LINE)
        c.taken.append((seg, "arrow"))  # arrows may meet each other, so take() is not asked
    (x0, y0), (x, y) = pts[-2:]
    dx, dy = (x > x0) - (x < x0), (y > y0) - (y < y0)
    head = [(x, y), (x - 16 * dx - 9 * dy, y - 16 * dy - 9 * dx), (x - 16 * dx + 9 * dy, y - 16 * dy + 9 * dx)]
    c.d.polygon([(px * S, py * S) for px, py in head], fill=LINE)


def flow():
    c = Canvas(900, 920, (255, 255, 255))
    c.text(40, 62, "What the retry pipeline does with each call", 36, FG, BOLD)
    c.text(40, 100, "SDK retry off (maxRetries: 0), Polly decides", 26, MUTED)
    y = [136 + i * 142 for i in range(5)]

    # Arrows first, so that the boxes cover their ends.
    for i, label in enumerate(("error", "yes", "yes", "yes")):
        arrow(c, (MID, y[i] + H), (MID, y[i + 1] - 2))
        c.text(MID + 16, y[i] + H + 33, label, 24, FG, BOLD)
    for i, label in enumerate(("ok", "no", "no")):
        arrow(c, (LEFT[1], y[i] + H / 2), (RIGHT[0] - 2, y[i] + H / 2))
        c.text(sum((LEFT[1], RIGHT[0])) / 2 - 4, y[i] + H / 2 - 12, label, 24, FG, BOLD, "ms")
    right = sum(RIGHT) / 2
    arrow(c, (LEFT[1], y[3] + H / 2), (right, y[3] + H / 2), (right, y[4] - 2))
    c.text((LEFT[1] + RIGHT[0]) / 2 - 4, y[3] + H / 2 - 12, "no", 24, FG, BOLD, "ms")
    # Both waits lead back to the call.
    bottom = y[4] + H + 40
    c.rect((MID - 2, y[4] + H, MID + 2, bottom), LINE)
    arrow(c, (right, y[4] + H), (right, bottom), (50, bottom), (50, y[0] + H / 2), (LEFT[0] - 2, y[0] + H / 2))
    c.text(MID, bottom + 32, "then call again", 24, FG, BOLD, "ms")

    box(c, LEFT, y[0], SLATE, "Call Azure OpenAI", "CompleteChatAsync")
    box(c, RIGHT, y[0], GREEN, "Return the answer", "no retry needed")
    box(c, LEFT, y[1], BLUE, "Status 429 or 503?", "ShouldHandle", True)
    box(c, RIGHT, y[1], RED, "Throw at once", "not retried")
    box(c, LEFT, y[2], BLUE, "Retries left?", "MaxRetryAttempts = 6", True)
    box(c, RIGHT, y[2], RED, "Fail", "user or queue decides")
    box(c, LEFT, y[3], BLUE, "Retry-After sent?", "DelayGenerator", True)
    box(c, LEFT, y[4], AMBER, "Wait that long", "the service knows best")
    box(c, RIGHT, y[4], AMBER, "Backoff + jitter", "1 s base, doubles")
    c.save(FLOW)


if __name__ == "__main__":
    flow()
