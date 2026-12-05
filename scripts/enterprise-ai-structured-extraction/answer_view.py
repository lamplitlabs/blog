#!/usr/bin/env python3
"""Write an HTML page that shows one synthetic invoice e-mail and the three answers the model gave
for it (prompt only, strict schema, nullable schema), each field marked against the ground truth.
The post's screenshot is this page in a headless browser.

    python3 scripts/enterprise-ai-structured-extraction/answer_view.py --email 1 --out .tmp/answer-view.html
    chrome-headless-shell --headless=new --window-size=1280,900 --screenshot=.tmp/answer-view.png \
        file://$PWD/.tmp/answer-view.html

Reads scripts/data/enterprise-ai-structured-extraction.json (summarise.py). Standard library only.
"""
import argparse
import html
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "..", "data", "enterprise-ai-structured-extraction.json")
FIELDS = ["vendor", "invoice_number", "total", "currency", "due_date", "po_number"]
MODES = [("prompt", "Prompt only", "no response_format"),
         ("schema_strict", "Strict schema", "every field required, no null"),
         ("schema_null", "Nullable schema", "due_date and po_number may be null")]

CSS = """
body{margin:0;background:#0d1117;color:#e6edf3;font:15px/1.45 -apple-system,Segoe UI,Helvetica,Arial,sans-serif}
header{padding:18px 28px;border-bottom:1px solid #30363d;background:#161b22}
h1{margin:0 0 6px;font-size:20px}
.meta{color:#8b949e;font-size:13px}
.mail{margin:18px 28px 0;padding:12px 16px;border:1px solid #30363d;border-radius:8px;background:#161b22;
 font:13.5px/1.5 Menlo,Consolas,monospace;white-space:pre-wrap;color:#c9d1d9}
.mail b{color:#8b949e;font-weight:600;font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif}
.grid{display:grid;grid-template-columns:1fr 1fr 1fr;gap:14px;padding:18px 28px}
.col{border:1px solid #30363d;border-radius:8px;overflow:hidden;background:#161b22}
.col h2{margin:0;padding:10px 14px 2px;font-size:15px}
.col .sub{padding:0 14px 10px;color:#8b949e;font-size:12.5px;border-bottom:1px solid #30363d}
table{border-collapse:collapse;width:100%;font:13px/1.4 Menlo,Consolas,monospace}
td{padding:6px 10px;border-bottom:1px solid #21262d;vertical-align:top}
td.k{color:#8b949e;width:38%}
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
    ap.add_argument("--email", default="1")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    d = json.load(open(DATA))
    mail = d["example_emails"][a.email]
    truth = mail["truth"]
    model = d["setup"]["models"][0]
    cols = []
    for key, title, sub in MODES:
        ans = d["examples"][f"{model.split('-')[0]}|{key}"][a.email]
        obj = json.loads(ans)
        rows, nbad = [], 0
        for f in FIELDS:
            got, want = obj.get(f), truth[f]
            ok = got == want if not isinstance(want, float) else isinstance(got, (int, float)) and abs(got - want) < 0.005
            nbad += not ok
            hint = "" if ok else f'<div class="meta">truth: {html.escape(fmt(want))}</div>'
            rows.append(f'<tr><td class="k">{f}</td><td class="v {"ok" if ok else "bad"}">{html.escape(fmt(got))}{hint}</td>'
                        f'<td class="mark {"ok" if ok else "bad"}">{"&#10003;" if ok else "&#10007;"}</td></tr>')
        contract = key != "prompt" or isinstance(obj.get("total"), (int, float))
        foot = (f'<span class="pill {"ok" if contract else "bad"}">schema {"valid" if contract else "invalid"}</span> '
                f'<span class="pill {"ok" if nbad == 0 else "bad"}">{6 - nbad}/6 fields correct</span>')
        cols.append(f'<div class="col"><h2>{title}</h2><div class="sub">{sub}</div><table>{"".join(rows)}</table>'
                    f'<div class="foot">{foot}</div></div>')
    page = (f'<!doctype html><meta charset="utf-8"><title>extraction answers</title><style>{CSS}</style>'
            f'<header><h1>One synthetic supplier e-mail, three response formats</h1>'
            f'<div class="meta">{html.escape(model)} on llama-server, temperature 0, same system prompt in every column '
            f'(it says: use null when the e-mail does not state a value). E-mail {a.email} of {d["setup"]["n_emails"]}.</div></header>'
            f'<div class="mail"><b>User message</b>\n{html.escape(mail["text"])}</div>'
            f'<div class="grid">{"".join(cols)}</div>')
    open(a.out, "w").write(page)
    print("wrote", a.out)


if __name__ == "__main__":
    main()
