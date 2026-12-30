---
layout: post
title: "Go Goroutines vs .NET Tasks: HTTP Concurrency Throughput, Measured"
date: 2026-09-30 00:00:00 +0200
categories: performance dotnet
tags: go dotnet performance benchmark concurrency goroutines async thread-pool
author: manishtiwari25
description: "One JSON echo API in Go and .NET at 256 connections. The two were too close to separate, but a blocking downstream call cut .NET's throughput about 9x."
image:
  path: /assets/img/headers/performance/go-vs-dotnet-concurrency-throughput.webp
  alt: "Bar chart of requests per second with a 20 ms downstream call at 256 connections: Go with blocking code 8,466, .NET 10 with await 8,658, .NET 10 with a blocking call 837"
---

> **Correction, 30 December 2026.** The first version of this post had no published harness or raw data. It reported 186,400 req/s for Go, 171,200 for .NET 8 and 24,700 for .NET with `Thread.Sleep`. I could not check those figures, so I removed them and measured again. Every number below comes from a [committed harness](https://github.com/lamplitlabs/blog/tree/main/scripts/http-concurrency) and its [raw rows](https://github.com/lamplitlabs/blog/tree/main/scripts/data/http-concurrency). The claim that Go is 9% faster on a plain echo is gone: the new runs do not show it. The cost of blocking a .NET request thread is confirmed.

"Go handles thousands of goroutines, .NET needs a thread pool" comes up in many design reviews. This post tests it on an HTTP JSON echo endpoint: parse a small body, encode it again, return it.

Each server has a second endpoint that also calls a downstream service, which answers after 20 ms. That is where the two concurrency models differ, because a request spends nearly all its time waiting.

## The two servers

**Go, standard library only.** `net/http` runs each connection in its own goroutine. The handler is plain blocking code:

```go
// The default transport keeps only 2 idle connections per host.
client := &http.Client{Transport: &http.Transport{MaxIdleConns: 4096, MaxIdleConnsPerHost: 4096}}

http.HandleFunc("/echo-wait", func(w http.ResponseWriter, r *http.Request) {
	var in req
	if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
		http.Error(w, err.Error(), http.StatusBadRequest)
		return
	}
	res, err := client.Get(downstream) // parks the goroutine, not the OS thread
	if err != nil {
		http.Error(w, err.Error(), http.StatusBadGateway)
		return
	}
	defer res.Body.Close()
	io.Copy(io.Discard, res.Body)
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(in)
})
```

**.NET Minimal API.** The same work, once with `await` and once with a synchronous call:

```csharp
app.MapPost("/echo", (Req r) => Results.Json(r));

app.MapPost("/echo-async", async (Req r) =>
{
    await client.GetStringAsync(downstream);   // the thread goes back to the pool
    return Results.Json(r);
});

app.MapPost("/echo-blocking", (Req r) =>
{
    using var response = client.Send(new HttpRequestMessage(HttpMethod.Get, downstream));
    using var reader = new StreamReader(response.Content.ReadAsStream());
    reader.ReadToEnd();                        // the pool thread waits for the socket
    return Results.Json(r);
});
```

The .NET project uses the Web SDK defaults, so server GC and tiered PGO are on. The snippets are shortened; the harness holds the full programs.

## Results

![Two bar charts for an echo with a 20 ms downstream call at 256 connections: Go, .NET 8 await and .NET 10 await all reach about 8,200 to 8,700 requests per second, while both blocking .NET versions stay near 840 with a p99 latency around 500 ms](/assets/img/posts/performance/go-vs-dotnet-wrk-output.webp){: width="1200" height="826" }
_Median of nine rounds. The await versions and Go are level; the blocking versions are not._

| Server | Req/s | p50 | p99 |
| --- | ---: | ---: | ---: |
| Go, echo | 49,897 | 1.99 ms | 51.6 ms |
| .NET 8, echo | 60,341 | 2.25 ms | 37.5 ms |
| .NET 10, echo | 69,436 | 2.23 ms | 30.2 ms |
| Go, 20 ms call | 8,466 | 24.4 ms | 84.2 ms |
| .NET 8, `await` | 8,243 | 26.0 ms | 73.0 ms |
| .NET 10, `await` | 8,658 | 26.4 ms | 81.6 ms |
| .NET 8, blocking | 842 | 297 ms | 518 ms |
| .NET 10, blocking | 837 | 292 ms | 477 ms |

No request failed inside a measured window. During warm-up, 69 requests to the `await` versions failed (44 on .NET 8, 25 on .NET 10).

The machine was busy with other work, so the same server varied a lot: Go's plain echo ranged from 43,479 to 83,492 req/s between rounds. Comparing two medians is therefore weak evidence. The table below compares servers inside each round, where they ran minutes apart.

| Throughput ratio | Median | Range | Ahead |
| --- | ---: | ---: | ---: |
| .NET 10 / Go, echo | 1.07x | 0.84-1.87 | 6 of 9 |
| .NET 10 / Go, call | 0.91x | 0.73-1.37 | 4 of 9 |
| .NET 10 `await` / blocking | 9.43x | 8.07-11.64 | 9 of 9 |
| .NET 8 `await` / blocking | 9.77x | 7.61-13.00 | 9 of 9 |

**On the plain echo, there is no winner here.** .NET 10 was ahead in six rounds and Go in three. That does not support choosing either language for speed.

**With the downstream call, the two models scale the same way.** 256 connections that each wait at least 20 ms cannot exceed 12,800 req/s. Go and both `await` versions reached about two thirds of that. A parked goroutine and an awaiting `Task` both free the OS thread.

**Blocking the request thread is the difference that matters.** It cost .NET about nine tenths of its throughput in every round, and the median request took about 0.3 s instead of 26 ms. The server was not short of CPU: it used 0.17 cores. It was short of threads, because each waiting request held one. The .NET thread pool starts with about one thread per core and adds more slowly.

The Go handler also reads as blocking code, but the runtime parks the goroutine and reuses its thread. Go makes the cheap behaviour the default. In .NET you get it only if nobody makes a synchronous call in the request path.

## Memory and startup

| Server, plain echo | Memory (RSS) | First answer |
| --- | ---: | ---: |
| Go | 31 MB | 12 ms |
| .NET 8 | 218 MB | 283 ms |
| .NET 10 | 225 MB | 283 ms |

Memory is the highest value seen during each loaded run (median of nine), and .NET used about seven times as much as Go in the median round. Server GC trades memory for throughput, so a .NET service with workstation GC may use less; I did not test that. First answer is the median of ten starts, from launching the process to its first response.

## When Go's model is worth it

- **The codebase calls libraries without async APIs.** One synchronous call in a hot path produces the blocking rows above.
- **Many small instances share a machine.** The memory gap repeats for each one.
- **Startup time is on the path**, as with scale-to-zero services.

## When it is not

- **You already have an async-clean .NET codebase.** These runs give no throughput reason to rewrite it.
- **The time goes into the database.** Then a [query shape fix]({% post_url Performance/2026-10-05-ef-core-query-performance-dotnet %}) is the better place to start.
- **You can catch blocking calls in the build.** The `Microsoft.VisualStudio.Threading.Analyzers` package flags `.Result` and `.Wait()`.

## Reproducing

```bash
python3 scripts/http-concurrency/run.py echo /tmp/http-concurrency 9
```

It needs Go, a .NET 10 SDK and a .NET 8 runtime. `summarise.py` in the same folder prints [the tables](https://github.com/lamplitlabs/blog/blob/main/scripts/data/http-concurrency/tables.txt).

- **Machine:** Apple M2 Pro with 12 cores, macOS 27.0.1, Go 1.27.5, .NET 8.0.14 and 10.0.10.
- **Load:** 256 keep-alive connections from a small Go client on the same machine. Each run had a 5 s warm-up and a 10 s measured window.
- **Order:** every run started a fresh server, and the order rotated between rounds.
- **Noise:** the load average before a run had a median of 29 on 12 cores, and the job ran at low priority (nice 10). An idle machine will give higher absolute numbers and shorter tails.
- **The downstream:** it waits on a spinning clock because macOS timers fire late under load. With the stub alone at 256 connections, its p50 was 20.9 ms and its p99 was 76.7 ms. So much of the p99 in the call rows comes from the busy machine, not from the server under test.
- **Limits:** one machine and one payload size, with the client competing for the same cores.

## Related Performance posts

- [Node vs Deno vs Bun HTTP Performance]({% post_url Performance/2026-10-04-node-vs-deno-vs-bun-http-performance %}) - the HTTP throughput question for three JavaScript runtimes.
- [Cutting .NET Allocations with Span&lt;T&gt; and Memory&lt;T&gt;]({% post_url Performance/2026-10-03-span-memory-allocation-reduction-dotnet %}) - where the per-request allocation gap on the .NET side comes from.
- [System.Text.Json Source Generators vs Newtonsoft.Json]({% post_url Performance/2026-10-06-dotnet-json-serialization-performance %}) - how to shave the serialization step this echo endpoint spends most of its time in.
- [Go vs Node.js for a Small JSON API](/posts/go-vs-nodejs-json-api/) - the same Go HTTP stack against Node.js, with build, deploy and day-two costs included.
- [Java 21 Virtual Threads vs .NET 8 async/await: Blocking I/O Throughput](/posts/java-virtual-threads-vs-dotnet-async-throughput/) - the same blocking-I/O throughput question with Java's virtual threads in place of goroutines.
