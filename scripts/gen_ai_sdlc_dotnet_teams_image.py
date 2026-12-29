#!/usr/bin/env python3
"""Draw the six-phase diagram of _posts/AI/2026-10-03-ai-sdlc-dotnet-teams.md.

The file is both the header and the body figure of the post, so it is 1600x840
(40:21, the box Chirpy 7.6 crops post headers to). Every line is measured and
wrapped to its card; the script stops if a word or a block does not fit.
Run from the repository root: python3 scripts/gen_ai_sdlc_dotnet_teams_image.py
"""
from PIL import Image, ImageDraw, ImageFont

OUT = "assets/img/headers/ai/ai-sdlc-dotnet-teams.webp"
W, H = 1600, 840
FONT = "/System/Library/Fonts/Helvetica.ttc"

BG = (17, 24, 39)
PANEL = (31, 41, 55)
BORDER = (75, 85, 99)
FG = (243, 244, 246)
MUTED = (156, 163, 175)
YELLOW = (252, 211, 77)

PHASES = [
    ("Plan", (37, 99, 235),
     ["Draft user stories", "Split epics", "Estimate risk"],
     "Gate: product owner signs off scope"),
    ("Design", (124, 58, 237),
     ["Propose architecture", "Generate ADR drafts", "Threat-model prompts"],
     "Gate: architect review"),
    ("Code", (5, 150, 105),
     ["Copilot completions", "Refactor suggestions", "Explain legacy code"],
     "Gate: pull request review"),
    ("Test", (217, 119, 6),
     ["Generate unit tests", "Edge-case discovery", "Prompt regression suite"],
     "Gate: CI must stay green"),
    ("Release", (220, 38, 38),
     ["Release notes", "Changelog summaries", "Rollout checklist"],
     "Gate: human approves"),
    ("Operate", (8, 145, 178),
     ["Log triage", "Incident summaries", "Runbook lookup"],
     "Gate: on-call decides action"),
]
RULE = ("AI drafts, humans decide. Every phase keeps one gate a person owns, and every "
        "AI output is checked by something deterministic: a compiler, a test suite, "
        "a linter or a policy check.")

MARGIN = 60
GAP = 28
CARD_W = (W - 2 * MARGIN - 5 * GAP) // 6
CARD_TOP, CARD_BOTTOM = 188, 598
HEAD_H = 64
PAD = 18
LINE = 29        # line height inside a card
ITEM_GAP = 12    # extra space between two items, so a wrapped item reads as one
GATE_TOP = 494


def font(size):
    return ImageFont.truetype(FONT, size)


def wrap(d, text, f, width):
    lines = []
    for word in text.split():
        joined = f"{lines[-1]} {word}" if lines else word
        if lines and d.textlength(joined, font=f) <= width:
            lines[-1] = joined
        else:
            lines.append(word)
        if d.textlength(lines[-1], font=f) > width:
            raise SystemExit(f"'{lines[-1]}' is wider than {width}px")
    return lines


def block(d, x, y, text, f, fill, width, line, bottom):
    """Draw text wrapped to width; return the y below it, never past bottom."""
    for s in wrap(d, text, f, width):
        d.text((x, y), s, font=f, fill=fill)
        y += line
    if y > bottom:
        raise SystemExit(f"'{text}' ends at y={y}, below {bottom}")
    return y


def main():
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((MARGIN, 42), "The AI-assisted SDLC", font=font(54), fill=FG)
    d.text((MARGIN, 112), "Where AI helps in each phase, and which gate stays human",
           font=font(30), fill=MUTED)

    body = font(24)
    text_w = CARD_W - 2 * PAD
    for i, (name, colour, items, gate) in enumerate(PHASES):
        x = MARGIN + i * (CARD_W + GAP)
        d.rounded_rectangle((x, CARD_TOP, x + CARD_W, CARD_BOTTOM), 18,
                            fill=PANEL, outline=colour, width=4)
        d.rounded_rectangle((x, CARD_TOP, x + CARD_W, CARD_TOP + HEAD_H), 18, fill=colour,
                            corners=(True, True, False, False))
        d.text((x + PAD, CARD_TOP + HEAD_H // 2), name, font=font(32), fill=FG, anchor="lm")
        y = CARD_TOP + HEAD_H + 18
        for item in items:
            y = block(d, x + PAD, y, item, body, FG, text_w, LINE, GATE_TOP - 16) + ITEM_GAP
        d.line((x + PAD, GATE_TOP - 14, x + CARD_W - PAD, GATE_TOP - 14), fill=BORDER, width=2)
        block(d, x + PAD, GATE_TOP, gate, body, YELLOW, text_w, LINE, CARD_BOTTOM - 12)
        if i < 5:
            ax, ay = x + CARD_W + 6, (CARD_TOP + CARD_BOTTOM) // 2
            d.polygon([(ax, ay - 10), (ax, ay + 10), (ax + GAP - 11, ay)], fill=MUTED)

    top, bottom = 632, 796
    d.rounded_rectangle((MARGIN, top, W - MARGIN, bottom), 18, fill=PANEL, outline=BORDER, width=2)
    d.text((MARGIN + 30, top + 18), "Rule of thumb", font=font(30), fill=YELLOW)
    block(d, MARGIN + 30, top + 66, RULE, font(26), FG, W - 2 * MARGIN - 60, 36, bottom - 12)

    img.save(OUT, "WEBP", quality=90, method=6)
    print(f"{OUT}: {W}x{H}, card text width {text_w}px")


if __name__ == "__main__":
    main()
