#!/usr/bin/env python3
"""Turn the rows of run.py into the tables the post quotes.

  python3 scripts/llm-ttft-proxy/summarise.py WORKDIR
  python3 scripts/llm-ttft-proxy/summarise.py            (from the committed rows)

With a WORKDIR the raw rows are first copied to scripts/data/llm-ttft-proxy/.
Every value is the median over the rounds; for p50 and p99 the lowest and highest
round stand beside it.
"""
import json, pathlib, shutil, statistics as st, sys

DATA = pathlib.Path(__file__).resolve().parent.parent / "data/llm-ttft-proxy"


def main():
    if len(sys.argv) > 1:
        DATA.mkdir(parents=True, exist_ok=True)
        for name in ("ttft.jsonl", "ttft-env.json"):
            shutil.copy(pathlib.Path(sys.argv[1]) / name, DATA / name)
    rows = [json.loads(l) for l in (DATA / "ttft.jsonl").read_text().splitlines()]
    rows.sort(key=lambda r: r["round"])
    groups = {}
    for r in rows:
        groups.setdefault((r["variant"], r["streams"]), []).append(r)
    loads = [r["load"] for r in rows]
    out = [f"{rows[-1]['round']} rounds, load average before a run {min(loads)} / {st.median(loads)} / {max(loads)} (min / median / max)",
           (DATA / "ttft-env.json").read_text().replace("\n", ""),
           f"{'variant':26}{'streams':>8}{'p50 ms':>10}{'min':>9}{'max':>9}{'p90 ms':>10}{'p99 ms':>10}{'min':>9}{'max':>9}{'cores':>7}{'rss MB':>8}{'errors':>8}{'firsts':>8}"]
    for (name, n), v in sorted(groups.items(), key=lambda g: (g[0][1], g[0][0])):
        m = lambda k: st.median(r.get(k, 0) for r in v)
        ends = lambda k: f"{min(r[k] for r in v):>9.2f}{max(r[k] for r in v):>9.2f}"
        out.append(f"{name:26}{n:>8}{m('p50_ms'):>10.2f}{ends('p50_ms')}{m('p90_ms'):>10.2f}{m('p99_ms'):>10.2f}{ends('p99_ms')}"
                   f"{m('cores'):>7.2f}{m('rss_mb'):>8.0f}{sum(r['errors'] for r in v):>8}{m('firsts'):>8.0f}")
    for n in sorted({n for _, n in groups}):
        for a, b in (("node22-fetch", "net10-write"), ("node22-http", "net10-write"), ("node22-http", "node22-fetch"),
                     ("net10-write-flush", "net10-write"), ("net10-stream-writer", "net10-write"),
                     ("node22-fetch-cluster-4", "node22-fetch"), ("node22-fetch-cluster-4", "net10-write")):
            if (a, n) in groups and (b, n) in groups:
                for k in ("p50_ms", "p99_ms"):
                    d = [x[k] - y[k] for x, y in zip(groups[a, n], groups[b, n])]
                    out.append(f"{n:>5} streams, {k[:3]}: {a} minus {b}: {st.median(d):+.2f} ms, higher in {sum(x > 0 for x in d)} of {len(d)} rounds")
    text = "\n".join(out) + "\n"
    (DATA / "tables.txt").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
