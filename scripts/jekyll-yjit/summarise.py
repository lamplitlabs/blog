#!/usr/bin/env python3
"""Turn scripts/data/jekyll-yjit/*.tsv into scripts/data/jekyll-yjit.json.

Every value is a median over rounds. `vs` is the median of the per-round
ratios against the baseline arm (the two arms of a round ran back to back, so
host load mostly cancels), with the lowest and highest round.
"""
import csv
import json
import os
from statistics import median

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "../data/jekyll-yjit")
NUM = ["wall_s", "user_s", "sys_s", "rss_mb", "ginstr", "gcycles"]


def rows(name):
    csv.field_size_limit(10**7)
    out = list(csv.DictReader(open(os.path.join(DATA, name + ".tsv")), delimiter="\t", quoting=csv.QUOTE_NONE))
    for r in out:
        for k in NUM + ["load1"]:
            r[k] = float(r[k])
        r["cpu_s"] = r["user_s"] + r["sys_s"]
        r["extra"] = json.loads(r.get("extra") or "{}")
    return out


def summary(rs):
    out = {k: round(median(r[k] for r in rs), 3) for k in NUM + ["cpu_s"]}
    out["wall_min"], out["wall_max"] = min(r["wall_s"] for r in rs), max(r["wall_s"] for r in rs)
    out["runs"] = len(rs)
    ph = [r["extra"]["phases"] for r in rs if r["extra"].get("phases")]
    if ph:
        out["phase_cpu_s"] = {k: round(median(p[k] for p in ph), 3) for k in ph[0]}
        out["boot_cpu_s"] = round(median(r["cpu_s"] - sum(r["extra"]["phases"].values()) for r in rs), 3)
    st = [r["extra"]["stats"] for r in rs if r["extra"].get("stats")]
    if st:
        out["yjit"] = {k: median(s[k] for s in st if k in s) for k in st[0]}
    return out


def compare(rs, base, arm):
    b = {r["round"]: r for r in rs if r["arm"] == base}
    a = {r["round"]: r for r in rs if r["arm"] == arm}
    out = {}
    for k in ("wall_s", "cpu_s", "gcycles", "ginstr", "rss_mb"):
        q = [a[i][k] / b[i][k] for i in a]
        out[k] = {"median": round(median(q), 4), "min": round(min(q), 4), "max": round(max(q), 4),
                  "rounds_lower": sum(x < 1 for x in q), "rounds": len(q)}
    return out


def experiment(name, base=None):
    rs, out = rows(name), {}
    for state in dict.fromkeys(r["state"] for r in rs):
        part = [r for r in rs if r["state"] == state]
        arms = {a: summary([r for r in part if r["arm"] == a]) for a in dict.fromkeys(r["arm"] for r in part)}
        for a in arms:
            ref = base(a) if callable(base) else base
            if ref and a != ref:
                arms[a]["vs"] = {"arm": ref, **compare(part, ref, a)}
        out[state] = arms
    out["load1"] = [min(r["load1"] for r in rs), max(r["load1"] for r in rs)]
    return out


D = {
    "env": json.load(open(os.path.join(DATA, "env.json"))),
    "build": experiment("build", "interp"),
    "when": experiment("when", "interp"),
    "when_vs_boot": experiment("when", "boot"),
    "threshold": experiment("threshold", "30"),
    "scale": experiment("scale", lambda a: "interp:" + a.split(":")[1]),
    "trap": experiment("trap", "1 plain"),
    "proofer": experiment("proofer", "interp"),
    "stats": experiment("stats"),
}
with open(os.path.join(HERE, "../data/jekyll-yjit.json"), "w") as f:
    json.dump(D, f, indent=1)

for name, exp in D.items():
    if name == "env":
        continue
    print(f"== {name}  load {exp['load1']}")
    for state, arms in exp.items():
        if state == "load1":
            continue
        for a, s in arms.items():
            v = s.get("vs", {})
            tail = "".join(f"  {k} {v[k]['median']:.3f} ({v[k]['min']:.2f}-{v[k]['max']:.2f}, {v[k]['rounds_lower']}/{v[k]['rounds']})"
                           for k in ("wall_s", "gcycles", "rss_mb") if k in v)
            print(f"{state:5} {a:12} n={s['runs']:2} wall {s['wall_s']:6.2f} [{s['wall_min']:.2f}-{s['wall_max']:.2f}] "
                  f"cpu {s['cpu_s']:6.2f} cyc {s['gcycles']:6.2f} rss {s['rss_mb']:4.0f}{tail}")
