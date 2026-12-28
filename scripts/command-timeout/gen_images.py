#!/usr/bin/env python3
"""Draw the post's images from the recorded data.

    python3 scripts/command-timeout/gen_images.py            # writes into assets/img/
    python3 scripts/command-timeout/gen_images.py --png DIR  # PNG copies, to look at

Uses the libgd canvas of scripts/agent-job-queue/gen_images.py: nothing to pip install.
"""
import argparse
import importlib.util
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DATA = os.path.join(ROOT, "scripts/data/command-timeout")
SLUG = "command-timeout-leftover-processes-coding-agents-measured"
spec = importlib.util.spec_from_file_location("canvas", os.path.join(HERE, "../agent-job-queue/gen_images.py"))
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
Canvas, TEXT, MUTED, BLUE, RED, ORANGE, GREEN, BORDER = g.Canvas, g.TEXT, g.MUTED, g.BLUE, g.RED, g.ORANGE, g.GREEN, g.BORDER

LIMITERS = [("python-run", "subprocess.run", "Python"), ("node-exec", "exec, timeout", "Node.js"), ("coreutils", "timeout -k", "coreutils"),
            ("killpg", "own group", "+ killpg"), ("leash", "leash.py", "subreaper"), ("systemd", "systemd-run", "cgroup")]
COMMANDS = [("child", "the shell's child process"), ("background", "a helper started with &"), ("ignores-term", "a helper that ignores SIGTERM"),
            ("setsid", "a helper in its own session"), ("tmux", "a tmux server"), ("tmux-ignores-hup", "tmux, and SIGHUP is ignored"),
            ("finishes-early", "command ends, helper stays"), ("supervisor-killed", "the limiter itself is killed"),
            ("other-manager", "started through systemd")]


def cells(data):
    return {(s["limiter"], s["command"]): s for s in data["summary"]}


def header(data):
    get = cells(data)
    c = Canvas(1600, 840)
    c.rect(0, 0, 1600, 8, BLUE)
    c.text(80, 118, "AI-NATIVE SDLC, HANDS-ON", 28, BLUE, bold=True)
    c.text(80, 204, "A command timeout that", 66, bold=True)
    c.text(80, 284, "leaves nothing running", 66, bold=True)
    c.text(80, 350, f"Situations, out of {len(COMMANDS)}, in which a process outlived its time limit", 28, MUTED)
    for i, (key, a, b) in enumerate(LIMITERS):
        y = 392 + i * 70
        n = sum(get[key, k]["leaked"] > 0 for k, _ in COMMANDS)
        c.text(80, y + 38, {"killpg": f"{a} {b}", "node-exec": "Node.js exec"}.get(key, a), 30)
        for j in range(len(COMMANDS)):
            c.box(480 + j * 106, y, 96, 52, (RED if n > 2 else ORANGE) if j < n else 0x21262D, 6)
        c.text(1500, y + 40, str(n), 38, RED if n > 2 else ORANGE, bold=True, anchor="m")
    return c


def matrix(data):
    get = cells(data)
    c = Canvas(1500, 980)
    n = data["summary"][0]["trials"]
    c.text(60, 62, "What is still running after the time limit?", 32, bold=True)
    c.text(60, 102, f"Runs that left a process behind, out of {n} per cell. Limit {data['limit_s']:g} s; helpers live {30} s.", 21, MUTED)
    x0, w = 470, 162
    for j, (_, a, b) in enumerate(LIMITERS):
        c.text(x0 + j * w + w / 2, 158, a, 18, bold=True, anchor="m")
        c.text(x0 + j * w + w / 2, 184, b, 18, MUTED, anchor="m")
    for i, (k, label) in enumerate(COMMANDS):
        y = 206 + i * 82
        c.text(60, y + 44, label, 23)
        for j, (lim, _, _) in enumerate(LIMITERS):
            v = get[lim, k]["leaked"]
            c.panel(x0 + j * w + 5, y, w - 10, 70, 0x3A1A1D if v else 0x12291A)
            c.text(x0 + j * w + w / 2, y + 46, f"{v} of {n}" if v else "0", 25, RED if v else GREEN, bold=True, anchor="m")
    return c


def rings():
    """Nested boundaries: what each kind of limiter can reach."""
    c = Canvas(1500, 900)
    c.text(60, 62, "Four boundaries around one command", 32, bold=True)
    c.text(60, 102, "A limiter ends what is inside its boundary. Everything further out keeps running.", 21, MUTED)
    for x, y, w, h, col, name, who in (
            (60, 136, 1130, 720, GREEN, "Control group", "systemd-run: holds even if the limiter is killed"),
            (100, 228, 1050, 588, BLUE, "Process tree under a subreaper", "leash.py"),
            (140, 320, 640, 456, ORANGE, "Process group", "timeout, killpg"),
            (180, 412, 560, 170, RED, "One process", "subprocess.run, exec")):
        c.box(x, y, w, h, col, 8)
        c.box(x + 2, y + 2, w - 4, h - 4, 0x0D1117, 7)
        tw = c.text(x + 24, y + 42, name, 24, col, bold=True)
        c.text(x + 24 + tw + 18, y + 42, who, 19, MUTED)

    def proc(x, y, w, cmd, note):
        c.panel(x, y, w, 84)
        c.text(x + 18, y + 35, cmd, 20, mono=True)
        c.text(x + 18, y + 65, note, 18, MUTED)
    proc(204, 476, 512, 'sh -c "npm start & npm test"', "the process the limiter started")
    proc(204, 608, 246, "npm test", "its child")
    proc(470, 608, 246, "npm start &", "background helper")
    proc(810, 330, 310, "tmux: server", "a daemon")
    proc(810, 440, 310, "ssh-agent", "a daemon")
    proc(810, 550, 310, "setsid ...", "a session of its own")
    proc(1216, 330, 264, "systemd-run ...", "started by systemd")
    c.text(1216, 460, "Not inside any of", 20, MUTED)
    c.text(1216, 488, "them: another", 20, MUTED)
    c.text(1216, 516, "service started it.", 20, MUTED)
    return c


def terminal(lines):
    c = Canvas(1500, 90 + 34 * len(lines) + 16)
    c.panel(20, 16, 1460, c.h - 32)
    for i, col in enumerate((RED, ORANGE, GREEN)):
        c.box(44 + i * 26, 34, 14, 14, col, 7)
    c.text(750, 48, "sh scripts/command-timeout/demo.sh", 19, MUTED, mono=True, anchor="m")
    for i, line in enumerate(lines):
        color = BLUE if line.startswith("$") else RED if "still answers" in line or "in use" in line else GREEN if line.endswith("free") else TEXT
        if line:
            c.text(48, 96 + i * 34, line, 22, color, mono=True)
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--png", help="write PNG copies into this directory instead of the WebP files")
    o = ap.parse_args()
    with open(os.path.join(DATA, "matrix.json")) as f:
        data = json.load(f)
    with open(os.path.join(DATA, "demo.txt")) as f:
        demo = f.read().rstrip("\n").split("\n")
    for sub, canvas in (("", header(data)), ("matrix", matrix(data)), ("boundaries", rings()), ("demo", terminal(demo))):
        path = os.path.join(ROOT, "assets/img", "posts" if sub else "headers", "ai", SLUG + ("-" + sub if sub else "") + ".webp")
        canvas.save(path, os.path.join(o.png, (sub or "header") + ".png") if o.png else None)


if __name__ == "__main__":
    main()
