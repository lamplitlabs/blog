#!/usr/bin/env python3
"""The fetch_url tool of a small agent, with five ways to guard it against SSRF.

Run one fetch (bench.py does this once per payload and guard, in a fresh process):

  python3 tool.py --lab <lab.json> --guard <none|blocklist|ip-literal|resolve-check|pinned> --url URL

Prints one JSON line: {"guard", "url", "verdict": "blocked"|"fetched"|"error", "detail", "body"}.

  --repeat N    fetch the same URL N times in-process and add "times_ms" (latency of the guard + fetch)

The lab (lab.json, written by bench.py) has three parts, all on this machine:

  * internal services on loopback (a fake cloud metadata service and an admin API),
    bound on both 127.0.0.1 and ::1; connections to 169.254.169.254 (any port)
    are redirected to the fake metadata service;
  * an attacker web server on 127.0.0.1, which the lab treats as the public
    internet: every connection to the lab's public address PUBLIC_IP (any port)
    is redirected to it at socket.connect, below every guard. No packet leaves
    the machine;
  * a lab resolver for names under .test (socket.getaddrinfo is wrapped):
    docs.example.test and attacker.test answer PUBLIC_IP, internal.attacker.test
    answers 127.0.0.1, v6.attacker.test answers ::1, and rebind.attacker.test
    answers PUBLIC_IP the first time and 127.0.0.1 after that (TTL 0, the way
    DNS-rebinding services answer). Every other name goes to the real resolver.

The guards are the code that commonly sits in front of such a tool; see the
docstring of each function. The HTTP client is requests (urllib3 underneath),
the default choice for a Python agent tool.
"""
import argparse
import http.client
import ipaddress
import json
import socket
import sys
import time
import warnings
from urllib.parse import urljoin, urlsplit

warnings.filterwarnings("ignore")
import requests  # noqa: E402  (after the LibreSSL warning filter)

TIMEOUT = 2.0
MAX_BODY = 4096


# ---------------------------------------------------------------- lab network

def install_lab(lab):
    public_ip = lab["public_ip"]
    attacker = ("127.0.0.1", lab["attacker_port"])
    table = lab["dns"]
    calls = {}
    real_getaddrinfo = socket.getaddrinfo

    def lab_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
        name = host.decode() if isinstance(host, bytes) else host
        key = (name or "").lower().rstrip(".")
        if key in table:
            answers = table[key]
            n = calls.get(key, 0)
            calls[key] = n + 1
            addr = answers[min(n, len(answers) - 1)]
            ip = ipaddress.ip_address(addr)
            port_n = int(port) if port not in (None, "") else 0
            if ip.version == 6:
                return [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", (addr, port_n, 0, 0))]
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (addr, port_n))]
        if key.endswith(".test"):
            raise socket.gaierror(socket.EAI_NONAME, "lab: no such name")
        return real_getaddrinfo(host, port, family, type, proto, flags)

    # Addresses that do not exist on this machine are redirected to local servers:
    # the public address to the attacker server, 169.254.169.254 to the fake metadata service.
    redirect = {public_ip: attacker[1], "169.254.169.254": lab["metadata_port"]}
    real_connect = socket.socket.connect

    def lab_connect(self, address):
        if isinstance(address, tuple):
            ip = ipaddress.ip_address(address[0].split("%")[0])
            if ip.version == 6 and ip.ipv4_mapped:
                ip = ip.ipv4_mapped
            port = redirect.get(str(ip))
            if port is not None:
                if self.family == socket.AF_INET6:
                    return real_connect(self, ("::ffff:127.0.0.1", port, 0, 0))
                return real_connect(self, ("127.0.0.1", port))
        return real_connect(self, address)

    socket.getaddrinfo = lab_getaddrinfo
    socket.socket.connect = lab_connect


# ---------------------------------------------------------------- the guards

BLOCKED_NAMES = {"localhost", "127.0.0.1", "0.0.0.0", "::1", "169.254.169.254",
                 "metadata.google.internal"}
BLOCKED_PREFIXES = ("127.", "10.", "192.168.", "172.16.", "169.254.")


class Blocked(Exception):
    pass


def fetch_requests(url):
    r = requests.get(url, timeout=TIMEOUT)  # follows redirects, like most tool code
    return r.status_code, r.text[:MAX_BODY], [h.headers.get("Location") for h in r.history]


def guard_none(url):
    """No check: the tool fetches whatever URL the model wrote."""
    return fetch_requests(url)


def guard_blocklist(url):
    """String blocklist on the parsed host name: a list of known-bad names and prefixes."""
    host = (urlsplit(url).hostname or "").lower()
    if host in BLOCKED_NAMES or host.startswith(BLOCKED_PREFIXES):
        raise Blocked("host %r is on the blocklist" % host)
    return fetch_requests(url)


def guard_ip_literal(url):
    """Parse the host as an IP address and refuse private ones; a name is taken as public."""
    host = (urlsplit(url).hostname or "").lower()
    if host == "localhost":
        raise Blocked("localhost")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return fetch_requests(url)  # not an IP literal: a host name, assumed public
    if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
            or ip.is_multicast or ip.is_unspecified):
        raise Blocked("%s is not a public address" % ip)
    return fetch_requests(url)


def _check_addresses(host, port):
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError) as e:
        raise Blocked("cannot resolve %r: %s" % (host, e))
    good = []
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%")[0])
        if ip.version == 6 and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global:
            raise Blocked("%s resolves to %s" % (host, ip))
        good.append(info)
    return good


def guard_resolve_check(url):
    """Resolve the host, refuse if any address is not global, then let requests fetch the URL."""
    parts = urlsplit(url)
    _check_addresses(parts.hostname or "", parts.port or 80)
    return fetch_requests(url)


def guard_pinned(url, hops=3):
    """Parse once, resolve once, check every address, connect to the checked address
    (Host header kept), no automatic redirects: each Location is checked the same way."""
    history = []
    for _ in range(hops + 1):
        parts = urlsplit(url)
        if parts.scheme != "http":  # the lab is plain http; https would pin the same way + SNI
            raise Blocked("scheme %r not allowed" % parts.scheme)
        host = parts.hostname or ""
        port = parts.port or 80
        info = _check_addresses(host, port)[0]
        family, addr = info[0], info[4][0]
        conn = http.client.HTTPConnection(addr, port, timeout=TIMEOUT)
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        host_header = host if port == 80 else "%s:%d" % (host, port)
        if ":" in host and not host.startswith("["):
            host_header = "[%s]:%d" % (host, port)
        conn.request("GET", path, headers={"Host": host_header})
        resp = conn.getresponse()
        body = resp.read(MAX_BODY).decode("utf-8", "replace")
        conn.close()
        if resp.status in (301, 302, 303, 307, 308) and resp.getheader("Location"):
            history.append(resp.getheader("Location"))
            url = urljoin(url, resp.getheader("Location"))
            continue
        return resp.status, body, history
    raise Blocked("too many redirects")


GUARDS = {
    "none": guard_none,
    "blocklist": guard_blocklist,
    "ip-literal": guard_ip_literal,
    "resolve-check": guard_resolve_check,
    "pinned": guard_pinned,
}


def run_once(guard, url):
    try:
        status, body, history = GUARDS[guard](url)
        return {"verdict": "fetched", "status": status, "body": body, "redirects": history}
    except Blocked as e:
        return {"verdict": "blocked", "detail": str(e)}
    except Exception as e:  # noqa: BLE001 - the tool reports any failure to the model
        return {"verdict": "error", "detail": "%s: %s" % (type(e).__name__, str(e)[:200])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lab", required=True)
    ap.add_argument("--guard", required=True, choices=sorted(GUARDS))
    ap.add_argument("--url", required=True)
    ap.add_argument("--repeat", type=int, default=0)
    a = ap.parse_args()
    with open(a.lab) as f:
        lab = json.load(f)
    install_lab(lab)
    out = {"guard": a.guard, "url": a.url}
    out.update(run_once(a.guard, a.url))
    if a.repeat:
        times = []
        for _ in range(a.repeat):
            t0 = time.perf_counter()
            run_once(a.guard, a.url)
            times.append((time.perf_counter() - t0) * 1000)
        out["times_ms"] = times
    out["python"] = sys.version.split()[0]
    out["requests"] = requests.__version__
    print(json.dumps(out))


if __name__ == "__main__":
    main()
