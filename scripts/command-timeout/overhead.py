#!/usr/bin/env python3
"""What does each wrapper add to a command that does nothing?  python3 overhead.py --out overhead.json"""
import argparse
import json
import os
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
WAYS = {
    "bare": ["true"],
    "coreutils": ["timeout", "-k", "1", "5", "true"],
    "python-imports": [sys.executable, "-c", "import ctypes, os, signal, subprocess, sys, time"],
    "leash": [sys.executable, f"{HERE}/leash.py", "5", "--", "true"],
    "systemd": ["systemd-run", "--user", "--wait", "--pipe", "--collect", "-q", "-p", "RuntimeMaxSec=5", "true"],
}
ap = argparse.ArgumentParser()
ap.add_argument("--out", required=True)
ap.add_argument("--runs", type=int, default=100)
a = ap.parse_args()
ms = {k: [] for k in WAYS}
for _ in range(a.runs):
    for k, argv in WAYS.items():
        t = time.perf_counter()
        subprocess.run(argv, check=True)
        ms[k].append(round((time.perf_counter() - t) * 1000, 2))
out = {k: {"median_ms": round(statistics.median(v), 1), "p95_ms": round(sorted(v)[int(len(v) * 0.95)], 1)} for k, v in ms.items()}
print(out)
with open(a.out, "w") as f:
    json.dump({"runs": a.runs, "summary": out, "ms": ms}, f)
