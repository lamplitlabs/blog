#!/usr/bin/env python3
"""Two questions about the leakgate test gate.

1. How often does it catch the bug in quote/, and does it stay quiet once the
   channel has room for one value? 100 runs of the test binary each.
2. What does it say about the 24 recorded coding-agent patches in
   ../agent-pr-merge-queue (12 tickets, two rule files)? One run each, plus the
   base tree, with the gate added as a TestMain.

    python3 gate_runs.py > ../data/go-goroutine-leak-profile/gate.json
"""
import glob
import json
import os
import shutil
import subprocess
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SVC = os.path.join(HERE, "../ai-review-gates/svc")
QUEUE = os.path.join(HERE, "../agent-pr-merge-queue")
MAIN = """package quota

import (
	"testing"

	"example.com/quota/leakgate"
)

func TestMain(m *testing.M) { leakgate.Main(m) }
"""


def verdict(p):
    if "leakgate:" in p.stdout:
        return "leak"
    return "pass" if p.returncode == 0 else "test failure"


def count(items):
    return {k: items.count(k) for k in sorted(set(items))}


def repeat(tmp, name, fix):
    work = os.path.join(tmp, name)
    shutil.copytree(HERE, work)
    if fix:
        path = os.path.join(work, "quote/quote.go")
        code = open(path).read()
        assert code.count("make(chan answer)") == 1
        open(path, "w").write(code.replace("make(chan answer)", "make(chan answer, 1)"))
    exe = os.path.join(tmp, name + ".test")
    subprocess.run(["go", "test", "-c", "-o", exe, "./quote"], cwd=work, check=True)
    return count([verdict(subprocess.run([exe], capture_output=True, text=True)) for _ in range(100)])


def patched(tmp, patch):
    work = tempfile.mkdtemp(dir=tmp)
    shutil.copytree(SVC, work, dirs_exist_ok=True)
    if patch:
        subprocess.run(["git", "init", "-q"], cwd=work, check=True)
        subprocess.run(["git", "apply", patch], cwd=work, check=True)
    shutil.copytree(os.path.join(HERE, "leakgate"), os.path.join(work, "leakgate"))
    open(os.path.join(work, "leakgate_main_test.go"), "w").write(MAIN)
    p = subprocess.run(["go", "test", "-count=1", "."], cwd=work, capture_output=True, text=True)
    starts = "go func" in "".join(l for l in open(patch) if l.startswith("+")) if patch else False
    return {"patch": os.path.relpath(patch, QUEUE) if patch else "base", "starts_goroutines": starts,
            "verdict": verdict(p), "output": "" if p.returncode == 0 else (p.stdout + p.stderr)[:400]}


with tempfile.TemporaryDirectory() as tmp:
    out = {"go": subprocess.check_output(["go", "version"], text=True).strip(),
           "quote_with_bug": repeat(tmp, "bug", False), "quote_fixed": repeat(tmp, "fixed", True)}
    patches = sorted(glob.glob(QUEUE + "/patches/*.patch") + glob.glob(QUEUE + "/patches-split/*.patch"))
    out["agent_patches"] = [patched(tmp, p) for p in [None] + [os.path.abspath(x) for x in patches]]
print(json.dumps(out, indent=1))
