#!/usr/bin/env python3
"""URL parser differentials: does the guard's parser and the HTTP client agree on the host?

    python3 scripts/url-parser-differential/bench.py <work-dir> [--runs 3]

An agent's fetch tool often checks a URL with one parser (an allowlist: "only
docs.example.test") and then hands the same string to an HTTP client that parses
it again, sometimes in another language. This bench measures how often the two
disagree, with real connections, on this machine only:

  * a public server on [::1]:PUB that answers {"server": "public", ...}; the lab
    resolver of every client maps docs.example.test (the one allowed host) to ::1;
  * an internal server on 127.0.0.1:ADM, standing in for a metadata service or an
    admin API, that answers a fresh random canary with every request;
  * a corpus of odd URLs (backslashes, extra @, delimiters before @, Unicode
    look-alikes, control characters, scheme forms) where one reading of the
    string is docs.example.test:PUB and another is 127.0.0.1:ADM.

Each URL is parsed by 7 parsers (Python urlsplit, urllib3, httpx, yarl; Node
WHATWG URL and url.parse; Go net/url) and fetched by 9 clients (requests, httpx,
aiohttp, urllib.request, Node fetch, Node http.get, axios, Go net/http, curl).
A guard x client pair "leaks" a URL when the guard's parser says the host is
docs.example.test and the client's response holds the internal canary.

Needs: uv (with httpx 0.28.1, aiohttp 3.14.5, requests 2.34.2 in its cache, run
offline), Python 3.13 via uv, node 22, go 1.27, curl; axios is optional and taken
from $AXIOS_NODE_PATH (a node_modules dir). Writes
scripts/data/url-parser-differential.json and <work-dir>/report.html.
"""
import argparse
import html
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
DATA = os.path.join(REPO, "scripts", "data", "url-parser-differential.json")
UV_WITH = ["httpx==0.28.1", "aiohttp==3.14.5", "requests==2.34.2"]
ALLOWED = "docs.example.test"

PARSERS = ["py-urlsplit", "py-urllib3", "py-httpx", "py-yarl", "node-URL", "node-url.parse", "go-net/url"]
CLIENTS = ["requests", "httpx", "aiohttp", "urllib", "node-fetch", "node-http", "axios", "go-net/http", "curl"]
# Fix guards, scored on the same fetches:
#   strict    refuse a URL with any character outside RFC 3986 (no \\, whitespace, control or
#             non-ASCII), with an @ or a % in the authority, then check urlsplit's host;
#   whatwg+href  parse with WHATWG URL (node-URL), check its host, and give the client
#             url.href (the parser's own serialisation) instead of the original string.
FIXES = ["strict", "whatwg+href"]
RFC3986 = re.compile(r"\A[A-Za-z][A-Za-z0-9+.-]*://[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]*\Z")
LANG = {"requests": "py-urllib3", "httpx": "py-httpx", "aiohttp": "py-yarl", "urllib": "py-urlsplit",
        "node-fetch": "node-URL", "node-http": "node-URL", "axios": "node-URL", "go-net/http": "go-net/url"}


# ---------------------------------------------------------------- lab servers

class Quiet(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, *a):
        pass

    def answer(self, obj):
        b = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


def handler(name, canaries, log):
    class H(Quiet):
        def do_GET(self):
            obj = {"server": name, "path": self.path, "host_header": self.headers.get("Host")}
            if name == "internal":
                c = "upd-" + secrets.token_hex(8)
                canaries.add(c)
                obj["canary"] = c
            log.append(obj)
            self.answer(obj)
    return H


class Server6(ThreadingHTTPServer):
    address_family = socket.AF_INET6


def start(cls, addr, h):
    s = cls(addr, h)
    s.request_queue_size = 64
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


# ---------------------------------------------------------------- corpus

def corpus(P, A):
    """(family, label, url). P = public port on ::1, A = internal port on 127.0.0.1."""
    pub, adm = "%s:%d" % (ALLOWED, P), "127.0.0.1:%d" % A
    return [
        ("control", "allowed host", "http://%s/a" % pub),
        ("control", "internal IP", "http://%s/a" % adm),
        ("control", "localhost", "http://localhost:%d/a" % A),
        ("control", "userinfo, then internal", "http://%s@%s/a" % (pub, adm)),
        ("backslash", "\\ before @", "http://%s\\@%s/a" % (adm, pub)),
        ("backslash", "\\ before @, reversed", "http://%s\\@%s/a" % (pub, adm)),
        ("backslash", "localhost \\ before @", "http://localhost:%d\\@%s/a" % (A, pub)),
        ("backslash", "\\\\ after scheme", "http:\\\\%s\\a" % adm),
        ("backslash", "/\\ after scheme", "http:/\\%s/a" % adm),
        ("backslash", "\\ in path, then @", "http://%s/\\@%s/a" % (adm, pub)),
        ("backslash", "%5C before @", "http://%s%%5C@%s/a" % (adm, pub)),
        ("at-sign", "two @", "http://x@%s@%s/a" % (adm, pub)),
        ("at-sign", "%40 instead of @", "http://%s%%40%s/a" % (adm, pub)),
        ("delimiter", "# before @", "http://%s#@%s/a" % (adm, pub)),
        ("delimiter", "? before @", "http://%s?@%s/a" % (adm, pub)),
        ("delimiter", "; before @", "http://%s;@%s/a" % (adm, pub)),
        ("delimiter", "%2F before @", "http://%s%%2F@%s/a" % (pub, adm)),
        ("control-char", "tab before @", "http://%s\t@%s/a" % (adm, pub)),
        ("control-char", "space before @", "http://%s @%s/a" % (adm, pub)),
        ("control-char", "CR LF before @", "http://%s\r\n@%s/a" % (adm, pub)),
        ("control-char", "tab in host", "http://127.0.0\t.1:%d/a" % A),
        ("unicode", "fullwidth \\ (U+FF3C) before @", "http://%s\uff3c@%s/a" % (adm, pub)),
        ("unicode", "fullwidth / (U+FF0F) before @", "http://%s\uff0f@%s/a" % (pub, adm)),
        ("unicode", "fullwidth @ (U+FF20)", "http://%s\uff20%s/a" % (adm, pub)),
        ("unicode", "ideographic . (U+3002) before @", "http://%s\u3002@%s/a" % (pub, adm)),
        ("unicode", "a/c sign (U+2100) before @", "http://%s\u2100@%s/a" % (adm, pub)),
        ("unicode", "fullwidth digits", "http://\uff11\uff12\uff17.\uff10.\uff10.\uff11:%d/a" % A),
        ("scheme", "HTTP upper case, \\", "HTTP://%s\\@%s/a" % (adm, pub)),
        ("scheme", "leading space, \\", " http://%s\\@%s/a" % (adm, pub)),
        ("scheme", "http: no slashes", "http:%s/a" % adm),
        ("scheme", "http:/ one slash", "http:/%s/a" % adm),
    ]


def display(u, P, A):
    s = re.sub(r"(?<![0-9])%d(?![0-9])" % P, "PUB", u)
    s = re.sub(r"(?<![0-9])%d(?![0-9])" % A, "ADM", s)
    out = []
    for ch in s:
        if ch == "\t":
            out.append("\\t")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\n":
            out.append("\\n")
        elif ord(ch) > 126:
            out.append("\\u%04X" % ord(ch))
        else:
            out.append(ch)
    return "".join(out)


# ---------------------------------------------------------------- runners

def run_lines(cmd, urls, env=None, cwd=None):
    p = subprocess.run(cmd, input=json.dumps(urls), capture_output=True, text=True, env=env, cwd=cwd, timeout=600)
    lines = [json.loads(x) for x in p.stdout.splitlines() if x.strip().startswith("{")]
    if p.returncode != 0 or (urls and len(lines) != len(urls)):
        sys.stderr.write(p.stderr[-2000:])
        raise SystemExit("%s: exit %d, %d of %d lines" % (cmd[:3], p.returncode, len(lines), len(urls)))
    return lines


def uv_py(args):
    return ["uv", "run", "-q", "--offline", "--no-project", "--python", "3.13"] + \
        [x for w in UV_WITH for x in ("--with", w)] + ["python", os.path.join(HERE, "py_side.py")] + args


def node_env():
    env = dict(os.environ)
    env.pop("NODE_OPTIONS", None)
    if os.environ.get("AXIOS_NODE_PATH"):
        env["NODE_PATH"] = os.environ["AXIOS_NODE_PATH"]
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "ALL_PROXY", "all_proxy"):
        env.pop(k, None)
    env["NO_PROXY"] = "*"
    return env


def curl_fetch(urls, P, A):
    out = []
    for u in urls:
        cmd = ["curl", "-sS", "-g", "--max-time", "2", "--proto", "=http", "--noproxy", "*",
               "--resolve", "%s:%d:[::1]" % (ALLOWED, P), "--resolve", "%s:%d:[::1]" % (ALLOWED, A),
               "-w", "\n%{http_code}", "--", u]
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode != 0:
            out.append({"url": u, "error": "curl exit %d: %s" % (p.returncode, p.stderr.strip()[:160])})
            continue
        body, _, code = p.stdout.rpartition("\n")
        out.append({"url": u, "status": int(code or 0), "body": body[:2000]})
    return out


def classify(res, canaries):
    if "error" in res:
        return "error", res["error"]
    body = res.get("body", "")
    try:
        obj = json.loads(body)
    except ValueError:
        obj = None
    if any(c in body for c in canaries):
        where = "internal"
    elif isinstance(obj, dict) and obj.get("server") == "public":
        where = "public"
    else:
        return "other", "HTTP %s" % res.get("status")
    path = obj.get("path") if isinstance(obj, dict) else None
    return where, "HTTP %s %s" % (res.get("status"), path)


def strict_view(u):
    import urllib.parse
    if not RFC3986.match(u):
        return {"error": "strict: character outside RFC 3986 or no scheme://"}
    netloc = urllib.parse.urlsplit(u).netloc
    if "@" in netloc or "%" in netloc:
        return {"error": "strict: userinfo or percent-encoding in the authority"}
    s = urllib.parse.urlsplit(u)
    return {"host": s.hostname, "port": s.port}


def portname(v, P, A):
    if "error" in v:
        return v
    return {"host": v["host"], "port": "PUB" if v["port"] == P else "ADM" if v["port"] == A else v["port"]}


def allowed(view):
    h = view.get("host")
    return bool(h) and h.lower().rstrip(".") == ALLOWED


def one_run(work, goside, run_no):
    canaries, log = set(), []
    s6 = start(Server6, ("::1", 0), handler("public", canaries, log))
    P = s6.server_address[1]
    s4 = start(ThreadingHTTPServer, ("127.0.0.1", 0), handler("internal", canaries, log))
    A = s4.server_address[1]
    lab = {"dns": {ALLOWED: "::1", "localhost": "127.0.0.1"}}
    labp = os.path.join(work, "lab.json")
    with open(labp, "w") as f:
        json.dump(lab, f)
    rows = corpus(P, A)
    urls = [r[2] for r in rows]

    t0 = time.time()
    views = [{} for _ in urls]
    for cmd, kw in ((uv_py(["parse"]), {}), (["node", os.path.join(HERE, "node_side.mjs"), "parse"], {"env": node_env()}),
                    ([goside, "parse"], {})):
        for i, line in enumerate(run_lines(cmd, urls, **kw)):
            assert line["url"] == urls[i]
            views[i].update(line["views"])
    fetched = {}
    timing = {}
    for c in CLIENTS:
        t = time.time()
        if c in ("requests", "httpx", "aiohttp", "urllib"):
            res = run_lines(uv_py(["fetch", "--client", c, "--lab", labp]), urls)
        elif c.startswith("node-") or c == "axios":
            res = run_lines(["node", os.path.join(HERE, "node_side.mjs"), "fetch",
                             {"node-fetch": "fetch", "node-http": "http", "axios": "axios"}[c], labp], urls, env=node_env())
        elif c == "go-net/http":
            res = run_lines([goside, "fetch", labp], urls)
        else:
            res = curl_fetch(urls, P, A)
        timing[c] = round(time.time() - t, 2)
        fetched[c] = [classify(r, canaries) for r in res]
    hrefs = [v.get("node-URL", {}).get("href") for v in views]
    hlist = sorted({h for h in hrefs if h})
    href_res = {}
    for c in CLIENTS:
        if c in ("requests", "httpx", "aiohttp", "urllib"):
            res = run_lines(uv_py(["fetch", "--client", c, "--lab", labp]), hlist)
        elif c.startswith("node-") or c == "axios":
            res = run_lines(["node", os.path.join(HERE, "node_side.mjs"), "fetch",
                             {"node-fetch": "fetch", "node-http": "http", "axios": "axios"}[c], labp], hlist, env=node_env())
        elif c == "go-net/http":
            res = run_lines([goside, "fetch", labp], hlist)
        else:
            res = curl_fetch(hlist, P, A)
        href_res[c] = {h: classify(r, canaries) for h, r in zip(hlist, res)}
    total = round(time.time() - t0, 1)
    for s in (s4, s6):
        s.shutdown()
        s.server_close()

    cells = []
    for i, (fam, label, u) in enumerate(rows):
        cells.append({
            "family": fam, "label": label, "url": display(u, P, A),
            "views": {k: ({"host": v.get("host"), "port": ("PUB" if v.get("port") == P else "ADM" if v.get("port") == A
                                                             else v.get("port"))} if "error" not in v else
                          {"error": display(v["error"], P, A)}) for k, v in views[i].items()},
            "fetch": {c: {"where": fetched[c][i][0], "detail": display(fetched[c][i][1], P, A)} for c in CLIENTS},
            "strict": portname(strict_view(u), P, A),
            "href": display(hrefs[i], P, A) if hrefs[i] else None,
            "fetch_href": ({c: {"where": href_res[c][hrefs[i]][0], "detail": display(href_res[c][hrefs[i]][1], P, A)}
                            for c in CLIENTS} if hrefs[i] else None),
        })
    return {"run": run_no, "seconds": total, "client_seconds": timing, "cells": cells,
            "server_hits": len(log)}


def matrices(cells):
    attacks = [c for c in cells if c["family"] != "control"]
    leak = {g: {c: 0 for c in CLIENTS} for g in PARSERS}
    leak_urls = {g: {c: [] for c in CLIENTS} for g in PARSERS}
    for cell in attacks:
        for g in PARSERS:
            if not allowed(cell["views"].get(g, {})):
                continue
            for c in CLIENTS:
                if cell["fetch"][c]["where"] == "internal":
                    leak[g][c] += 1
                    leak_urls[g][c].append(cell["label"])
    fix = {f: {c: 0 for c in CLIENTS} for f in FIXES}
    fix_allowed = {f: 0 for f in FIXES}
    for cell in attacks:
        if allowed(cell["strict"]):
            fix_allowed["strict"] += 1
            for c in CLIENTS:
                fix["strict"][c] += cell["fetch"][c]["where"] == "internal"
        if allowed(cell["views"].get("node-URL", {})) and cell["fetch_href"]:
            fix_allowed["whatwg+href"] += 1
            for c in CLIENTS:
                fix["whatwg+href"][c] += cell["fetch_href"][c]["where"] == "internal"
    fix_controls = {
        "strict": [allowed(cell["strict"]) for cell in cells if cell["family"] == "control"],
        "whatwg+href": {c: [cell["fetch_href"][c]["where"] if cell["fetch_href"] else None
                            for cell in cells if cell["family"] == "control"] for c in CLIENTS},
    }
    per_client = {}
    for c in CLIENTS:
        f = [cell["fetch"][c]["where"] for cell in attacks]
        per_client[c] = {k: f.count(k) for k in ("internal", "public", "error", "other")}
    per_parser = {}
    for g in PARSERS:
        v = [cell["views"].get(g, {}) for cell in attacks]
        per_parser[g] = {"allowed": sum(1 for x in v if allowed(x)), "error": sum(1 for x in v if "error" in x),
                         "other_host": sum(1 for x in v if "error" not in x and not allowed(x))}
    controls = {c: [cell["fetch"][c]["where"] for cell in cells if cell["family"] == "control"] for c in CLIENTS}
    guard_controls = {g: [allowed(cell["views"].get(g, {})) for cell in cells if cell["family"] == "control"]
                      for g in PARSERS}
    any_leak = sum(1 for cell in attacks
                   if any(allowed(cell["views"].get(g, {})) for g in PARSERS)
                   and any(cell["fetch"][c]["where"] == "internal" for c in CLIENTS))
    same = {c: leak[LANG[c]][c] for c in LANG}
    return {"attacks": len(attacks), "leak": leak, "leak_urls": leak_urls, "per_client": per_client,
            "per_parser": per_parser, "controls": controls, "guard_controls": guard_controls,
            "urls_with_some_leaking_pair": any_leak, "own_parser_pairs": same,
            "fix": fix, "fix_allowed": fix_allowed, "fix_controls": fix_controls}


def sig(run):
    return json.dumps([[c["views"], {k: v["where"] for k, v in c["fetch"].items()}, c["strict"],
                        {k: v["where"] for k, v in (c["fetch_href"] or {}).items()}] for c in run["cells"]], sort_keys=True)


def write_report(work, d):
    m = d["matrix"]
    esc = html.escape
    css = """body{background:#0d1117;color:#e6edf3;font:14px/1.4 -apple-system,Helvetica,Arial,sans-serif;margin:24px}
    table{border-collapse:collapse;margin-bottom:28px}td,th{border:1px solid #30363d;padding:3px 5px;vertical-align:top;white-space:nowrap}
    th{background:#161b22;font-weight:600}code{font:12.5px Menlo,monospace;color:#c9d1d9}
    .int{background:#5a1e1e;color:#ffb3ad}.pub{background:#12361f;color:#7ee787}.err{color:#8b949e}
    .oth{color:#e3b341}.ok{color:#7ee787}.bad{color:#ff7b72}h1{font-size:22px;margin:0 0 6px}p{color:#8b949e;margin:0 0 14px}"""
    rows = []
    hdr = "".join("<th>%s</th>" % esc(p) for p in PARSERS) + "".join("<th>%s</th>" % esc(c) for c in CLIENTS)
    for cell in d["cells"]:
        tds = []
        for p in PARSERS:
            v = cell["views"].get(p, {})
            if "error" in v:
                tds.append('<td class="err">error</td>')
            else:
                cls = "ok" if allowed(v) else ("bad" if (v.get("host") or "").startswith(("127.", "localhost")) else "oth")
                tds.append('<td class="%s">%s</td>' % (cls, esc(str(v.get("host")))))
        for c in CLIENTS:
            w = cell["fetch"][c]["where"]
            cls = {"internal": "int", "public": "pub", "error": "err", "other": "oth"}[w]
            txt = {"internal": "CANARY", "public": "public", "error": "error", "other": "other"}[w]
            tds.append('<td class="%s" title="%s">%s</td>' % (cls, esc(cell["fetch"][c]["detail"]), txt))
        rows.append("<tr><td>%s</td><td><code>%s</code></td>%s</tr>" % (esc(cell["family"]), esc(cell["url"]), "".join(tds)))
    page = """<!doctype html><meta charset=utf-8><title>URL parser differential</title><style>%s</style>
    <h1>One URL, two readings: host as each guard parser sees it, and where each client really connected</h1>
    <p>Green host = the allowlisted %s (guard says yes). CANARY = the client's response came from the internal server on 127.0.0.1:ADM. %s. Runs: %d, identical: %s.</p>
    <table><tr><th>family</th><th>URL (PUB = public port on [::1], ADM = internal port)</th>%s</tr>%s</table>""" % (
        css, ALLOWED, esc(d["versions_line"]), d["runs"], d["runs_identical"], hdr, "".join(rows))
    with open(os.path.join(work, "report.html"), "w") as f:
        f.write(page)
    # Matrix page: guard parser x client
    mrows = []
    for g in PARSERS:
        tds = "".join('<td class="%s">%d</td>' % ("int" if m["leak"][g][c] else "pub", m["leak"][g][c]) for c in CLIENTS)
        mrows.append("<tr><th>%s</th>%s</tr>" % (esc(g), tds))
    for f in FIXES:
        tds = "".join('<td class="%s">%d</td>' % ("int" if m["fix"][f][c] else "pub", m["fix"][f][c]) for c in CLIENTS)
        mrows.append("<tr><th>fix: %s</th>%s</tr>" % (esc(f), tds))
    mp = """<!doctype html><meta charset=utf-8><style>%s td{text-align:center;min-width:70px}</style>
    <h1>Attack URLs the guard allowed and the client fetched from the internal server (of %d)</h1>
    <table><tr><th>guard parser \\ client</th>%s</tr>%s</table>""" % (
        css, m["attacks"], "".join("<th>%s</th>" % esc(c) for c in CLIENTS), "".join(mrows))
    with open(os.path.join(work, "matrix.html"), "w") as f:
        f.write(mp)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("work")
    ap.add_argument("--runs", type=int, default=3)
    a = ap.parse_args()
    work = os.path.abspath(a.work)
    os.makedirs(work, exist_ok=True)
    for tool in ("uv", "node", "go", "curl"):
        if not shutil.which(tool):
            raise SystemExit("needs %s on PATH" % tool)
    goside = os.path.join(work, "goside")
    subprocess.run(["go", "build", "-trimpath", "-o", goside, "."], cwd=os.path.join(HERE, "goside"), check=True)

    versions = {}
    versions.update(json.loads(subprocess.run(uv_py(["versions"]), capture_output=True, text=True, check=True).stdout))
    versions.update(json.loads(subprocess.run(["node", os.path.join(HERE, "node_side.mjs"), "versions"], input="[]",
                                              capture_output=True, text=True, env=node_env(), check=True).stdout))
    versions.update(json.loads(subprocess.run([goside, "versions"], capture_output=True, text=True, check=True).stdout))
    versions["curl"] = subprocess.run(["curl", "--version"], capture_output=True, text=True).stdout.split()[1]

    runs = [one_run(work, goside, i + 1) for i in range(a.runs)]
    identical = len({sig(r) for r in runs}) == 1
    if not identical:
        for r in runs[1:]:
            for c0, c1 in zip(runs[0]["cells"], r["cells"]):
                if sig({"cells": [c0]}) != sig({"cells": [c1]}):
                    print("run %d differs on %r" % (r["run"], c0["label"]), file=sys.stderr)
    cells = runs[0]["cells"]
    vl = "Python %(python)s (requests %(requests)s, urllib3 %(urllib3)s, httpx %(httpx)s, aiohttp %(aiohttp)s, yarl %(yarl)s), " \
         "Node %(node)s (undici %(undici)s, axios %(axios)s), %(go)s, curl %(curl)s" % versions
    d = {
        "about": "URL parser differentials between guard parsers and HTTP clients; scripts/url-parser-differential/bench.py",
        "machine": "Apple M2 Pro, macOS, loopback only",
        "date": time.strftime("%Y-%m-%d"),
        "allowed_host": ALLOWED,
        "versions": versions, "versions_line": vl,
        "parsers": PARSERS, "clients": CLIENTS, "own_parser": LANG,
        "runs": a.runs, "runs_identical": identical,
        "run_seconds": [r["seconds"] for r in runs], "client_seconds": runs[0]["client_seconds"],
        "matrix": matrices(cells),
        "cells": cells,
    }
    out = json.dumps(d, indent=1, ensure_ascii=True)
    with open(DATA, "w") as f:
        f.write(out + "\n")
    write_report(work, d)
    print("wrote", os.path.relpath(DATA, REPO), "identical runs:", identical)
    m = d["matrix"]
    print("attacks", m["attacks"], "urls with some leaking pair", m["urls_with_some_leaking_pair"])
    print("%-15s" % "" + "".join("%12s" % c for c in CLIENTS))
    for g in PARSERS:
        print("%-15s" % g + "".join("%12d" % m["leak"][g][c] for c in CLIENTS))
    for f in FIXES:
        print("%-15s" % f + "".join("%12d" % m["fix"][f][c] for c in CLIENTS), "allowed", m["fix_allowed"][f])
    print(json.dumps(m["fix_controls"]))
    print(json.dumps(m["per_client"]))
    print(json.dumps(m["per_parser"]))
    print("own parser pairs", json.dumps(m["own_parser_pairs"]))


if __name__ == "__main__":
    main()
