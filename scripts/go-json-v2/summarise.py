#!/usr/bin/env python3
"""Fold one run.sh work dir into scripts/data/go-json-v2.json.

    python3 scripts/go-json-v2/summarise.py <work-dir>

Behaviour: for each of the probe's payloads, the legacy v1 result, whether the
v1 API on the v2 engine and v2+DefaultOptionsV1 match it, the plain v2 result,
whether v2 plus only the documented option gives the legacy result back, and
which single v1 option, when dropped from DefaultOptionsV1, changes it.
Speed: the median over rounds of ns/op, B/op and allocs/op for every
benchmark and build, and ratios against the legacy v1 code.
"""
import json
import os
import re
import statistics
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
OUT = os.path.join(ROOT, "scripts", "data", "go-json-v2.json")


def jsonl(path):
    with open(path) as f:
        return [json.loads(l) for l in f if l.strip()]


def behaviour(work):
    rows = jsonl(os.path.join(work, "probe-legacy.jsonl")) + jsonl(os.path.join(work, "probe-new.jsonl"))
    by = {(r["mode"], r["case"]): r for r in rows}
    cases = [r for r in rows if r["mode"] == "legacy"]
    drops = sorted({r["mode"][5:] for r in rows if r["mode"].startswith("drop:")})
    out = []
    for c in cases:
        name = c["case"]
        legacy = c["result"]
        res = lambda m: by[(m, name)]["result"]
        out.append({
            "case": name,
            "difference": c["diff"],
            "option": c["option"],
            "legacy_v1": legacy,
            "v1_on_v2_same": res("v1") == legacy,
            "v2_default_options_v1_same": res("v2+DefaultOptionsV1") == legacy,
            "v2": res("v2"),
            "v2_differs": res("v2") != legacy,
            "v2_is_error": " ERR " in (" " + res("v2")),
            "v2_plus_option": res("v2+opt"),
            "v2_plus_option_restores": res("v2+opt") == legacy,
            "v2_plus_case_insensitive_only": res("v2+MatchCaseInsensitiveNames"),
            "dropping_changes_it": [d for d in drops if res("drop:" + d) != res("v1")],
        })
    errs = []
    legacy_err = {r["case"]: r["result"] for r in rows if r["mode"] == "legacy-errors"}
    for r in rows:
        if r["mode"] == "v1-errors":
            errs.append({"input": r["case"], "legacy": legacy_err[r["case"]], "v1_on_v2": r["result"],
                         "same": legacy_err[r["case"]] == r["result"]})
    drop_counts = {d: sum(1 for b in out if d in b["dropping_changes_it"]) for d in drops}
    return out, errs, drop_counts


LINE = re.compile(r"^(legacy|new):Benchmark(\w+)/(\S+)-\d+\s+\d+\s+([\d.]+) ns/op(?:\s+[\d.]+ MB/s)?\s+(\d+) B/op\s+(\d+) allocs/op")


def speed(work):
    acc = defaultdict(lambda: {"ns": [], "bytes": [], "allocs": []})
    with open(os.path.join(work, "bench.txt")) as f:
        for line in f:
            m = LINE.match(line)
            if not m:
                continue
            build, bench, sub, ns, b, a = m.groups()
            api = "v2" if bench.startswith("V2") else "v1"
            op = bench[2:]  # Unmarshal, Marshal, Decoder
            key = (build + "-" + api, op, sub)
            acc[key]["ns"].append(float(ns))
            acc[key]["bytes"].append(int(b))
            acc[key]["allocs"].append(int(a))
    rows = []
    for (build, op, sub), v in sorted(acc.items()):
        corpus, kind = sub.rsplit("/", 1)
        rows.append({"build": build, "op": op, "corpus": corpus, "target": kind, "n": len(v["ns"]),
                     "ns_median": statistics.median(v["ns"]),
                     "ns_min": min(v["ns"]), "ns_max": max(v["ns"]),
                     "bytes_median": statistics.median(v["bytes"]),
                     "allocs_median": statistics.median(v["allocs"])})
    idx = {(r["build"], r["op"], r["corpus"], r["target"]): r for r in rows}
    ratios = []
    for r in rows:
        if r["build"] != "legacy-v1":
            continue
        k = (r["op"], r["corpus"], r["target"])
        new1 = idx.get(("new-v1",) + k)
        new2 = idx.get(("new-v2",) + k)
        ratios.append({"op": r["op"], "corpus": r["corpus"], "target": r["target"],
                       "legacy_ns": r["ns_median"],
                       "v1_on_v2_speedup": r["ns_median"] / new1["ns_median"] if new1 else None,
                       "v2_api_speedup": r["ns_median"] / new2["ns_median"] if new2 else None,
                       "legacy_allocs": r["allocs_median"],
                       "v1_on_v2_allocs": new1["allocs_median"] if new1 else None,
                       "legacy_bytes": r["bytes_median"],
                       "v1_on_v2_bytes": new1["bytes_median"] if new1 else None})
    geo = {}
    for op in sorted({x["op"] for x in ratios}):
        for tgt in sorted({x["target"] for x in ratios if x["op"] == op}):
            sel = [x for x in ratios if x["op"] == op and x["target"] == tgt]
            for col in ("v1_on_v2_speedup", "v2_api_speedup"):
                vals = [x[col] for x in sel if x[col]]
                if vals:
                    geo[f"{op}/{tgt}/{col}"] = statistics.geometric_mean(vals)
    return rows, ratios, geo


OPT = re.compile(r"^BenchmarkOptionCost/(\w+)/(\w+)/drop=(.+?)-\d+\s+\d+\s+([\d.]+) ns/op")


def optcost(work):
    """Median ns/op per corpus/op/dropped option, and the speed against the
    mean of the two full-DefaultOptionsV1 controls."""
    p = os.path.join(work, "optcost.txt")
    if not os.path.exists(p):
        return None
    acc = defaultdict(list)
    with open(p) as f:
        for line in f:
            m = OPT.match(line.strip())
            if m:
                c, op, drop, ns = m.groups()
                acc[(c, op, drop)].append(float(ns))
    med = {k: statistics.median(v) for k, v in acc.items()}
    out = []
    for (c, op, drop), ns in sorted(med.items()):
        base = statistics.mean([med[(c, op, "none")], med[(c, op, "none-again")]])
        out.append({"corpus": c, "op": op, "dropped": drop, "ns_median": ns, "speed_vs_full_v1": base / ns,
                    "n": len(acc[(c, op, drop)])})
    return out


def main():
    work = sys.argv[1]
    beh, errs, drops = behaviour(work)
    rows, ratios, geo = speed(work)
    sizes = {}
    with open(os.path.join(work, "sizes.txt")) as f:
        for line in f:
            n, name = line.split()
            sizes[name] = int(n)
    corpus_bytes = {os.path.basename(p)[:-5]: os.path.getsize(os.path.join(work, "corpus", p))
                    for p in os.listdir(os.path.join(work, "corpus"))}
    with open(os.path.join(work, "go-version.txt")) as f:
        gover = f.read().strip()
    data = {
        "source": "scripts/go-json-v2/run.sh + summarise.py",
        "go": gover,
        "host": "Apple M2 Pro, macOS, shared build host",
        "behaviour": beh,
        "behaviour_summary": {
            "payloads": len(beh),
            "v1_on_v2_same_as_legacy": sum(b["v1_on_v2_same"] for b in beh),
            "v2_differs_from_legacy": sum(b["v2_differs"] for b in beh),
            "v2_errors_where_legacy_did_not": sum(b["v2_is_error"] and "ERR" not in b["legacy_v1"] for b in beh),
            "v2_plus_one_option_restores": sum(b["v2_plus_option_restores"] and b["v2_differs"] for b in beh),
        },
        "drop_one_option_changes": drops,
        "error_texts": errs,
        "error_texts_same": sum(e["same"] for e in errs),
        "binary_bytes": sizes,
        "corpus_bytes": corpus_bytes,
        "bench": rows,
        "bench_ratios": ratios,
        "bench_geomean_speedup": geo,
        "option_cost": optcost(work),
    }
    with open(OUT, "w") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.write("\n")
    print("wrote", os.path.relpath(OUT, ROOT))
    print(json.dumps(data["behaviour_summary"]), "errors same", data["error_texts_same"], "/", len(errs))
    for k, v in geo.items():
        print(f"{k:40} {v:.2f}x")


if __name__ == "__main__":
    main()
