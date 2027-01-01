#!/usr/bin/env python3
"""Eight writers, one file: whose edits survive?

Each writer process makes 25 edits to one shared file. An edit reads the file,
waits 0-20 ms (the model thinking), and adds one line to the writer's own
section. At the end we count how many of the 200 lines are in the file.

    python3 race.py [rounds] > race.json
"""
import json
import multiprocessing as mp
import os
import pathlib
import random
import sys
import tempfile
import time

WRITERS, EDITS = 8, 25


def start_text():
    filler = "".join(f"    # line {i}\n" for i in range(6))
    return "".join(f"[writer {w}]\n{filler}" for w in range(WRITERS)).encode()


def add_line(text, w, n):
    head = f"[writer {w}]\n".encode()
    return text.replace(head, head + f"edit {w}-{n}\n".encode(), 1)


def work(mode, path, w, seed, queue):
    import safe_edit
    rng, tries, outcomes = random.Random(seed * 100 + w), 0, {}
    for n in range(EDITS):
        while True:
            tries += 1
            think = rng.random() * 0.02
            if mode == "whole_file":              # read, think, write it all back
                text = path.read_bytes()
                time.sleep(think)
                safe_edit.put(path, add_line(text, w, n))
                result = "saved"
            elif mode == "search_replace":        # think, then read-match-write at once
                path.read_bytes()
                time.sleep(think)
                safe_edit.put(path, add_line(path.read_bytes(), w, n))
                result = "saved"
            elif mode == "check_no_lock":         # compare the hash, but take no lock
                v = safe_edit.read(path)
                time.sleep(think)
                if path.read_bytes() != v.text:
                    result = "again"
                else:
                    safe_edit.put(path, add_line(v.text, w, n))
                    result = "saved"
            else:                                 # safe_edit as published
                v = safe_edit.read(path)
                time.sleep(think)
                try:
                    result = safe_edit.write(path, add_line(v.text, w, n), v.version)
                except safe_edit.Conflict:
                    result = "again"
            outcomes[result] = outcomes.get(result, 0) + 1
            if result != "again":
                break
    queue.put((tries, outcomes))


def run(mode, seed):
    with tempfile.TemporaryDirectory() as d:
        os.environ["SAFE_EDIT_STORE"] = d + "/store"
        path = pathlib.Path(d, "shared.txt")
        path.write_bytes(start_text())
        queue = mp.Queue()
        begin = time.perf_counter()
        ps = [mp.Process(target=work, args=(mode, path, w, seed, queue)) for w in range(WRITERS)]
        [p.start() for p in ps]
        got = [queue.get() for _ in ps]
        [p.join() for p in ps]
        took = time.perf_counter() - begin
        lines = set(path.read_bytes().splitlines())
    kept = sum(f"edit {w}-{n}".encode() in lines for w in range(WRITERS) for n in range(EDITS))
    outcomes = {}
    for _, o in got:
        for k, v in o.items():
            outcomes[k] = outcomes.get(k, 0) + v
    return dict(mode=mode, seed=seed, edits=WRITERS * EDITS, kept=kept, tries=sum(t for t, _ in got),
                outcomes=outcomes, seconds=round(took, 2))


if __name__ == "__main__":
    rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    rows = []
    for mode in ("whole_file", "search_replace", "check_no_lock", "safe_edit"):
        for seed in range(rounds):
            rows.append(run(mode, seed))
            print(rows[-1], file=sys.stderr, flush=True)
    json.dump(rows, sys.stdout, indent=0)
