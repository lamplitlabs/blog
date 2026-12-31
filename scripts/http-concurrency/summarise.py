#!/usr/bin/env python3
"""Turn the rows of run.py into the tables the two posts quote.

  python3 scripts/http-concurrency/summarise.py WORKDIR
  python3 scripts/http-concurrency/summarise.py            (from the committed rows)

With a WORKDIR the raw rows are first copied to scripts/data/http-concurrency/.
Every table value is the median over the rounds, with the lowest and highest round
beside it. A ratio is the median of the per-round ratios, with the rounds won.
"""
import json, pathlib, shutil, statistics as st, sys

DATA = pathlib.Path(__file__).resolve().parent.parent / "data/http-concurrency"
PAIRS = {
    "echo": [("net10-echo", "go-echo"), ("net8-echo", "go-echo"), ("net10-echo", "net8-echo"), ("net10-async", "go-wait"),
             ("net8-async", "go-wait"), ("net10-async", "net10-blocking"), ("net8-async", "net8-blocking")],
    "wait": [("java21-virtual", "java21-platform-200"), ("java21-virtual", "java21-platform-1000"), ("java27-virtual", "java21-virtual"),
             ("java21-virtual", "java21-virtual-synchronized"), ("java27-virtual", "java27-virtual-synchronized"),
             ("java21-virtual", "net10-async"), ("java21-virtual", "go"), ("net10-async", "go"), ("net10-async", "net10-blocking")],
    "cold": [],
}


def rows(suite):
    return [json.loads(l) for l in (DATA / f"{suite}.jsonl").read_text().splitlines()]


def by_variant(data):
    out = {}
    for r in sorted(data, key=lambda r: r["round"]):
        out.setdefault(r["variant"], []).append(r)
    return out


def main():
    if len(sys.argv) > 1:
        DATA.mkdir(parents=True, exist_ok=True)
        for suite in PAIRS:
            if not (pathlib.Path(sys.argv[1]) / f"{suite}.jsonl").exists():
                continue
            for name in (f"{suite}.jsonl", f"{suite}-env.json", f"{suite}-solo.json"):
                shutil.copy(pathlib.Path(sys.argv[1]) / name, DATA / name)
    out = []
    for suite, pairs in PAIRS.items():
        if not (DATA / f"{suite}.jsonl").exists():
            continue
        data = by_variant(rows(suite))
        env = json.loads((DATA / f"{suite}-env.json").read_text())
        solo = json.loads((DATA / f"{suite}-solo.json").read_text())
        loads = [r["load"] for v in data.values() for r in v]
        out += [f"== {suite}: {len(next(iter(data.values())))} rounds, {env['connections']} connections, load average before a run "
                f"{min(loads)} / {st.median(loads)} / {max(loads)} (min / median / max)", json.dumps(env)]
        for c, s in solo["stub"].items():
            out.append(f"stub alone, {c} connections: {s['req_s']:.0f} req/s, p50 {s['p50_ms']:.2f} ms, p99 {s['p99_ms']:.2f} ms")
        out.append(f"{'variant':30}{'req/s':>9}{'min':>8}{'max':>8}{'p50 ms':>9}{'p99 ms':>9}{'threads':>9}{'rss MB':>8}{'cores':>7}{'errors':>8}{'start ms':>10}")
        for name, v in data.items():
            m = lambda k: st.median(r[k] for r in v)
            q = [r["req_s"] for r in v]
            start = f"{st.median(solo['startup_ms'][name]):.0f}" if name in solo["startup_ms"] else "-"
            out.append(f"{name:30}{m('req_s'):>9.0f}{min(q):>8.0f}{max(q):>8.0f}{m('p50_ms'):>9.2f}{m('p99_ms'):>9.2f}{m('threads'):>9.0f}"
                       f"{m('rss_mb'):>8.0f}{m('cores'):>7.2f}{sum(r['errors'] for r in v):>8}{start:>10}")
        for a, b in pairs:
            ratio = [x["req_s"] / max(y["req_s"], .1) for x, y in zip(data[a], data[b])]
            out.append(f"{a} / {b}: {st.median(ratio):.2f}x ({min(ratio):.2f} to {max(ratio):.2f}), ahead in {sum(r > 1 for r in ratio)} of {len(ratio)}")
        if suite == "cold":
            out.append("answers in each second after a cold start, median over the rounds")
            for name, v in data.items():
                out.append(f"{name:24}" + " ".join(f"{st.median(s):.0f}" for s in zip(*(r["per_second"] for r in v))))
                first = [next((i for i, n in enumerate(r["per_second"]) if n), None) for r in v]
                out.append(f"{'':24}first second with an answer, per round: {first}; answers in the whole run: {[r['answers'] for r in v]}")
        out.append("")
    text = "\n".join(out)
    (DATA / "tables.txt").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
