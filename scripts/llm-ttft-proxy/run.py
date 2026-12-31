#!/usr/bin/env python3
"""Measure the time to first token a streaming proxy adds. Standard library only.

  python3 scripts/llm-ttft-proxy/run.py WORKDIR [rounds]

Needs Go, a .NET 10 SDK and Node 22; set DOTNET10 and NODE22 to the binaries.
A Go stub plays the model (90 ms, then 128 tokens 14 ms apart) and stamps every
event with the time it was written. The Go client reads the first event and
subtracts. Stub, proxy and client share one Mac and one clock.

A round runs every variant once in an order that rotates. "direct" is the client
on the stub with no proxy: what the harness itself adds. Rows go to
WORKDIR/ttft.jsonl; after an interruption the script goes on with the next round.
"""
import base64, hashlib, hmac, json, os, pathlib, platform, re, subprocess, sys, time, urllib.error, urllib.request

HERE = pathlib.Path(__file__).resolve().parent
HOME = pathlib.Path.home()
DOTNET10 = os.environ.get("DOTNET10", str(HOME / ".local/share/mise/dotnet-root/dotnet"))
NODE22 = os.environ.get("NODE22", str(HOME / ".local/share/mise/installs/node/22.18.0/bin/node"))
PORT, STUB_PORT = 18580, 18590
UPSTREAM = f"http://127.0.0.1:{STUB_PORT}/v1/chat/completions"
SECRET = "bench-only-not-a-secret"
WARM, SECS = int(os.environ.get("WARM", 6)), int(os.environ.get("SECS", 12))
LEVELS = [int(n) for n in os.environ.get("LEVELS", "100,500,1000").split(",")]

b64 = lambda raw: base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def token():
    head = b64(b'{"alg":"HS256","typ":"JWT"}') + "." + b64(json.dumps({"sub": "bench", "exp": 4102444800}).encode())
    return head + "." + b64(hmac.new(SECRET.encode(), head.encode(), hashlib.sha256).digest())


def build(work):
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
    subprocess.run(["go", "build", "-trimpath", "-o", f"{work}/bin/", "./stub", "./client"], cwd=HERE, check=True)
    src = work / "dotnet-ttft"  # run.py of http-concurrency may share this WORKDIR
    src.mkdir(exist_ok=True)
    for f in ("TtftProxy.csproj", "Program.cs"):
        (src / f).write_bytes((HERE / "dotnet" / f).read_bytes())
    subprocess.run([DOTNET10, "publish", "-c", "Release", "-o", f"{work}/bin/net", "-v", "q"], cwd=src, env=env, check=True)


def variants(work):
    net = lambda mode: [DOTNET10, f"{work}/bin/net/TtftProxy.dll", "--urls", f"http://127.0.0.1:{PORT}",
                        "--upstream", UPSTREAM, "--secret", SECRET, "--relay", mode]
    node = lambda mode, *more: [NODE22, str(HERE / "proxy.mjs"), str(PORT), UPSTREAM, SECRET, mode, *more]
    out = [("direct", None, n) for n in LEVELS]
    for n in LEVELS:
        out += [("net10-write", net("write"), n), ("node22-fetch", node("fetch"), n), ("node22-http", node("http"), n)]
    n = LEVELS[1]  # the shapes that change the answer are compared at one level
    out += [("net10-write-flush", net("write-flush"), n), ("net10-stream-writer", net("stream-writer"), n),
            ("net10-whole-body", net("whole-body"), n), ("node22-whole-body", node("whole-body"), n),
            ("node22-fetch-cluster-4", node("fetch", "4"), LEVELS[-1])]
    return out


def start(cmd, port):
    env = dict(os.environ, DOTNET_EnableDiagnostics="0")
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    for _ in range(3000):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5)
        except urllib.error.HTTPError:
            return p  # any answer will do
        except OSError:
            time.sleep(0.01)
    p.kill()
    raise SystemExit(f"did not start: {cmd}")


def tree(pid):
    kids = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True).stdout.split()
    return [str(pid), *kids]


def ps(pids):
    """RSS in MB and CPU seconds, summed over a proxy and its workers."""
    rss = cpu = 0.0
    for line in subprocess.run(["ps", "-o", "rss=,time=", "-p", ",".join(pids)], capture_output=True, text=True).stdout.splitlines():
        r, t = line.split()
        seconds = 0.0
        for part in t.split(":"):
            seconds = seconds * 60 + float(part)
        rss, cpu = rss + int(r) / 1024, cpu + seconds
    return rss, cpu


def one(work, name, cmd, n, jwt):
    before = os.getloadavg()[0]
    p = start(cmd, PORT) if cmd else None
    row = {}
    try:
        port = PORT if cmd else STUB_PORT
        gen = subprocess.Popen([f"{work}/bin/client", "-addr", f"127.0.0.1:{port}", "-token", jwt, "-n", str(n),
                                "-warm", f"{WARM}s", "-d", f"{SECS}s"], stdout=subprocess.PIPE, text=True)
        assert gen.stdout.readline() == "connected\n"  # the clock starts once every connection is open
        time.sleep(WARM)
        if p:
            pids = tree(p.pid)
            t0, (_, cpu0) = time.time(), ps(pids)
            time.sleep(SECS - 1)
            rss, cpu = ps(pids)
            row = dict(cores=round((cpu - cpu0) / (time.time() - t0), 2), rss_mb=round(rss))
        out = json.loads(gen.communicate(timeout=60)[0])
    finally:
        if p:
            p.terminate()
            p.wait()
    return dict(variant=name, load=round(before, 1), **row, **out)


def main():
    work = pathlib.Path(sys.argv[1]).resolve()
    rounds = int(sys.argv[2]) if len(sys.argv) > 2 else 9
    work.mkdir(parents=True, exist_ok=True)
    build(work)
    todo, jwt, rows = variants(work), token(), work / "ttft.jsonl"
    if not rows.exists():
        first = lambda *c: subprocess.run(c, capture_output=True, text=True).stdout.splitlines()[0]
        runtimes = subprocess.run([DOTNET10, "--list-runtimes"], capture_output=True, text=True).stdout
        (work / "ttft-env.json").write_text(json.dumps({
            "date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "cpu": first("sysctl", "-n", "machdep.cpu.brand_string") + ", " + first("sysctl", "-n", "hw.ncpu") + " cores",
            "os": "macOS " + platform.mac_ver()[0], "go": first("go", "version").split()[2], "node": first(NODE22, "-v"),
            "dotnet": re.search(r"Microsoft.AspNetCore.App (10\S+)", runtimes)[1], "nice": os.nice(0),
            "first_token_ms": 90, "token_gap_ms": 14, "tokens": 128, "warm_s": WARM, "secs": SECS}, indent=1) + "\n")
    done = max((json.loads(l)["round"] for l in rows.read_text().splitlines()), default=0) if rows.exists() else 0
    stub = start([f"{work}/bin/stub", "-addr", f"127.0.0.1:{STUB_PORT}"], STUB_PORT)
    try:
        for r in range(done + 1, rounds + 1):
            k = (r - 1) * 5 % len(todo)
            block = [dict(round=r, **one(work, *v, jwt)) for v in todo[k:] + todo[:k]]
            with rows.open("a") as f:  # a round is written only when it is whole
                f.writelines(json.dumps(b) + "\n" for b in block)
            for b in block:
                print(r, b["variant"], b["streams"], "firsts", b["firsts"], "p50 %.2f p99 %.2f" % (b["p50_ms"], b["p99_ms"]),
                      "cores", b.get("cores"), "rss", b.get("rss_mb"), "load", b["load"], "err", b["errors"], b["first_error"], flush=True)
    finally:
        stub.kill()
        stub.wait()


if __name__ == "__main__":
    main()
