#!/usr/bin/env python3
"""Write a small HTML page that shows two temperature-0 answers side by side, the way a reviewer
sees a failed golden-file test: the shared prefix in grey, the first differing token marked, the rest
of each answer in full. The post's screenshot is this page in a headless browser.

    python3 scripts/ai-sdlc-temperature-zero/diff_view.py --config fa_off --prompt extract-05 \
        --out .tmp/t0-diff.html
    chrome-headless-shell --headless=new --window-size=1280,860 --screenshot=.tmp/t0-diff.png \
        file://$PWD/.tmp/t0-diff.html

Reads scripts/data/ai-sdlc-temperature-zero.json (measure.py). Standard library only.
"""
import argparse
import html
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data", "ai-sdlc-temperature-zero.json")

CSS = """
body{margin:0;background:#0d1117;color:#e6edf3;font:15px/1.45 -apple-system,Segoe UI,Helvetica,Arial,sans-serif}
header{padding:18px 28px;border-bottom:1px solid #30363d;background:#161b22}
h1{margin:0 0 6px;font-size:20px}
.meta{color:#8b949e;font-size:13px}
.meta code{color:#e6edf3}
.bad{color:#f85149;font-weight:600}.ok{color:#3fb950;font-weight:600}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:16px;padding:18px 28px}
.col{border:1px solid #30363d;border-radius:8px;overflow:hidden;background:#161b22}
.col h2{margin:0;padding:10px 14px;font-size:14px;border-bottom:1px solid #30363d;display:flex;justify-content:space-between}
pre{margin:0;padding:12px 14px;font:13px/1.5 Menlo,monospace;white-space:pre-wrap;word-break:break-word}
.same{color:#8b949e}
.div{background:#f8514955;outline:1px solid #f85149;border-radius:2px}
.after{color:#e6edf3}
.note{padding:0 28px 18px;color:#8b949e;font-size:13px}
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="fa_off")
    ap.add_argument("--prompt", default="extract-05")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    d = json.load(open(DATA))
    cfgs = {c["name"]: c for c in d["configs"]}
    base = next(r for r in cfgs["baseline"]["rows"] if r["id"] == a.prompt)
    var_cfg = cfgs[a.config]
    var = next(r for r in var_cfg["rows"] if r["id"] == a.prompt)
    prompt = next(p for p in d["prompts"] if p["id"] == a.prompt)
    x, y = base["text"], var["text"]
    i = next((k for k, (u, v) in enumerate(zip(x, y)) if u != v), min(len(x), len(y)))

    def side(t, title, args, ok):
        return (f'<div class="col"><h2><span>{html.escape(title)}</span>'
                f'<span class="{"ok" if ok else "bad"}">property check {"pass" if ok else "FAIL"}</span></h2>'
                f'<pre><span class="same">{html.escape(t[:i])}</span><span class="div">{html.escape(t[i:i + 1])}</span>'
                f'<span class="after">{html.escape(t[i + 1:])}</span></pre>'
                f'<div class="note" style="padding:0 14px 10px">llama-server {html.escape(args)}</div></div>')

    gap = var["base_gap_at_div"]
    page = f"""<!doctype html><html><head><meta charset="utf-8"><title>golden diff {a.prompt}</title>
<style>{CSS}</style></head><body>
<header><h1>Golden-output test <span class="bad">FAILED</span>: {html.escape(a.prompt)} at temperature 0</h1>
<div class="meta">Prompt: <code>{html.escape(prompt['user'])}</code></div>
<div class="meta">Only change: <code>{html.escape(var_cfg['label'])}</code>. First differing token: #{var['first_div']} of
{base['n_tokens']}; at that step the baseline's top-1 and top-2 log-probabilities were {gap:.4f} apart.</div></header>
<div class="grid">
{side(x, "baseline (golden file)", cfgs["baseline"]["server_args"], base["prop"])}
{side(y, var_cfg["label"], var_cfg["server_args"], var["prop"])}
</div></body></html>"""
    with open(a.out, "w") as f:
        f.write(page)
    print("wrote", a.out, "first differing char", i)


if __name__ == "__main__":
    main()
