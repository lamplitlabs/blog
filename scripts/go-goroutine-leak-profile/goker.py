#!/usr/bin/env python3
"""Run the real leak bugs that ship with the Go source tree, many times each.

Go's own test for the goroutineleak profile uses GoKer, reproductions of bugs
from Kubernetes, Docker, etcd, gRPC, CockroachDB and others. This copies them
out of GOROOT, adds a second look 300 ms after the first, and counts per process:

  first   the profile the program takes itself reported a leak
  second  the profile taken 300 ms later reported a leak
  blocked at the second look, how many goroutines were still there but not
          reported (the main goroutine is left out)

Cockroach584Padded is Cockroach584 with 8 bytes added to its struct, which takes
its mutex out of the shared 16-byte blocks. It is not counted as a bug.

    python3 goker.py [runs per bug, default 50] > ../data/go-goroutine-leak-profile/goker.json
"""
import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

RUNS = int(sys.argv[1]) if len(sys.argv) > 1 else 50
MARK = "=== second look ==="
SECOND = f"""
	f()
	time.Sleep(300 * time.Millisecond)
	os.Stdout.WriteString("\\n\\n{MARK}\\n")
	pprof.Lookup("goroutineleak").WriteTo(os.Stdout, 2)
}}
"""


def goroutines(text):
    heads = re.findall(r"^goroutine (\d+)(?: gp=\S+ m=\S+(?: mp=\S+)?)? \[([^\]]+)\]:", text, re.M)
    leaked = [why for _, why in heads if "(leaked)" in why]
    other = [why for gid, why in heads if "(leaked)" not in why and gid != "1"]
    return leaked, other


def run(exe, name):
    try:
        p = subprocess.run([exe, name], capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        return {"error": "timeout"}
    if p.returncode or MARK not in p.stdout:
        return {"error": (p.stderr or "no second look")[:200]}
    first, second = p.stdout.split(MARK)
    leaked, other = goroutines(second)
    return {"first": len(goroutines(first)[0]), "second": len(leaked), "other": other, "leaked": len(leaked)}


def main():
    goroot = subprocess.check_output(["go", "env", "GOROOT"], text=True).strip()
    src = os.path.join(goroot, "src/runtime/testdata/testgoroutineleakprofile/goker")
    with tempfile.TemporaryDirectory() as tmp:
        work = os.path.join(tmp, "goker")
        shutil.copytree(src, work)
        path = os.path.join(work, "main.go")
        main_go = open(path).read()
        assert main_go.rstrip().endswith("f()\n}")
        main_go = main_go.rstrip()[: -len("f()\n}")] + SECOND.lstrip()
        main_go = main_go.replace('import "os"', 'import (\n\t"os"\n\t"runtime/pprof"\n\t"time"\n)')
        open(path, "w").write(main_go)
        bug = open(os.path.join(work, "cockroach584.go")).read()
        padded = bug.replace("closed bool\n", "closed bool\n\t_ [8]byte\n", 1)
        padded = padded.replace("cockroach584", "cockroach584padded").replace("Cockroach584", "Cockroach584Padded")
        assert "[8]byte" in padded
        open(os.path.join(work, "cockroach584padded.go"), "w").write(padded)
        open(os.path.join(work, "go.mod"), "w").write("module goker\n\ngo 1.27\n")
        exe = os.path.join(tmp, "goker.bin")
        subprocess.run(["go", "build", "-o", exe, "."], cwd=work, check=True)
        names = sorted(set(re.findall(r'register\("(\w+)"', "".join(
            open(os.path.join(work, f)).read() for f in os.listdir(work) if f.endswith(".go")))))
        rows = []
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            for name in names:
                res = list(pool.map(lambda _: run(exe, name), range(RUNS)))
                ok = [r for r in res if "error" not in r]
                why = {}
                for r in ok:
                    for w in r["other"]:
                        why[w] = why.get(w, 0) + 1
                rows.append({
                    "bug": name, "runs": RUNS, "errors": [r["error"] for r in res if "error" in r],
                    "first": sum(r["first"] > 0 for r in ok), "second": sum(r["second"] > 0 for r in ok),
                    "only_unreported": sum(r["second"] == 0 and bool(r["other"]) for r in ok),
                    "clean": sum(r["second"] == 0 and not r["other"] for r in ok),
                    "goroutines_reported": sum(r["leaked"] for r in ok), "unreported_states": why})
                print(name, rows[-1]["first"], rows[-1]["second"], rows[-1]["only_unreported"],
                      rows[-1]["clean"], len(rows[-1]["errors"]), why, file=sys.stderr, flush=True)
    version = subprocess.check_output(["go", "version"], text=True).strip()
    json.dump({"go": version, "runs": RUNS, "bugs": rows}, sys.stdout, indent=1)
    print()


main()
