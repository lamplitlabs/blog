#!/usr/bin/env python3
"""Build the webp images for the "Rust stdout is line-buffered" post.

Usage: python3 scripts/rust-buffered-io/gen_images.py <work-dir>

Reads scripts/data/rust-buffered-io-m2pro.json (summarise.py) for the charts
and, from <work-dir> (measure.sh + profile.sh), the raw write-calls.tsv and
exit.txt lines for the terminal panels plus the flame-graph screenshots in
shots/ (chrome-headless-shell --screenshot of println.svg and bufwriter.svg).
Terminal panels print captured lines as they are; nothing is typed in by
hand. Screenshots are pasted 1:1, not resized.
"""
import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont

WORK = sys.argv[1] if len(sys.argv) > 1 else "iobench-work"
DATA = "scripts/data/rust-buffered-io-m2pro.json"
OUT_POSTS = "assets/img/posts/performance"
OUT_HEADER = "assets/img/headers/performance"
SLUG = "rust-stdout-line-buffered-bufwriter"

F_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
F_REG = "/System/Library/Fonts/Supplemental/Arial.ttf"
F_MONO = "/System/Library/Fonts/Menlo.ttc"

BG = (13, 17, 23)
PANEL = (22, 27, 34)
BORDER = (48, 54, 61)
GRID = (33, 38, 45)
FG = (230, 237, 243)
MUTED = (139, 148, 158)
BLUE = (88, 166, 255)
GREEN = (63, 185, 80)
ORANGE = (240, 136, 62)
RED = (248, 81, 73)
PURPLE = (188, 140, 255)
RUST = (222, 165, 132)

D = json.load(open(DATA))
SINK_NAME = {"file": "file on disk", "pipe": "pipe (| cat)", "pty": "terminal (pty)"}
COL = {"println": RED, "lock": ORANGE, "eprintln": PURPLE, "bufwriter": GREEN, "bufwriter_64k": GREEN,
       "bufwriter_format": BLUE, "bufwriter_fd1": GREEN, "cprintf": MUTED}
LABEL = {
    "println": "println!(...)",
    "eprintln": "eprintln!(...)",
    "lock": "stdout().lock() + writeln!",
    "bufwriter": "BufWriter (8 KiB) + writeln!",
    "bufwriter_64k": "BufWriter 64 KiB + writeln!",
    "bufwriter_format": "BufWriter + format!() per line",
    "bufwriter_fd1": "BufWriter on raw fd 1",
    "cprintf": "C printf (reference)",
}


def font(path, size):
    return ImageFont.truetype(path, size)


def save(img, name, quality=85, header=False):
    path = os.path.join(OUT_HEADER if header else OUT_POSTS, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    img.convert("RGB").save(path, "WEBP", quality=quality, method=6)
    print("wrote", path, img.size, os.path.getsize(path), "bytes")


def w(sink, v):
    return next(c for c in D["writes"] if c["sink"] == sink and c["variant"] == v)


def r(v, inp="in.log"):
    return next(c for c in D["reads"] if c["variant"] == v and c["input"] == inp)


def calls(sink, v):
    return next(c for c in D["write_calls"] if c["sink"] == sink and c["variant"] == v)


def host():
    e = D["env"]
    return f'{e["cpu"]}, {e["os"]}, {e["rustc"].split(" (")[0]}, --release'


def frame(W, H):
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((12, 12, W - 12, H - 12), radius=12, fill=PANEL, outline=BORDER, width=2)
    return img, d


def terminal(lines, name, width=1500, title="zsh", colour=None, size=19):
    mono = font(F_MONO, size)
    line_h = int(size * 1.45)
    top = 56
    height = top + 24 + line_h * len(lines) + 24
    img, d = frame(width, height)
    for i, c in enumerate((RED, ORANGE, GREEN)):
        d.ellipse((34 + i * 26, 30, 48 + i * 26, 44), fill=c)
    tw = d.textlength(title, font=font(F_REG, 18))
    d.text((width / 2 - tw / 2, 26), title, font=font(F_REG, 18), fill=MUTED)
    y = top + 16
    for ln in lines:
        d.text((36, y), ln, font=mono, fill=colour(ln) if colour else FG)
        y += line_h
    save(img, name)


def header():
    W, H = 1600, 840  # 40:21, the theme's .preview-img aspect ratio, so nothing is cropped
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    for x in range(0, W, 40):
        d.line((x, 0, x, H), fill=(20, 25, 32), width=1)
    for y in range(0, H, 40):
        d.line((0, y, W, y), fill=(20, 25, 32), width=1)
    d.text((80, 64), "println!(\"{}\", line)   vs   BufWriter::new(stdout().lock())", font=font(F_MONO, 30), fill=RUST)
    d.text((80, 114), "Rust stdout is line-buffered:", font=font(F_BOLD, 70), fill=FG)
    d.text((80, 196), "one write(2) per println!, measured", font=font(F_BOLD, 70), fill=FG)
    lines = D["writes"][0]["lines"]
    bars = [
        ("println!, file on disk", w("file", "println"), RED),
        ("BufWriter, file on disk", w("file", "bufwriter"), GREEN),
        ("println!, pipe", w("pipe", "println"), ORANGE),
        ("BufWriter, pipe", w("pipe", "bufwriter"), GREEN),
    ]
    mx = max(b[1]["ns_per_line"]["median"] for b in bars)
    y = 330
    for label, c, col in bars:
        ns = c["ns_per_line"]["median"]
        d.text((80, y + 6), label, font=font(F_REG, 30), fill=FG)
        bw = max(6, 720 * ns / mx)
        d.rounded_rectangle((520, y, 520 + bw, y + 46), radius=6, fill=col)
        d.text((520 + bw + 16, y + 7), f"{ns:,.0f} ns/line", font=font(F_BOLD, 30), fill=FG)
        y += 74
    f = w("file", "println")["ns_per_line"]["median"] / w("file", "bufwriter")["ns_per_line"]["median"]
    d.text((80, y + 28), f"{f:.1f}x faster to a file: {calls('file', 'println')['writes']:,} write calls become "
           f"{calls('file', 'bufwriter')['writes']:,}", font=font(F_BOLD, 34), fill=GREEN)
    d.text((80, y + 84), f'{lines:,} log lines per run, {D["env"]["cpu"]}, '
           f'{D["env"]["rustc"].split(" (")[0]}, median of 5 runs', font=font(F_REG, 26), fill=MUTED)
    save(img, f"{SLUG}.webp", quality=90, header=True)


def write_chart():
    variants = ["println", "lock", "bufwriter", "bufwriter_64k", "bufwriter_format", "bufwriter_fd1", "cprintf"]
    sinks = ["file", "pipe", "pty"]
    W = 1500
    row_h, pad_top = 38, 150
    H = pad_top + len(variants) * (len(sinks) * row_h + 26) + 120
    img, d = frame(W, H)
    d.text((40, 36), "Time per log line, by how the line is written and where stdout goes",
           font=font(F_BOLD, 32), fill=FG)
    d.text((40, 84), f'{D["writes"][0]["lines"]:,} lines of ~70 bytes, median of 5 interleaved runs '
           f"(lower is better). eprintln! is off the scale: see the table in the post.",
           font=font(F_REG, 22), fill=MUTED)
    mx = max(w(s, v)["ns_per_line"]["median"] for s in sinks for v in variants)
    x0, bwmax = 660, 680
    y = pad_top
    sink_col = {"file": BLUE, "pipe": GREEN, "pty": ORANGE}
    for v in variants:
        d.text((40, y + row_h), LABEL[v], font=font(F_BOLD, 24), fill=FG)
        for s in sinks:
            ns = w(s, v)["ns_per_line"]["median"]
            bw = max(4, bwmax * ns / mx)
            d.text((x0 - 160, y + 6), SINK_NAME[s], font=font(F_REG, 19), fill=MUTED)
            d.rounded_rectangle((x0, y + 4, x0 + bw, y + row_h - 6), radius=4, fill=sink_col[s])
            d.text((x0 + bw + 10, y + 6), f"{ns:,.0f} ns", font=font(F_BOLD, 21), fill=FG)
            y += row_h
        y += 26
        d.line((40, y - 13, W - 40, y - 13), fill=GRID, width=1)
    d.text((40, y + 20), host() + "; ns/line from the in-process clock, write loop and final flush",
           font=font(F_REG, 22), fill=MUTED)
    save(img, f"{SLUG}-write-chart.webp")


def write_calls_panel():
    rows = [ln.rstrip("\n").split("\t") for ln in open(os.path.join(WORK, "write-calls.tsv"))]
    head, body = rows[0], [x for x in rows[1:] if x[0] == "file"]
    fmt = "{:<6} {:<18} {:>9} {:>10} {:>12}"
    lines = ["$ DYLD_INSERT_LIBRARIES=./syscount.dylib ./iobench write <variant> 1000000 > out.log   # one run each",
             "$ column -t write-calls.tsv | grep -E '^(sink|file)'",
             fmt.format(*head)]
    lines += [fmt.format(*x) for x in body]

    def colour(ln):
        if ln.startswith("$"):
            return BLUE
        if " println " in ln or " lock " in ln or " eprintln " in ln:
            return RED
        if " bufwriter_exit " in ln:
            return ORANGE
        if ln.startswith("file"):
            return GREEN
        return MUTED

    terminal(lines, f"{SLUG}-write-calls.webp", width=1500, title="syscount.dylib: write(2) calls per million lines",
             colour=colour)


def exit_panel():
    txt = open(os.path.join(WORK, "exit.txt")).read().rstrip("\n").splitlines()
    lines = ["$ ./iobench write bufwriter_exit 1000000 > exit.out   # BufWriter, then std::process::exit(0)",
             "$ cat exit.txt"] + txt

    def colour(ln):
        if ln.startswith("$"):
            return BLUE
        if ln.startswith("written") or ln.startswith("req=0999994"):
            return RED
        if ln.startswith("---"):
            return MUTED
        return FG

    terminal(lines, f"{SLUG}-exit-lost-lines.webp", width=1300, title="exit() skips Drop: the last buffer never reaches the file",
             colour=colour)


def read_chart():
    variants = [("lines", ".lines(): new String per line"), ("read_line", "read_line() into one String"),
                ("read_until", "read_until(b'\\n') into one Vec<u8>"), ("read_to_string", "read_to_string() once, then .lines()"),
                ("file_bytes_buf", "BufReader<File>.bytes()")]
    raw = r("file_bytes_raw", "in-20k.log")
    W = 1500
    H = 150 + len(variants) * 66 + 200
    img, d = frame(W, H)
    d.text((40, 36), "Reading the same 1,000,000-line log (70.5 MB) from stdin: time per line",
           font=font(F_BOLD, 32), fill=FG)
    d.text((40, 84), "Sum of tokens_out=N over every line; all variants print the same checksum. Median of 5 runs.",
           font=font(F_REG, 22), fill=MUTED)
    al = {a["variant"]: a for a in D["allocs"] if a["mode"] == "read"}
    mx = max(r(v)["ns_per_line"]["median"] for v, _ in variants)
    y = 150
    for v, lab in variants:
        c = r(v)
        ns = c["ns_per_line"]["median"]
        d.text((40, y + 8), lab, font=font(F_REG, 24), fill=FG)
        bw = max(4, 560 * ns / mx)
        col = RED if v == "lines" else (ORANGE if v == "file_bytes_buf" else GREEN)
        d.rounded_rectangle((520, y, 520 + bw, y + 44), radius=5, fill=col)
        d.text((520 + bw + 12, y + 8), f"{ns:.1f} ns", font=font(F_BOLD, 24), fill=FG)
        d.text((1250, y + 8), f'{al[v]["allocs_per_line"]:.2f} allocs/line', font=font(F_REG, 22), fill=MUTED)
        y += 66
    y += 16
    rc = next(c for c in D["read_calls"] if c["variant"] == "file_bytes_raw")
    d.text((40, y), f'File.bytes() with no BufReader: {raw["ns_per_line"]["median"]:,.0f} ns per line '
           f'({raw["ns_per_line"]["median"] / r("file_bytes_buf", "in-20k.log")["ns_per_line"]["median"]:.0f}x the buffered one), '
           f'{rc["reads"]:,} read(2) calls for {rc["read_bytes"]:,} bytes',
           font=font(F_BOLD, 24), fill=RED)
    d.text((40, y + 40), "(measured on the first 20,000 lines only: the full file would take 70.5 million read calls)",
           font=font(F_REG, 22), fill=MUTED)
    d.text((40, y + 100), host(), font=font(F_REG, 22), fill=MUTED)
    save(img, f"{SLUG}-read-chart.webp")


def flames():
    a = Image.open(os.path.join(WORK, "shots", "println.png")).convert("RGB")
    b = Image.open(os.path.join(WORK, "shots", "bufwriter.png")).convert("RGB")
    pad, lab = 24, 50
    W = max(a.width, b.width) + 2 * pad
    H = a.height + b.height + 2 * lab + 3 * pad
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    y = pad
    for im, t in ((a, "println! into a pipe: the wide 'write' frame on top is the write(2) system call, once per line"),
                  (b, "BufWriter into a pipe: formatting (core::fmt, float printing) is now most of the time")):
        d.text((pad, y + 10), t, font=font(F_BOLD, 24), fill=FG)
        y += lab
        img.paste(im, (pad, y))
        y += im.height + pad
    save(img, f"{SLUG}-flamegraphs.webp")


if __name__ == "__main__":
    header()
    write_chart()
    write_calls_panel()
    exit_panel()
    read_chart()
    flames()
