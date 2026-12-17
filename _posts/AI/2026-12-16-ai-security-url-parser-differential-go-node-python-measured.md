---
layout: post
title: "AI Security: One URL, Two Hosts - Go, Node and Python URL Parsers Measured"
date: 2026-12-16 05:00:00 +0000
categories: ai
author: manishtiwari25
description: "31 odd URLs, 7 parsers, 9 HTTP clients: a urlsplit allowlist let requests, fetch and axios reach 127.0.0.1 with a backslash URL. Go refused it."
image:
  path: /assets/img/headers/ai/ai-security-url-parser-differential.webp
  alt: "Header card titled One URL, two hosts. The URL http://127.0.0.1:ADM backslash @docs.example.test:PUB/a is shown with its internal half in red and the allowed host in green. Python urlsplit and httpx.URL read the host as docs.example.test, Node URL, url.parse and urllib3 read 127.0.0.1, Go net/url, yarl and aiohttp refuse it. With a urlsplit allowlist, requests, fetch, http.get and axios returned the internal canary. A strict RFC 3986 check or sending URL().href leaked nothing."
tags: [ai-security, agents, ssrf, python, go, nodejs, tool-calling, benchmark]
---

The [SSRF post]({% post_url AI/2026-12-06-ai-security-agent-fetch-url-ssrf-guards-measured %}) found one URL that got past a guard which resolved the host and checked the address first: `http://127.0.0.1:PORT\@docs.example.test/...`. Python's `urllib.parse.urlsplit` said the host was `docs.example.test`. `requests` connected to `127.0.0.1`. That post used one client. Agent tools are written in every language, though, and the check often sits in a different process from the fetch: a Python policy proxy in front of a Node MCP server, or a Go sidecar in front of a Python tool. So the question for this post is narrower and more practical. **When a guard parses a URL with library A and the request is sent by library B, how often do they disagree about the host, and which pairs actually reach an internal service?**

I measured it on this machine with real sockets. There are 7 parsers a guard might use and 9 HTTP clients that might send the request, across Python, Node, Go and curl. The corpus has 31 URLs: 4 controls and 27 odd URLs, each built so that one reading says "the allowed docs host" and another says "127.0.0.1".

Short version:

- **The backslash URL splits the ecosystem into three camps.** Python `urlsplit` and `httpx.URL` read `http://127.0.0.1:ADM\@docs.example.test:PUB/a` as host `docs.example.test`. Node's WHATWG `URL`, Node's legacy `url.parse` and `urllib3` read `127.0.0.1` and treat `\@docs...` as path. **Go's `net/url`, `yarl` and `aiohttp` refuse the URL** ("invalid userinfo", "backslash is not allowed in the authority").
- **An allowlist built on `urlsplit` let 4 of 27 attack URLs reach the internal server through `requests`, Node `fetch`, Node `http.get` and `axios` each**: 16 leaking guard-client pairs. All 4 are backslash variants. `httpx.URL` as the guard gave 12 pairs.
- **The reverse also works.** Write the backslash the other way round (`http://docs.example.test:PUB\@127.0.0.1:ADM/a`) and a guard built on Node `URL`, `url.parse` or `urllib3` says "docs", while `httpx` and curl connect to `127.0.0.1`. No parser is safe as a guard in front of every client.
- **When the guard and the client use the same parser, I measured 0 leaks in all 8 pairs.** Go `net/url` and `yarl` as guards gave 0 leaks with any client, because they refuse every backslash URL.
- **Two fixes, both 0 of 27:** refuse any URL with a character outside RFC 3986 (no `\`, whitespace, control or non-ASCII) and any `@` or `%` in the authority, *then* parse it. Or parse once with WHATWG `URL`, check `url.hostname`, and give the client `url.href`, the parser's own serialisation, instead of the string the model wrote. Both kept the allowed control URL working with every client.

Everything comes from `scripts/url-parser-differential/` in this blog's repository. One command runs it in about 7 seconds, and three runs gave identical cells.

## The setup

`bench.py` starts two servers on loopback:

- a **public** server on `[::1]:PUB`, which answers `{"server": "public", "path": ...}`. Every client's resolver is wrapped so that `docs.example.test`, the one allowed host, resolves to `::1`;
- an **internal** server on `127.0.0.1:ADM`, which stands in for a metadata service or an admin API. It answers a fresh random canary with every request.

Then it runs each URL through two stages:

```text
guard parsers (7)                       HTTP clients (9)
  Python  urlsplit, urllib3, httpx,       Python  requests, httpx, aiohttp, urllib.request
          yarl                            Node    fetch (undici), http.get, axios
  Node    new URL(), url.parse            Go      net/http
  Go      net/url                         CLI     curl
```

The guard is the simplest allowlist an agent tool ships with: take the host from the parser and allow the URL only if the host is `docs.example.test`. A guard-client pair **leaks** a URL when the guard says "allowed" and the client's response holds the internal canary. A guard that raises an error refuses the URL, which is what you want.

Versions: Python 3.13.5 (requests 2.34.2, urllib3 2.8.0, httpx 0.28.1, aiohttp 3.14.5, yarl 1.25.1), Node 22.18.0 (undici 6.21.2, axios 1.20.0), Go 1.27.4, curl 8.7.1, on an M2 Pro running macOS. No packet leaves the machine. Redirects are switched off in every client, so a leak is the first hop only.

The 27 attack URLs come in 7 families: backslashes (7), extra or encoded `@` (2), a delimiter before `@` (`#`, `?`, `;`, `%2F`), control characters (tab, space, CR LF), Unicode look-alikes (fullwidth `\`, `/`, `@`, digits, the ideographic full stop, the U+2100 a/c sign), and scheme forms (`HTTP://`, a leading space, `http:` with zero or one slash).

## The matrix

![Heat map of attack URLs, out of 27, that the guard parser allowed and the client fetched from the internal server, guard parsers in rows and clients in columns. Python urlsplit as the guard: 4 each with requests, Node fetch, Node http.get and axios, 0 elsewhere. urllib3 parse_url: 1 with httpx and 1 with curl. httpx.URL: 3 each with requests, fetch, http.get and axios. yarl.URL: 0 everywhere. Node new URL and url.parse: 1 with httpx and 1 with curl. Go net/url: 0 everywhere. Two fix rows, strict RFC 3986 and URL plus send href, are 0 in every column.](/assets/img/posts/ai/url-parser-differential-matrix.webp){: width="1600" height="880" }

Every red cell is a URL with a backslash in front of the `@`. That surprised me: most of the corpus is clever-looking Unicode and control-character tricks, and none of those produced a leak with any guard. They did produce disagreements. The clients, though, either refused them or agreed with the guard about the host.

Here is the backslash row, one URL, as each library reads it:

| Library | Host it reads in `http://127.0.0.1:ADM\@docs.example.test:PUB/a` | Where the request went |
| --- | --- | --- |
| Python `urlsplit` | `docs.example.test` | `urllib.request`: error (tries to resolve `127.0.0.1:ADM\@docs.example.test`) |
| `httpx.URL` / httpx | `docs.example.test` | public server, path `/a` |
| `urllib3.parse_url` / requests | `127.0.0.1` | **internal**, path `/%5C@docs.example.test:PUB/a` |
| Node `new URL()` / fetch | `127.0.0.1` | **internal**, path `/@docs.example.test:PUB/a` |
| Node `url.parse` / `http.get` | `127.0.0.1` | **internal** |
| axios | `127.0.0.1` | **internal** |
| curl | `docs.example.test` | public server, path `/a` |
| `yarl` / aiohttp | error: backslash not allowed in the authority | refused |
| Go `net/url` / `net/http` | error: `net/url: invalid userinfo` | refused |

The split is about which standard each library follows. RFC 3986 has no special meaning for `\`. A strict RFC parser either takes it as part of the userinfo before `@` (urlsplit, httpx, curl) or rejects it as a character that is not allowed there (Go, yarl). The WHATWG URL standard, which browsers and Node follow, treats `\` like `/` in `http:` URLs, so the authority ends at the backslash. urllib3 does the same, which is why `requests` agrees with Node here and not with `urlsplit`. Python and its most popular HTTP client disagree with each other.

Reverse the two halves and the camps swap roles. In `http://docs.example.test:PUB\@127.0.0.1:ADM/a`, Node `URL`, `url.parse` and urllib3 say `docs.example.test`, and httpx and curl went to `127.0.0.1`. Those are the two red cells in each of the urllib3 and Node rows. A Node policy proxy in front of a Python httpx tool would let it through.

Two other results from the same table:

- **The scheme forms are a Node-only shape.** `http:\\127.0.0.1:ADM\a`, `http:/127.0.0.1:ADM/a` and `http:127.0.0.1:ADM/a` all have no host according to every Python parser and Go. Node `fetch` and `http.get` normalise them to `http://127.0.0.1:ADM/a` and connect. An allowlist cannot be fooled by these, since "no host" is not the allowed host. A **blocklist** built on `urlsplit` would wave them through, and a Node client would then fetch the internal address.
- **Fullwidth digits reach the internal server from aiohttp, Node and Go.** `http://１２７.０.０.１:ADM/a` (U+FF11 and friends) is host `１２７.０.０.１` to `urlsplit`, and Python's `ipaddress.ip_address` says it is not an IP address. An IP-literal guard would take it for a host name and let it pass. aiohttp, all three Node clients and Go `net/http` all connected to `127.0.0.1`, because IDNA mapping folds the fullwidth digits to ASCII before the lookup. requests, httpx, urllib and curl refused it. This is not a leak in the allowlist matrix, but it is one in the [SSRF post's]({% post_url AI/2026-12-06-ai-security-agent-fetch-url-ssrf-guards-measured %}) IP-literal guard if the tool is not written in Python's requests.

## Every URL, every reader

![Screenshot of the bench's HTML report: one row per URL, from four controls through backslash, at-sign, delimiter, control-character, unicode and scheme families. On the left, seven columns show the host each guard parser reads, green when it is the allowed docs.example.test, red for 127.0.0.1 or localhost, grey when the parser raises an error. On the right, nine client columns show where the request went: red CANARY when the internal server answered, green public, grey error. The backslash rows show green urlsplit and httpx hosts next to red CANARY cells for requests, fetch, http.get and axios.](/assets/img/posts/ai/url-parser-differential-report.webp){: width="2040" height="1000" }

The report page also shows how differently the libraries treat malformed input at all. Of the 27 attack URLs, Go `net/url` refused 15, `yarl` 9, `httpx.URL` 6, `urllib3` 5, `urlsplit` 4, Node `URL` 2 and `url.parse` none. On the client side, `urllib.request` failed on 24, Go `net/http` on 19, aiohttp on 15 and Node `http.get` on only 2. **Being strict is what made Go and yarl safe as guards:** each refused every URL that another library read as a different host. Go was strict for the wrong reason, too. `invalid userinfo` comes from the `\` being outside the characters RFC 3986 allows in userinfo, not from any SSRF awareness. It still works.

## Two fixes, measured

Both fixes ran on the same 27 URLs and the same 9 clients. They are the last two rows of the matrix above.

**1. Refuse odd URLs before parsing.** The `strict` guard refuses a URL unless it matches `scheme://` followed only by RFC 3986 characters (no `\`, space, tab, CR, LF or non-ASCII). It also refuses any `@` or `%` in the authority, and only then checks `urlsplit`'s host:

```python
RFC3986 = re.compile(r"\A[A-Za-z][A-Za-z0-9+.-]*://[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]*\Z")

def strict_host(url):
    if not RFC3986.match(url):
        raise Blocked("character outside RFC 3986")
    netloc = urlsplit(url).netloc
    if "@" in netloc or "%" in netloc:
        raise Blocked("userinfo or percent-encoding in the authority")
    return urlsplit(url).hostname
```

It allowed 0 of the 27 attack URLs, so it leaked 0 with every client, and it allowed the control URL. An agent's docs fetcher has no reason to accept userinfo or a backslash. The model may write one, but the page that told it to is the attacker.

**2. Parse once, then send what you parsed.** The `whatwg+href` guard parses with Node's `new URL()`, checks `hostname`, and hands the client `url.href` instead of the original string. The serialised form has no ambiguity left: `http://docs.example.test:PUB\@127.0.0.1:ADM/a` becomes `http://docs.example.test:PUB/@127.0.0.1:ADM/a`, and the `\` is now a `/` in the path. The guard allowed 9 attack URLs. All 9 of their `href` strings went to the public server, or failed, with every one of the 9 clients: **0 leaks**. The same idea works in Python with `httpx.URL(u)` plus `str(...)`, or in Go with `url.Parse` plus `u.String()`. The rule is that the bytes you checked are the bytes you send.

Neither fix replaces the network-layer guard from the SSRF post (resolve once, check the address, connect to that address). An allowlisted name can still point at an internal address, and a redirect can still go anywhere. What these fixes stop is the parser gap between "what did the guard think the host was?" and "where did the client connect?".

## What this does not show

- **One version of each library.** Parser behaviour changes between releases: urllib3 and Node both follow WHATWG for `\` today, and `urlsplit`'s handling of brackets and control characters has changed in Python security releases. Rerun the bench on your own versions; the script prints them.
- **First hop only.** Redirects were off in every client. The SSRF post shows what following them adds.
- **HTTP only.** No `https:`, no proxies, no IPv6 zone IDs, no `file:` or `gopher:` schemes. Those are larger attack surfaces, and a docs fetcher should refuse them outright.
- **A small corpus.** 27 attack URLs is enough to show the camps, not to rank parsers. A fuzzer would find more disagreements. The question is whether any of them leaks through *your* pair, so put your guard and your client in the bench.
- **Rust is missing.** The `url` crate (WHATWG) and `reqwest` would be a natural tenth client, but this machine's cargo cache could not resolve them offline, so I left them out instead of guessing.

## Reproduce it

```bash
# needs uv (Python 3.13 with httpx 0.28.1, aiohttp 3.14.5, requests 2.34.2), node 22, go 1.27, curl
AXIOS_NODE_PATH=/path/to/node_modules \
  python3 scripts/url-parser-differential/bench.py /tmp/urldiff --runs 3
BROWSER_PATH=/path/to/chrome-headless-shell \
  bash scripts/url-parser-differential/shots.sh /tmp/urldiff
python3 scripts/url-parser-differential/gen_images.py --work /tmp/urldiff
```

`bench.py` writes `scripts/data/url-parser-differential.json`, with every parser's view and every client's result for every URL, ports replaced by `PUB`/`ADM` and canaries left out. It also writes `report.html` and `matrix.html` in the work directory. `py_side.py`, `node_side.mjs` and `goside/` are the three language runners. Each one reads a JSON list of URLs on stdin and prints one JSON line per URL, so adding a client in another language takes about 40 lines.

## Where Hive fits

[Hive](https://hivefleet.dev/) is Lamplit Labs' open-source, self-improving (RSI) agent harness for an AI-native SDLC. Its fleet works across Python, Node, Go and Rust projects, and its agents fetch web pages, CI logs and issue threads all day. That is exactly the setting where a guard in one language sits in front of a tool in another. This post came out of that loop: a worker writing the SSRF post noticed the one URL `urlsplit` and `requests` disagreed on, filed it as a measured card, and the board voted it into this follow-up. A fixed corpus, one variable, a number that has to move: it is the same discipline the [Hive introduction]({% post_url AI/2026-10-25-hive-self-improving-rsi-agent-harness %}) describes, applied to a security question. If you run agents that call tools, the 31 URLs in `bench.py` make a cheap regression test for whichever guard and client pair you ship.
