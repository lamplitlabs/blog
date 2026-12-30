#!/usr/bin/env python3
"""Draw the two images of the post pgvector-vs-qdrant-vector-search-latency.

Usage: python3 scripts/pgvector-vs-qdrant/gen_images.py   (from the repo root)

UNPUBLISHED DATA. The figures below are copied from the first version of the
post. No harness or raw data is published for them, so this script does not
compute or check them, and both images say so. Do not quote them as verified.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "rust-vs-go-cpu-bound"))
from gen_images import BOLD, Canvas  # noqa: E402

HEADER = "assets/img/headers/performance/pgvector-vs-qdrant-vector-search-latency.webp"
CHART = "assets/img/posts/performance/pgvector-qdrant-vecbench-output.webp"
RED, ORANGE, GREEN = (239, 68, 68), (249, 115, 22), (34, 197, 94)

# p99 in ms, copied from the first version of the post; nothing here backs them.
PLAIN = [("pgvector IVFFlat", 61.0, RED), ("pgvector HNSW", 18.4, ORANGE), ("Qdrant HNSW", 9.7, GREEN)]
FILTERED = [("pgvector HNSW, ef_search = 100", 18.9, "recall 0.71", ORANGE),
            ("pgvector HNSW, ef_search = 400", 47.3, "recall 0.962", ORANGE),
            ("pgvector HNSW, one partition per tenant", 13.6, "recall 0.994", ORANGE),
            ("Qdrant HNSW, payload index", 10.4, "recall 0.979", GREEN)]


def header():
    # Home page cards crop the sides, so everything stays inside x = 120..1080.
    fg, muted = (255, 255, 255), (176, 190, 220)
    c = Canvas(1200, 630, (17, 24, 39))
    c.rect((0, 0, 1200, 12), GREEN)
    c.text(120, 108, "pgvector vs Qdrant", 76, fg, BOLD)
    c.text(120, 160, "Reported top-10 search p99, 1M embeddings", 36, muted)
    for i, (name, ms, colour) in enumerate(PLAIN):
        y = 196 + i * 92
        c.text(120, y + 28, name, 30, fg)
        c.rect((120, y + 40, 120 + ms * 13, y + 72), colour, what=f"bar {name}")
        c.text(136 + ms * 13, y + 67, f"{ms} ms", 30, fg, BOLD)
    c.label(120, 500, 960, 76, 34)
    c.save(HEADER)


def chart():
    fg, muted = (26, 26, 26), (85, 85, 85)
    c = Canvas(1200, 620, (255, 255, 255))
    c.label(40, 24, 1120, 64, 36)
    c.text(40, 138, "Reported p99 with a tenant filter that keeps 0.5% of the rows", 30, fg, BOLD)
    c.text(40, 172, "Lower is better. No harness or raw data is published.", 24, muted)
    for i, (name, ms, recall, colour) in enumerate(FILTERED):
        y = 200 + i * 100
        c.text(40, y + 30, name, 26, fg)
        c.rect((40, y + 42, 40 + ms * 17, y + 78), colour, what=f"bar {name}")
        c.text(56 + ms * 17, y + 69, f"{ms} ms, {recall}", 26, fg, BOLD)
    c.save(CHART)


if __name__ == "__main__":
    header()
    chart()
