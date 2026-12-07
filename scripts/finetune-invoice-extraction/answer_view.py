#!/usr/bin/env python3
"""Write an HTML page with one synthetic invoice e-mail and the answers four set-ups gave for it,
each field marked against the ground truth. The post's screenshot is this page in a headless browser.

    python3 scripts/finetune-invoice-extraction/answer_view.py --set test_shift --email 1 \\
        --out .tmp/ft-answer-view.html
    chrome-headless-shell --headless=new --window-size=1400,980 --screenshot=.tmp/ft-answer-view.png \\
        file://$PWD/.tmp/ft-answer-view.html

Reads scripts/data/finetune-invoice-extraction.json (summarise.py). Standard library only.
"""
import argparse
import html
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data", "finetune-invoice-extraction.json")
FIELDS = ["vendor", "invoice_number", "total", "currency", "due_date", "po_number"]

CSS = """
body{margin:0;background:#0d1117;color:#e6edf3;font:15px/1.45 -apple-system,Segoe UI,Helvetica,Arial,sans-serif}
header{padding:18px 28px;border-bottom:1px solid #30363d;background:#161b22}
h1{margin:0 0 6px;font-size:20px}
.meta{color:#8b949e;font-size:13px}
.mail{margin:18px 28px 0;padding:12px 16px;border:1px solid #30363d;border-radius:8px;background:#161b22;
 font:13.5px/1.5 Menlo,Consolas,monospace;white-space:pre-wrap;color:#c9d1d9}
.mail b{color:#8b949e;font-weight:600;font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:14px;padding:18px 28px}
.col{border:1px solid #30363d;border-radius:8px;overflow:hidden;background:#161b22}
.col h2{margin:0;padding:10px 14px 2px;font-size:15px}
.col .sub{padding:0 14px 10px;color:#8b949e;font-size:12.5px;border-bottom:1px solid #30363d}
table{border-collapse:collapse;width:100%;font:13px/1.4 Menlo,Consolas,monospace}
td{padding:5px 10px;border-bottom:1px solid #21262d;vertical-align:top}
td.k{color:#8b949e;width:30%}
td.v{word-break:break-all}
.ok{color:#3fb950}.bad{color:#f85149}.mark{width:18px;text-align:center;font-weight:700}
.foot{padding:8px 14px;font-size:12.5px}
.pill{display:inline-block;padding:1px 8px;border-radius:10px;font-size:12px;font-weight:600}
.pill.ok{background:#12361d}.pill.bad{background:#3d1214}
"""


def fmt(v):
    return "null" if v is None else json.dumps(v, ensure_ascii=False)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default="test_shift")
    ap.add_argument("--email", default="1")
    ap.add_argument("--cols", nargs="+", required=True,
                    help="tag|cond|title|subtitle, e.g. 'base|chat+schema_tight|SmolLM2 base + schema|...'")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    d = json.load(open(DATA))
    mail = d["example_emails"][a.set][a.email]
    truth = mail["truth"]
    cols = []
    for spec in a.cols:
        tag, cond, title, sub = spec.split("|")
        ans = d["examples"][f"{tag}|{cond}|{a.set}"][a.email]
        try:
            obj = json.loads(ans)
        except ValueError:
            obj = None
        rows, nbad = [], 0
        for f in FIELDS:
            want = truth[f]
            got = obj.get(f) if obj else None
            if isinstance(want, float):
                ok = isinstance(got, (int, float)) and abs(got - want) < 0.005
            elif f == "vendor":
                ok = isinstance(got, str) and got.strip().lower() == want.lower()
            else:
                ok = got == want
            ok = ok and obj is not None
            nbad += not ok
            hint = "" if ok else f'<div class="meta">truth: {html.escape(fmt(want))}</div>'
            rows.append(f'<tr><td class="k">{f}</td><td class="v {"ok" if ok else "bad"}">{html.escape(fmt(got))}{hint}</td>'
                        f'<td class="mark {"ok" if ok else "bad"}">{"&#10003;" if ok else "&#10007;"}</td></tr>')
        foot = (f'<span class="pill {"ok" if obj else "bad"}">{"valid JSON" if obj else "not JSON"}</span> '
                f'<span class="pill {"ok" if nbad == 0 else "bad"}">{6 - nbad}/6 fields correct</span>')
        cols.append(f'<div class="col"><h2>{html.escape(title)}</h2><div class="sub">{html.escape(sub)}</div>'
                    f'<table>{"".join(rows)}</table><div class="foot">{foot}</div></div>')
    what = "an e-mail from a vendor and template the fine-tune never saw" if a.set == "test_shift" else \
        "an e-mail from the schema post's 60 (same vendors and templates as training)"
    page = (f'<!doctype html><meta charset="utf-8"><title>fine-tune vs schema answers</title><style>{CSS}</style>'
            f'<header><h1>One synthetic invoice e-mail, four extraction set-ups</h1>'
            f'<div class="meta">{html.escape(what)}; llama-server, temperature 0. '
            f'E-mail {a.email} of 60 in {a.set}.</div></header>'
            f'<div class="mail"><b>E-mail</b>\n{html.escape(mail["text"])}</div>'
            f'<div class="grid">{"".join(cols)}</div>')
    open(a.out, "w").write(page)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
