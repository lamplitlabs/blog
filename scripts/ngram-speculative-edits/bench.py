#!/usr/bin/env python3
"""Self-speculative (n-gram) decoding for agent-style code edits, measured with llama-server.

    # once: an F16 GGUF from the Hugging Face cache (stdlib + numpy converter)
    python3 scripts/enterprise-ai-structured-extraction/qwen2_to_gguf.py \
        ~/.cache/huggingface/hub/models--Qwen--Qwen2.5-0.5B-Instruct/snapshots/<rev> <work>/qwen2.5-0.5b-f16.gguf
    python3 scripts/ngram-speculative-edits/bench.py <work> [--rounds 3] [--model qwen2.5-0.5b-f16.gguf]

When a coding agent edits a file it often writes the whole file back. Most of that answer
is a copy of text already in the prompt, so llama.cpp's n-gram speculation (no draft model:
it drafts by looking up the last n tokens in the token history) should accept long drafts.

Three task kinds, the same 8 real files from this repository's scripts/ folder:

  whole   rename one function everywhere and answer with the whole file (copy-heavy)
  sr      same rename, but answer only with SEARCH/REPLACE blocks (little to copy)
  fresh   write a new function from a one-line description (nothing to copy)

Four server configs, the only variable: --spec-type none | ngram-simple | ngram-map-k |
ngram-mod, all at their defaults. temperature 0, one slot, prompt cache off. A fresh server
is started for every (config, round) so ngram-mod's shared hash pool never sees a prompt
twice; the config order is rotated per round so host load drifts over all of them.

Each answer is checked: `whole` must equal the file with the rename applied (exact, after
stripping trailing whitespace per line); `sr` blocks are applied and must give the same file.

Writes scripts/data/ngram-speculative-edits.json (or --out) and <work>/report.html. The post
used two runs:

    bench.py <work> --model qwen2.5-0.5b-f16.gguf --out scripts/data/ngram-speculative-edits-qwen2.5-0.5b.json
    # Qwen2.5-Coder-1.5B-Instruct Q8_0 from huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF (Apache-2.0)
    bench.py <work> --model qwen2.5-coder-1.5b-instruct-q8_0.gguf --out scripts/data/ngram-speculative-edits-qwen2.5-coder-1.5b.json
"""
import argparse
import hashlib
import http.client
import json
import os
import platform
import re
import socket
import statistics
import subprocess
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DATA = os.path.join(ROOT, "scripts", "data", "ngram-speculative-edits.json")

CONFIGS = ["none", "ngram-simple", "ngram-map-k", "ngram-mod"]

# (path under scripts/, language, old name, new name)
FILES = [
    ("rust-profiling-logstat/fold_sample.py", "python", "clean", "clean_frame"),
    ("prompt-cache-timing/summarise.py", "python", "member_stats", "latency_stats"),
    ("ai-review-gates/svc/ledger.go", "go", "Spend", "Charge"),
    ("agent-build-cache/gosvc/internal/core/core.go", "go", "TokensPerDone", "TokensPerLanded"),
    ("go-json-v2/probe/v2.go", "go", "setterFor", "optionFor"),
    ("agent-build-cache/rustsvc/crates/core/src/lib.rs", "rust", "hex", "to_hex"),
    ("agent-build-cache/rustsvc/crates/store/src/lib.rs", "rust", "tokens_by_outcome", "tokens_for_outcome"),
    ("guardrail-redos/rustbench/src/serve.rs", "rust", "handle", "handle_conn"),
]

FRESH = [
    ("python", "Write a Python function `parse_duration(s: str) -> int` that turns strings like '1h30m', '45s' or '2h' into seconds and raises ValueError on anything else. Include a docstring."),
    ("python", "Write a Python function `chunk_lines(path, max_bytes)` that yields lists of lines from a text file so that each list's total UTF-8 size stays under max_bytes."),
    ("python", "Write a Python class `TokenBucket` with `__init__(rate, burst)` and `take(n=1) -> bool`, using time.monotonic()."),
    ("go", "Write a Go function `func Retry(ctx context.Context, attempts int, base time.Duration, f func() error) error` with exponential backoff and full jitter that stops when ctx is done."),
    ("go", "Write a Go function `func TopK(counts map[string]int, k int) []string` that returns the k keys with the highest counts, ties broken alphabetically."),
    ("rust", "Write a Rust function `fn median(xs: &mut [f64]) -> Option<f64>` that returns None for an empty slice and handles even lengths."),
    ("rust", "Write a Rust function `fn parse_kv(line: &str) -> std::collections::HashMap<String, String>` for lines like `a=1 b=\"two words\" c=3`."),
    ("rust", "Write a Rust struct `Lru<K, V>` with `new(cap)`, `get(&mut self, k: &K) -> Option<&V>` and `put(&mut self, k: K, v: V)`, using a HashMap and a VecDeque."),
]

SYSTEM = "You are a careful coding assistant. Follow the requested output format exactly."


def whole_prompt(lang, src, old, new):
    return ("```%s\n%s```\n\nRename the identifier `%s` to `%s` in the file above, at every occurrence. "
            "Output the whole updated file in a ```%s code block." % (lang, src, old, new, lang))


def sr_prompt(lang, src, old, new):
    return ("```%s\n%s```\n\nRename the identifier `%s` to `%s` in the file above, at every occurrence. "
            "Do not repeat the file. Output only one SEARCH/REPLACE block per changed line, in this format:\n\n"
            "<<<<<<< SEARCH\n<the original line>\n=======\n<the new line>\n>>>>>>> REPLACE" % (lang, src, old, new))


def expected(src, old, new):
    return re.sub(r"\b%s\b" % re.escape(old), new, src)


def norm(text):
    return "\n".join(line.rstrip() for line in text.strip("\n").split("\n"))


def code_block(answer):
    m = re.search(r"```[A-Za-z]*\n(.*?)```", answer, re.S)
    return m.group(1) if m else answer


SR_RE = re.compile(r"<<<<<<< SEARCH\n(.*?)\n=======\n(.*?)\n>>>>>>> REPLACE", re.S)


def apply_sr(src, answer):
    blocks = SR_RE.findall(answer)
    out = src
    for search, replace in blocks:
        if not search or out.count(search) != 1:
            return None, len(blocks)
        out = out.replace(search, replace)
    return out, len(blocks)


class Server:
    def __init__(self, port):
        self.port = port

    def post(self, path, body):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=600)
        c.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
        r = c.getresponse()
        raw = r.read()
        c.close()
        if r.status != 200:
            raise RuntimeError("%s %d %s" % (path, r.status, raw[:300]))
        return json.loads(raw)

    def get(self, path):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        c.request("GET", path)
        return json.loads(c.getresponse().read())


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def start_server(gguf, port, spec, log):
    cmd = ["llama-server", "-m", gguf, "--port", str(port), "--host", "127.0.0.1", "-c", "8192",
           "-np", "1", "--jinja", "-ngl", "99", "--no-webui", "--spec-type", spec]
    proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT)
    for _ in range(240):
        try:
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            c.request("GET", "/health")
            if c.getresponse().status == 200:
                return proc, cmd
        except OSError:
            pass
        if proc.poll() is not None:
            raise SystemExit("llama-server exited; see its log")
        time.sleep(0.5)
    proc.kill()
    raise SystemExit("llama-server did not become healthy")


def tasks():
    out = []
    for path, lang, old, new in FILES:
        src = open(os.path.join(ROOT, "scripts", path), encoding="utf-8").read()
        out.append({"id": "whole:" + path, "kind": "whole", "lang": lang, "file": path, "src": src, "old": old,
                    "new": new, "prompt": whole_prompt(lang, src, old, new), "max": 2048})
        out.append({"id": "sr:" + path, "kind": "sr", "lang": lang, "file": path, "src": src, "old": old,
                    "new": new, "prompt": sr_prompt(lang, src, old, new), "max": 768})
    for i, (lang, text) in enumerate(FRESH):
        out.append({"id": "fresh:%d" % i, "kind": "fresh", "lang": lang, "prompt": text, "max": 768})
    return out


def run_one(srv, t):
    body = {"messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": t["prompt"]}],
            "temperature": 0, "max_tokens": t["max"], "cache_prompt": False}
    t0 = time.perf_counter()
    d = srv.post("/v1/chat/completions", body)
    wall = (time.perf_counter() - t0) * 1000
    ans = d["choices"][0]["message"]["content"]
    tm = d.get("timings", {})
    row = {"id": t["id"], "kind": t["kind"], "lang": t["lang"], "wall_ms": round(wall, 1),
           "prompt_n": tm.get("prompt_n"), "prompt_ms": round(tm.get("prompt_ms", 0), 1),
           "gen_n": tm.get("predicted_n"), "gen_ms": round(tm.get("predicted_ms", 0), 1),
           "gen_tps": round(tm.get("predicted_per_second", 0), 2),
           "draft_n": tm.get("draft_n", 0), "draft_ok": tm.get("draft_n_accepted", 0),
           "finish": d["choices"][0].get("finish_reason"),
           "sha": hashlib.sha256(ans.encode()).hexdigest()[:16]}
    src_lines = set(l.strip() for l in t.get("src", "").split("\n") if l.strip())
    out_lines = [l.strip() for l in ans.split("\n") if l.strip() and not l.startswith("```")]
    row["copied_lines"] = round(sum(1 for l in out_lines if l in src_lines) / len(out_lines), 3) if out_lines else 0
    if t["kind"] == "whole":
        body = code_block(ans)
        row["correct"] = norm(body) == norm(expected(t["src"], t["old"], t["new"]))
        # looser: the rename itself is complete, whatever else changed
        row["rename_ok"] = (len(re.findall(r"\b%s\b" % re.escape(t["old"]), body)) == 0 and
                            len(re.findall(r"\b%s\b" % re.escape(t["new"]), body)) ==
                            len(re.findall(r"\b%s\b" % re.escape(t["old"]), t["src"])))
    elif t["kind"] == "sr":
        got, nblocks = apply_sr(t["src"], ans)
        row["blocks"] = nblocks
        row["correct"] = got is not None and norm(got) == norm(expected(t["src"], t["old"], t["new"]))
        row["rename_ok"] = row["correct"]
    return row, ans


def summarise(rows, rounds):
    out = {}
    for cfg in CONFIGS:
        for kind in ["whole", "sr", "fresh"]:
            rs = [r for r in rows if r["config"] == cfg and r["kind"] == kind]
            if not rs:
                continue
            gen_n = sum(r["gen_n"] for r in rs)
            gen_ms = sum(r["gen_ms"] for r in rs)
            dn = sum(r["draft_n"] for r in rs)
            dok = sum(r["draft_ok"] for r in rs)
            per_round = []
            for rd in range(rounds):
                rr = [r for r in rs if r["round"] == rd]
                if rr:
                    per_round.append(sum(r["gen_n"] for r in rr) / (sum(r["gen_ms"] for r in rr) / 1000))
            out["%s|%s" % (cfg, kind)] = {
                "config": cfg, "kind": kind, "n": len(rs),
                # median over rounds of each round's pooled tok/s: one round hit by a host-load
                # spike moves a pooled sum a lot and a median of three hardly at all
                "gen_tokens": gen_n, "gen_tps": round(statistics.median(per_round), 1),
                "gen_tps_pooled": round(gen_n / (gen_ms / 1000), 1),
                "gen_tps_rounds": [round(x, 1) for x in per_round],
                "wall_s_total": round(sum(r["wall_ms"] for r in rs) / 1000, 1),
                "wall_s_median_task": round(statistics.median(r["wall_ms"] for r in rs) / 1000, 2),
                "draft_n": dn, "draft_ok": dok,
                "acceptance": round(dok / dn, 4) if dn else None,
                # load-independent: tokens out per decode pass of the model (each pass yields the
                # accepted draft tokens plus one of its own), so passes = tokens - accepted
                "tokens_per_pass": round(gen_n / (gen_n - dok), 2),
                "correct": sum(1 for r in rs if r.get("correct")) if kind != "fresh" else None,
                "rename_ok": sum(1 for r in rs if r.get("rename_ok")) if kind != "fresh" else None,
                "copied_lines_median": statistics.median(r["copied_lines"] for r in rs),
            }
    # speedups against none, per kind, on the median-of-rounds generation speed
    for kind in ["whole", "sr", "fresh"]:
        base = out.get("none|" + kind)
        for cfg in CONFIGS:
            s = out.get("%s|%s" % (cfg, kind))
            if base and s:
                s["speedup_gen"] = round(s["gen_tps"] / base["gen_tps"], 2)
                s["speedup_wall"] = round(base["wall_s_total"] / s["wall_s_total"], 2)
    return out


def identical(rows):
    """Fraction of (task, round) answers that are byte-identical to the none config's answer."""
    base = {(r["id"], r["round"]): r["sha"] for r in rows if r["config"] == "none"}
    res = {}
    for cfg in CONFIGS[1:]:
        rs = [r for r in rows if r["config"] == cfg]
        same = sum(1 for r in rs if base.get((r["id"], r["round"])) == r["sha"])
        res[cfg] = {"same": same, "n": len(rs)}
    return res


def report(path, data):
    rows = []
    for key, s in data["summary"].items():
        rows.append("<tr><td>%s</td><td>%s</td><td>%d</td><td>%.1f</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>" % (
            s["config"], s["kind"], s["n"], s["gen_tps"], s.get("speedup_gen", ""),
            "" if s["acceptance"] is None else "%.1f%%" % (100 * s["acceptance"]),
            s["wall_s_total"], "" if s["correct"] is None else "%d/%d" % (s["correct"], s["n"])))
    html = """<!doctype html><meta charset=utf-8><title>n-gram speculative decoding on code edits</title>
<style>body{font:15px -apple-system,Helvetica,Arial,sans-serif;margin:24px;background:#0d1117;color:#e6edf3}
table{border-collapse:collapse}td,th{border:1px solid #30363d;padding:4px 10px;text-align:right}
td:first-child,td:nth-child(2){text-align:left}th{background:#161b22}p{color:#8b949e}</style>
<h1>n-gram speculative decoding on agent code edits</h1>
<p>%s &middot; llama-server %s &middot; %s &middot; temperature 0, 1 slot, %d rounds, fresh server per config and round</p>
<table><tr><th>config</th><th>task</th><th>answers</th><th>gen tok/s</th><th>x none</th><th>draft accepted</th><th>wall s (sum)</th><th>correct</th></tr>
%s</table>
<p>answers byte-identical to --spec-type none: %s</p>""" % (
        data["model"], data["llama_server"], data["host"], data["rounds"], "\n".join(rows),
        ", ".join("%s %d/%d" % (k, v["same"], v["n"]) for k, v in data["identical_to_none"].items()))
    open(path, "w").write(html)


def resummarise(path):
    """Recompute summary and identical_to_none from the rows already in a data file."""
    data = json.load(open(path))
    data["summary"] = summarise(data["rows"], data["rounds"])
    data["identical_to_none"] = identical(data["rows"])
    with open(path, "w") as fh:
        json.dump(data, fh, indent=1)
        fh.write("\n")
    return data


def main():
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "--resummarise":
        data = resummarise(sys.argv[2])
        for k, s in data["summary"].items():
            print("%-22s tps %7.1f x%-5s rounds %s" % (k, s["gen_tps"], s.get("speedup_gen"), s["gen_tps_rounds"]))
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("work")
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--model", default="qwen2.5-0.5b-f16.gguf")
    ap.add_argument("--out", default=DATA)
    a = ap.parse_args()
    work = os.path.abspath(a.work)
    gguf = os.path.join(work, a.model)
    ts = tasks()
    rows = []
    answers_dir = os.path.join(work, "answers")
    os.makedirs(answers_dir, exist_ok=True)
    version = subprocess.run(["llama-server", "--version"], capture_output=True, text=True)
    version = " ".join(l for l in (version.stdout + version.stderr).splitlines() if l.startswith("version"))
    t_start = time.time()
    loads = []
    for rd in range(a.rounds):
        order = CONFIGS[rd % len(CONFIGS):] + CONFIGS[:rd % len(CONFIGS)]
        for cfg in order:
            port = free_port()
            log = open(os.path.join(work, "server-%s-r%d.log" % (cfg, rd)), "w")
            proc, cmd = start_server(gguf, port, cfg, log)
            try:
                srv = Server(port)
                run_one(srv, {"id": "warm", "kind": "fresh", "lang": "python",
                              "prompt": "Say OK.", "max": 4})
                loads.append(os.getloadavg()[0])
                for t in ts:
                    row, ans = run_one(srv, t)
                    row.update({"config": cfg, "round": rd})
                    rows.append(row)
                    with open(os.path.join(work, "rows.jsonl"), "a") as fh:
                        fh.write(json.dumps(row) + "\n")
                    name = "%s-r%d-%s.txt" % (cfg, rd, re.sub(r"[^A-Za-z0-9]+", "_", t["id"]))
                    open(os.path.join(answers_dir, name), "w").write(ans)
                print("round %d %-12s done, %d rows, %.0f s" % (rd, cfg, len(rows), time.time() - t_start), flush=True)
            finally:
                proc.terminate()
                proc.wait(timeout=30)
                log.close()
    data = {
        "what": "llama-server --spec-type none vs n-gram self-speculation on whole-file edits, SEARCH/REPLACE edits and fresh code",
        "model": a.model.replace(".gguf", ""), "llama_server": version,
        "host": "%s, %s" % (platform.machine(), subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"],
                                                             capture_output=True, text=True).stdout.strip()),
        "load_avg_1m": {"min": round(min(loads), 1), "max": round(max(loads), 1), "median": round(statistics.median(loads), 1)},
        "rounds": a.rounds, "files": [{"file": f, "lang": l, "old": o, "new": n} for f, l, o, n in FILES],
        "fresh_prompts": [p for _, p in FRESH], "server_flags": cmd[cmd.index("-c"):],
        "summary": summarise(rows, a.rounds), "identical_to_none": identical(rows), "rows": rows,
        "minutes": round((time.time() - t_start) / 60, 1),
    }
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with open(a.out, "w") as fh:
        json.dump(data, fh, indent=1)
        fh.write("\n")
    report(os.path.join(work, "report.html"), data)
    for k, s in data["summary"].items():
        print("%-22s tps %7.1f x%-5s acc %-7s wall %6.1f correct %s" % (
            k, s["gen_tps"], s.get("speedup_gen"), s["acceptance"], s["wall_s_total"], s["correct"]))
    print("identical:", data["identical_to_none"])


if __name__ == "__main__":
    main()
