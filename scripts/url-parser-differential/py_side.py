#!/usr/bin/env python3
"""Python side of the URL parser differential bench (run by bench.py).

    python py_side.py parse  < urls.json                 # host/port as 4 Python parsers see it
    python py_side.py fetch --client C --lab lab.json < urls.json

C is one of requests, httpx, aiohttp, urllib. Every result is one JSON line.
Needs Python 3.13 with httpx, aiohttp and requests; bench.py runs it through
`uv run --with ...` with pinned versions.

The lab resolver: socket.getaddrinfo is wrapped so the names in lab.json
(docs.example.test -> ::1, localhost -> 127.0.0.1) answer from the table and
any other name under .test fails at once. Nothing leaves the machine.
"""
import argparse
import asyncio
import json
import socket
import sys
import urllib.parse
import urllib.request
import warnings

warnings.filterwarnings("ignore")

TIMEOUT = 2.0


def short_err(e):
    s = "%s: %s" % (type(e).__name__, e)
    return s[:200]


def views(u):
    import httpx
    import urllib3
    import yarl

    def one(fn):
        try:
            h, p = fn()
            return {"host": h, "port": p}
        except Exception as e:  # noqa: BLE001 - every parser error is a result
            return {"error": short_err(e)}

    def us():
        s = urllib.parse.urlsplit(u)
        return s.hostname, s.port

    def u3():
        s = urllib3.util.parse_url(u)
        return s.host, s.port

    def hx():
        s = httpx.URL(u)
        return s.host, s.port

    def yl():
        s = yarl.URL(u)
        return s.host, s.explicit_port

    return {"py-urlsplit": one(us), "py-urllib3": one(u3), "py-httpx": one(hx), "py-yarl": one(yl)}


def install_lab(lab):
    table = lab["dns"]
    real = socket.getaddrinfo

    def lab_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
        name = host.decode() if isinstance(host, bytes) else (host or "")
        key = name.lower().rstrip(".")
        if key in table:
            addr = table[key]
            p = int(port) if port not in (None, "") else 0
            if ":" in addr:
                return [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", (addr, p, 0, 0))]
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (addr, p))]
        if key.endswith(".test"):
            raise socket.gaierror(socket.EAI_NONAME, "lab: no such .test name %r" % name)
        return real(host, port, family, type, proto, flags)

    socket.getaddrinfo = lab_getaddrinfo


def fetch_requests(u):
    import requests
    s = requests.Session()
    s.trust_env = False
    r = s.get(u, timeout=TIMEOUT, allow_redirects=False)
    return r.status_code, r.text


def fetch_httpx(u):
    import httpx
    with httpx.Client(trust_env=False, timeout=TIMEOUT, follow_redirects=False) as c:
        r = c.get(u)
        return r.status_code, r.text


def fetch_aiohttp(u):
    import aiohttp

    async def go():
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=TIMEOUT)) as s:
            async with s.get(u, allow_redirects=False) as r:
                return r.status, await r.text()
    return asyncio.run(go())


def fetch_urllib(u):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(u, timeout=TIMEOUT) as r:
        return r.status, r.read().decode("utf-8", "replace")


CLIENTS = {"requests": fetch_requests, "httpx": fetch_httpx, "aiohttp": fetch_aiohttp, "urllib": fetch_urllib}


def versions():
    import aiohttp
    import httpx
    import requests
    import urllib3
    import yarl
    return {"python": sys.version.split()[0], "requests": requests.__version__, "urllib3": urllib3.__version__,
            "httpx": httpx.__version__, "aiohttp": aiohttp.__version__, "yarl": yarl.__version__}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["parse", "fetch", "versions"])
    ap.add_argument("--client", choices=sorted(CLIENTS))
    ap.add_argument("--lab")
    a = ap.parse_args()
    if a.mode == "versions":
        print(json.dumps(versions()))
        return
    urls = json.load(sys.stdin)
    if a.mode == "parse":
        for u in urls:
            print(json.dumps({"url": u, "views": views(u)}), flush=True)
        return
    install_lab(json.load(open(a.lab)))
    fn = CLIENTS[a.client]
    for u in urls:
        try:
            status, body = fn(u)
            print(json.dumps({"url": u, "status": status, "body": body[:2000]}), flush=True)
        except Exception as e:  # noqa: BLE001
            print(json.dumps({"url": u, "error": short_err(e)}), flush=True)


if __name__ == "__main__":
    main()
