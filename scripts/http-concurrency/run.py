#!/usr/bin/env python3
"""Measure the servers of two posts on one Mac. Standard library only.

  python3 scripts/http-concurrency/run.py echo WORKDIR [rounds]   Go vs .NET
  python3 scripts/http-concurrency/run.py wait WORKDIR [rounds]   Java vs .NET vs Go
  python3 scripts/http-concurrency/run.py cold WORKDIR [rounds]   .NET thread pool from a cold start, 60 s

Needs Go, a .NET 10 SDK, a .NET 8 runtime, and for `wait` JDK 21 and JDK 27.
Paths can be set with DOTNET10, DOTNET8, JAVA21 and JAVA27 (the binaries).

Every run starts a fresh server, so a thread pool always starts cold. A round
runs every variant once; the order rotates by one each round, so a busy spell of
the machine does not always hit the same variant. Rows go to WORKDIR/SUITE.jsonl
and a run that was interrupted goes on with the next round. The one-minute load
average before each run is stored with the row. summarise.py reads the rows.
"""
import json, os, pathlib, platform, re, subprocess, sys, time, urllib.request

HERE = pathlib.Path(__file__).resolve().parent
HOME = pathlib.Path.home()
DOTNET10 = os.environ.get("DOTNET10", str(HOME / ".local/share/mise/dotnet-root/dotnet"))
DOTNET8 = os.environ.get("DOTNET8", "/usr/local/share/dotnet/dotnet")
JAVA21 = os.environ.get("JAVA21", "/opt/homebrew/opt/openjdk@21/bin/java")
JAVA27 = os.environ.get("JAVA27", "/opt/homebrew/opt/openjdk/bin/java")
WAIT = {"echo": "20ms", "wait": "100ms", "cold": "100ms"}  # what the downstream stub waits
PORT, STUB_PORT = 18480, 18490
STUB = f"http://127.0.0.1:{STUB_PORT}/"
BODY = '{"id":42,"name":"meridian"}'
COLD = sys.argv[1:2] == ["cold"]
WARM, SECS = int(os.environ.get("WARM", 0 if COLD else 5)), int(os.environ.get("SECS", 60 if COLD else 10))


def build(work, suite):
    env = dict(os.environ, DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
    subprocess.run(["go", "build", "-trimpath", "-o", f"{work}/bin/", "./load", "./goserver"], cwd=HERE, check=True)
    # obj/ would land beside the sources, so build a copy.
    src = work / "dotnet"
    src.mkdir(exist_ok=True)
    for f in ("EchoApi.csproj", "Program.cs"):
        (src / f).write_bytes((HERE / "dotnet" / f).read_bytes())
    for tfm in ("net8.0", "net10.0"):
        subprocess.run([DOTNET10, "publish", "-c", "Release", "-f", tfm, "-o", f"{work}/bin/{tfm}", "-v", "q"],
                       cwd=src, env=env, check=True)
    if suite == "wait":  # the class files of 21 run on both JDKs
        subprocess.run([str(pathlib.Path(JAVA21).parent / "javac"), "--release", "21", "-d", f"{work}/bin/java",
                        str(HERE / "java/WaitServer.java")], check=True)


def servers(work):
    go = [f"{work}/bin/goserver", "-addr", f"127.0.0.1:{PORT}", "-downstream", STUB]
    net = lambda exe, tfm: [exe, f"{work}/bin/{tfm}/EchoApi.dll", "--urls", f"http://127.0.0.1:{PORT}", "--downstream", STUB]
    # The JDK server closes idle connections above 200 and leaves Nagle's algorithm on by default.
    java = lambda exe, threads, how: [exe, "-Dsun.net.httpserver.maxIdleConnections=4096",
                                      "-Dsun.net.httpserver.nodelay=true", "-cp", f"{work}/bin/java",
                                      "WaitServer", str(PORT), STUB, threads, how]
    return go, net(DOTNET8, "net8.0"), net(DOTNET10, "net10.0"), java


def variants(work, suite):
    go, net8, net10, java = servers(work)
    if suite == "echo":
        return [
            ("go-echo", go, "/echo"), ("net8-echo", net8, "/echo"), ("net10-echo", net10, "/echo"),
            ("go-wait", go, "/echo-wait"),
            ("net8-async", net8, "/echo-async"), ("net10-async", net10, "/echo-async"),
            ("net8-blocking", net8, "/echo-blocking"), ("net10-blocking", net10, "/echo-blocking"),
        ]
    if suite == "cold":
        return [("net8-sync-over-async", net8, "/wait-sync-over-async"),
                ("net10-sync-over-async", net10, "/wait-sync-over-async"),
                ("net8-blocking", net8, "/wait-blocking"), ("net10-blocking", net10, "/wait-blocking"),
                ("net10-async", net10, "/wait-async")]
    return [
        ("java21-platform-200", java(JAVA21, "platform:200", "plain"), "/wait"),
        ("java21-platform-1000", java(JAVA21, "platform:1000", "plain"), "/wait"),
        ("java21-virtual", java(JAVA21, "virtual", "plain"), "/wait"),
        ("java27-virtual", java(JAVA27, "virtual", "plain"), "/wait"),
        ("java21-virtual-synchronized", java(JAVA21, "virtual", "synchronized"), "/wait"),
        ("java27-virtual-synchronized", java(JAVA27, "virtual", "synchronized"), "/wait"),
        ("net8-async", net8, "/wait-async"), ("net10-async", net10, "/wait-async"),
        ("net10-blocking", net10, "/wait-blocking"),
        ("net10-sync-over-async", net10, "/wait-sync-over-async"),
        ("go", go, "/wait"),
    ]


def request(url, body=None):
    req = urllib.request.Request(url, data=body.encode() if body else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.read()


def start(cmd, url, body=None):
    """Start a server and return it with the milliseconds to its first answer."""
    t = time.perf_counter()
    env = dict(os.environ, DOTNET_EnableDiagnostics="0")  # a killed server would leave its debug pipes behind
    p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    while True:
        try:
            request(url, body)
            return p, (time.perf_counter() - t) * 1000
        except OSError:
            if p.poll() is not None or time.perf_counter() - t > 30:
                p.kill()
                raise SystemExit(f"server did not start: {cmd}")
            time.sleep(0.001)


def stop(p):
    p.kill()
    p.wait()


def ps(pid):
    """RSS in MB, CPU seconds and OS threads of one process."""
    rss, cpu = subprocess.run(["ps", "-o", "rss=,time=", "-p", str(pid)], capture_output=True, text=True).stdout.split()
    seconds = 0.0
    for part in cpu.split(":"):
        seconds = seconds * 60 + float(part)
    threads = len(subprocess.run(["ps", "-M", "-p", str(pid)], capture_output=True, text=True).stdout.splitlines()) - 1
    return int(rss) / 1024, seconds, threads


def load(work, path, body, conns, warm, secs, port=PORT):
    cmd = [f"{work}/bin/load", "-addr", f"127.0.0.1:{port}", "-path", path, "-c", str(conns),
           "-warm", f"{warm}s", "-d", f"{secs}s", "-expect", "meridian" if body else '"status":"ok"']
    gen = subprocess.Popen(cmd + (["-body", body] if body else []), stdout=subprocess.PIPE, text=True)
    assert gen.stdout.readline() == "connected\n"  # the clock starts once every connection is open
    return gen


def one(work, name, cmd, path, body, conns):
    before = os.getloadavg()[0]
    server, _ = start(cmd, f"http://127.0.0.1:{PORT}{path}", body)
    try:
        gen = load(work, path, body, conns, WARM, SECS)
        time.sleep(WARM)
        _, cpu0, _ = ps(server.pid)
        t0, rss, threads = time.time(), 0, 0
        while time.time() - t0 < SECS - 1:
            time.sleep(1)
            r, cpu1, n = ps(server.pid)
            t1, rss, threads = time.time(), max(rss, r), max(threads, n)
        out = json.loads(gen.communicate(timeout=60)[0])
    finally:
        stop(server)
    return dict(variant=name, load=round(before, 1), rss_mb=round(rss), threads=threads,
                cores=round((cpu1 - cpu0) / (t1 - t0), 2), **out)


def environment(work, suite):
    run = lambda *c: subprocess.run(c, capture_output=True, text=True)
    first = lambda *c: (lambda r: (r.stdout or r.stderr).splitlines()[0])(run(*c))
    runtimes = lambda exe, major: re.search(rf"Microsoft.AspNetCore.App ({major}\S+)", run(exe, "--list-runtimes").stdout)[1]
    env = {
        "date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "cpu": first("sysctl", "-n", "machdep.cpu.brand_string") + ", " + first("sysctl", "-n", "hw.ncpu") + " cores",
        "os": "macOS " + platform.mac_ver()[0], "go": first("go", "version").split()[2],
        "dotnet": [runtimes(DOTNET8, 8), runtimes(DOTNET10, 10)],
        "downstream_wait": WAIT[suite], "nice": os.nice(0),
        "warm_s": WARM, "secs": SECS, "connections": 256 if suite == "echo" else 1000,
    }
    if suite == "wait":
        env["java"] = [first(JAVA21, "-version"), first(JAVA27, "-version")]
    return env


def main():
    suite, work = sys.argv[1], pathlib.Path(sys.argv[2]).resolve()
    rounds = int(sys.argv[3]) if len(sys.argv) > 3 else 9
    work.mkdir(parents=True, exist_ok=True)
    build(work, suite)
    todo = variants(work, suite)
    body, conns = (BODY, 256) if suite == "echo" else (None, 1000)
    rows = work / f"{suite}.jsonl"
    stub, _ = start([f"{work}/bin/goserver", "-stub", WAIT[suite],
                     "-addr", f"127.0.0.1:{STUB_PORT}"], STUB)
    try:
        if not rows.exists():
            (work / f"{suite}-env.json").write_text(json.dumps(environment(work, suite), indent=1) + "\n")
            # What one request costs with nobody else around, and the start-up time.
            solo = {"stub": {}, "startup_ms": {}, "one_connection": {}}
            for c in (1, conns):  # the stub alone: how exact is its wait?
                solo["stub"][c] = json.loads(load(work, "/", None, c, 2, 5, STUB_PORT).communicate()[0])
            for name, cmd, path in [] if COLD else todo:
                times = []
                for _ in range(10):
                    p, ms = start(cmd, f"http://127.0.0.1:{PORT}{path}", body)
                    stop(p)
                    times.append(round(ms, 1))
                solo["startup_ms"][name] = times
                p, _ = start(cmd, f"http://127.0.0.1:{PORT}{path}", body)
                out = json.loads(load(work, path, body, 1, 2, 3).communicate()[0])
                stop(p)
                solo["one_connection"][name] = {k: out[k] for k in ("req_s", "p50_ms", "p99_ms")}
            (work / f"{suite}-solo.json").write_text(json.dumps(solo, indent=1) + "\n")
        done = 0
        if rows.exists():
            done = max((json.loads(l)["round"] for l in rows.read_text().splitlines()), default=0)
        for r in range(done + 1, rounds + 1):
            k = (r - 1) % len(todo)
            block = [dict(round=r, **one(work, *v, body, conns)) for v in todo[k:] + todo[:k]]
            with rows.open("a") as f:  # a round is written only when it is whole
                f.writelines(json.dumps(b) + "\n" for b in block)
            for b in block:
                print(r, b["variant"], round(b["req_s"]), "req/s p50", b["p50_ms"], "p99", b["p99_ms"],
                      "threads", b["threads"], "rss", b["rss_mb"], "cores", b["cores"], "load", b["load"],
                      "err", b["errors"], "early", b["warmup_errors"], b["first_error"], flush=True)
    finally:
        stop(stub)


if __name__ == "__main__":
    main()
