#!/usr/bin/env python3
"""Count the outcomes of replay.py: python3 summarise.py cases.tsv.gz [out.json]"""
import collections
import csv
import gzip
import json
import sys

METHODS = ["whole_file", "line_numbers", "search_min", "search_3", "git_apply", "merge_file"]


def table(rows):
    return {m: {k: sum(r[m] == k for r in rows) for k in ("same", "differs", "refused")} for m in METHODS}


def show(title, rows):
    print(f"\n{title}: {len(rows)} cases")
    if not rows:
        return
    for m, c in table(rows).items():
        print(f"  {m:13s} same {c['same']:5d} ({c['same'] / len(rows):6.1%})   differs {c['differs']:5d} "
              f"({c['differs'] / len(rows):6.1%})   refused {c['refused']:5d} ({c['refused'] / len(rows):6.1%})")


with gzip.open(sys.argv[1], "rt", newline="") as fh:
    rows = list(csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE))
for r in rows:
    r["moved"], r["twice"] = int(r["moved"]), r["twice"].split(",")
groups = collections.defaultdict(list)
for r in rows:
    groups[r["repo"]].append(r)
show("all", rows)
for name, part in groups.items():
    show(name, part)
clean = [r for r in rows if r["merge_file"] != "refused"]
clash = [r for r in rows if r["merge_file"] == "refused"]
show("git merges the file cleanly", clean)
show("git reports a conflict", clash)
BANDS = [(1, 5), (6, 20), (21, 100), (101, 10**9)]
bands = {f"{a}-{b}" if b < 10**9 else f"over {a - 1}": [r for r in rows if a <= r["moved"] <= b] for a, b in BANDS}
for name, part in bands.items():
    show(f"{name} lines changed since the read", part)
twice = {m: sum(m in r["twice"] for r in rows) for m in METHODS}
print("\nthe edit's new lines went in a second time:", twice)
if len(sys.argv) > 2:
    with open(sys.argv[2], "w") as fh:
        json.dump({"cases": len(rows), "all": table(rows), "repos": {k: dict(cases=len(v), **table(v)) for k, v in groups.items()},
                   "clean": dict(cases=len(clean), **table(clean)), "conflict": dict(cases=len(clash), **table(clash)),
                   "bands": {k: dict(cases=len(v), **table(v)) for k, v in bands.items()}, "twice": twice}, fh, indent=1)
