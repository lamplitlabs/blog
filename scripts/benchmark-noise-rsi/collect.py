#!/usr/bin/env python3
"""Collect timings of work.c for the benchmark-noise post (stdlib only).

    gcc -O2 -o /tmp/bn-work scripts/benchmark-noise-rsi/work.c
    python3 scripts/benchmark-noise-rsi/collect.py --bin /tmp/bn-work \
        --rounds 300 --condition quiet > quiet.csv
    python3 scripts/benchmark-noise-rsi/collect.py --bin /tmp/bn-work \
        --rounds 150 --condition busy --spinners 2 > busy.csv

Every round runs five arms once each, in a fresh random order:
  A and A2  scale 1000 (the same binary and input twice: an A/A pair)
  F1        scale  990 (1% less work)
  F3        scale  970 (3% less work)
  S3        scale 1030 (3% more work)
Each run is a fresh process, as an automated check would start one.
"busy" starts N spinner processes (a tight loop each) for the whole
collection, a stand-in for other agents' jobs on the same machine.
One CSV row per run: condition,round,seq,arm,scale,ns,cpu_ns,load1 (checksums are
checked per scale and the run stops if one changes).
"""
import argparse
import os
import random
import subprocess
import sys

ARMS = [("A", 1000), ("A2", 1000), ("F1", 990), ("F3", 970), ("S3", 1030)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bin", required=True)
    ap.add_argument("--rounds", type=int, default=300)
    ap.add_argument("--condition", default="quiet")
    ap.add_argument("--spinners", type=int, default=0)
    ap.add_argument("--seed", type=int, default=20261225)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    spin = [subprocess.Popen([sys.executable, "-c", "while True: pass"])
            for _ in range(a.spinners)]
    checks = {}
    seq = 0
    print("condition,round,seq,arm,scale,ns,cpu_ns,load1", flush=True)
    try:
        for r in range(a.rounds):
            order = ARMS[:]
            rng.shuffle(order)
            for arm, scale in order:
                out = subprocess.run([a.bin, str(scale)], capture_output=True,
                                     text=True, check=True).stdout.split()
                ns, chk, cpu = int(out[0]), out[1], int(out[2])
                if checks.setdefault(scale, chk) != chk:
                    sys.exit("checksum changed for scale %d" % scale)
                print("%s,%d,%d,%s,%d,%d,%d,%.2f" % (a.condition, r, seq, arm, scale,
                                                     ns, cpu, os.getloadavg()[0]),
                      flush=True)
                seq += 1
    finally:
        for p in spin:
            p.kill()
            p.wait()


if __name__ == "__main__":
    main()
