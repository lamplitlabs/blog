#!/usr/bin/env python3
"""Draw the pictures of the two posts from the committed rows.

Usage: python3 scripts/http-concurrency/gen_images.py   (from the repo root; needs Pillow and macOS Arial)

Every bar is the median over the rounds in scripts/data/http-concurrency/, the
same value summarise.py prints. A suite without rows is skipped.
"""
import statistics as st
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "rust-vs-go-cpu-bound"), str(HERE)]
from gen_images import BOLD, Canvas  # noqa: E402
from summarise import DATA, by_variant, rows  # noqa: E402

JAVA = (249, 115, 22)
GO, NET, SLOW = (0, 173, 216), (139, 92, 246), (239, 68, 68)
IMG = "assets/img"


def medians(suite, key):
    return {name: st.median(r[key] for r in v) for name, v in by_variant(rows(suite)).items()}


def header(path, title, sub, bars, unit, foot):
    # Home page cards crop the sides, so everything stays inside x = 120..1080.
    fg, muted = (255, 255, 255), (176, 190, 220)
    c = Canvas(1200, 630, (17, 24, 39))
    c.rect((0, 0, 1200, 12), bars[0][2])
    c.text(120, 104, title, 68, fg, BOLD)
    c.text(120, 154, sub, 30, muted)
    step = 384 / len(bars)
    top = max(v for _, v, _ in bars)
    for i, (name, value, colour) in enumerate(bars):
        y = 182 + i * step
        c.text(120, y + 26, name, 28, fg)
        c.rect((120, y + 36, 120 + max(value / top * 740, 4), y + step - 18), colour, what=f"bar {name}")
        c.text(136 + value / top * 740, y + step - 26, f"{value:,.0f}{unit}", 32, fg, BOLD)
    c.text(120, 594, foot, 26, muted)
    c.save(path)


def chart(path, title, sub, panels, share_scale=False):
    """Panels of horizontal bars; each has its own scale unless share_scale joins those with the same unit."""
    fg, muted = (26, 26, 26), (85, 85, 85)
    n = sum(len(b) for _, b, _ in panels)
    h = 130 + 58 * len(panels) + 56 * n + 20
    c = Canvas(1200, h, (255, 255, 255))
    c.text(40, 62, title, 36, fg, BOLD)
    c.text(40, 102, sub, 24, muted)
    y = 130
    for head, bars, unit in panels:
        c.text(40, y + 36, head, 26, fg, BOLD)
        y += 58
        top = max(v for _, group, u in panels if group is bars or (share_scale and u == unit) for _, v, _ in group)
        for name, value, colour in bars:
            c.text(40, y + 34, name, 25, fg)
            c.rect((430, y + 8, 430 + max(value / top * 560, 3), y + 44), colour, what=f"bar {name}")
            c.text(444 + value / top * 560, y + 35, f"{value:,.0f}{unit}", 25, fg, BOLD)
            y += 56
    c.save(path)


def go_vs_dotnet():
    q, p99 = medians("echo", "req_s"), medians("echo", "p99_ms")
    header(f"{IMG}/headers/performance/go-vs-dotnet-concurrency-throughput.webp",
           "Go goroutines vs .NET Tasks", "Requests per second with a 20 ms downstream call, 256 connections",
           [("Go, blocking code", q["go-wait"], GO), (".NET 10, await", q["net10-async"], NET),
            (".NET 10, blocking call", q["net10-blocking"], SLOW)], "", "Apple M2 Pro, median of 9 rounds, busy host")
    names = [("Go", "go-wait", GO), (".NET 8, await", "net8-async", NET), (".NET 10, await", "net10-async", NET),
             (".NET 8, blocking", "net8-blocking", SLOW), (".NET 10, blocking", "net10-blocking", SLOW)]
    chart(f"{IMG}/posts/performance/go-vs-dotnet-wrk-output.webp",
          "Echo with a 20 ms downstream call, 256 connections", "Median of 9 rounds on a busy Apple M2 Pro",
          [("Requests per second, higher is better", [(n, q[k], c) for n, k, c in names], ""),
           ("p99 latency, lower is better", [(n, p99[k], c) for n, k, c in names], " ms")])


def java_vs_dotnet():
    q, p99 = medians("wait", "req_s"), medians("wait", "p99_ms")
    header(f"{IMG}/headers/performance/java-virtual-threads-vs-dotnet-async.webp",
           "Java virtual threads vs .NET", "Requests per second, 100 ms downstream call, 1,000 connections",
           [("Java 21, pool of 200 platform threads", q["java21-platform-200"], SLOW), ("Java 21, virtual threads", q["java21-virtual"], JAVA),
            (".NET 10, async/await", q["net10-async"], NET), ("Go, goroutines", q["go"], GO)], "", "Apple M2 Pro, median of 9 rounds, busy host")
    names = [("Java 21, 200 threads", "java21-platform-200", SLOW), ("Java 21, 1,000 threads", "java21-platform-1000", SLOW),
             ("Java 21, virtual", "java21-virtual", JAVA), ("Java 27, virtual", "java27-virtual", JAVA),
             (".NET 8, await", "net8-async", NET), (".NET 10, await", "net10-async", NET), ("Go", "go", GO)]
    held = [("Java 21, synchronized", "java21-virtual-synchronized", SLOW), ("Java 27, synchronized", "java27-virtual-synchronized", JAVA)]
    chart(f"{IMG}/posts/performance/java-virtual-threads-wrk-output.webp",
          "One 100 ms downstream call per request, 1,000 connections", "Median of 9 rounds on a busy Apple M2 Pro. The ceiling is 10,000 requests per second.",
          [("Requests per second, higher is better", [(n, q[k], c) for n, k, c in names], ""),
           ("The same, virtual threads holding a lock across the call", [(n, q[k], c) for n, k, c in held], ""),
           ("p99 latency, lower is better", [(n, p99[k], c) for n, k, c in names], " ms")], share_scale=True)


if __name__ == "__main__":
    if (DATA / "echo.jsonl").exists():
        go_vs_dotnet()
    if (DATA / "wait.jsonl").exists():
        java_vs_dotnet()
