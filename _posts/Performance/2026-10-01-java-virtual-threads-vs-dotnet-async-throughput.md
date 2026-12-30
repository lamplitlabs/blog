---
layout: post
title: "Java 21 Virtual Threads vs .NET 8 async/await: Blocking I/O Throughput, Measured"
date: 2026-10-01 00:00:00 +0200
categories: performance java
tags: java dotnet go performance benchmark virtual-threads async-await concurrency
author: manishtiwari25
description: "1,000 connections, 100 ms downstream call: virtual threads gave Java 21 3.4x the throughput of a 200-thread pool, but stayed behind Go in all nine rounds."
image:
  path: /assets/img/headers/performance/java-virtual-threads-vs-dotnet-async.webp
  alt: "Bar chart of requests per second at 1,000 connections with a 100 ms downstream call: Java 21 with 200 platform threads 1,754, Java 21 virtual threads 6,149, .NET 10 async/await 8,477, Go goroutines 9,109"
---

> **Correction, 30 December 2026.** The first version of this post had no published harness or raw data. It reported 47,300 req/s for virtual threads on Tomcat, 48,600 for .NET 8 and 49,400 for Go, and called them equal. I could not check those figures, so I removed them and measured again. Every number below comes from a [committed harness](https://github.com/lamplitlabs/blog/tree/main/scripts/http-concurrency) and its [raw rows](https://github.com/lamplitlabs/blog/tree/main/scripts/data/http-concurrency). The new test uses the JDK's own HTTP server, not Tomcat or Helidon, and a 100 ms wait instead of 20 ms. Its result differs too: Java was behind Go in every round.

JDK 21 shipped virtual threads ([JEP 444](https://openjdk.org/jeps/444)). They keep plain blocking code, but a waiting request parks a cheap virtual thread instead of an OS thread. The promise is scaling like Go's without rewriting to async. This post checks it against .NET's `async`/`await` and Go's `net/http`.

Each server has one endpoint. It calls a downstream service that waits 100 ms, then passes on the 140-byte answer. With 1,000 connections, no server can exceed 1,000 / 0.1 s = **10,000 req/s**. The closer a server gets, the less its waiting requests cost.

## The servers

**Java, platform threads and virtual threads.** The handler is the same blocking code. Only the executor changes:

```java
ExecutorService executor = virtual
    ? Executors.newVirtualThreadPerTaskExecutor()
    : Executors.newFixedThreadPool(200);

server.setExecutor(executor);
server.createContext("/wait", exchange -> {
    byte[] body = client.send(request, BodyHandlers.ofByteArray()).body(); // blocks
    // write the answer
});
```

It uses `com.sun.net.httpserver` and `java.net.http.HttpClient` from the JDK, with no framework. 200 is also Tomcat's default pool size.

**.NET, async/await.**

```csharp
app.MapGet("/wait-async", async () =>
    Results.Text(await client.GetStringAsync(downstream), "application/json"));
```

**.NET, two ways to block.** One endpoint makes a synchronous `client.Send` call. The other is sync-over-async: `client.GetStringAsync(downstream).Result`.

**Go.** `client.Get(downstream)` in a `net/http` handler, where each connection has its own goroutine.

## Results

![Three bar charts at 1,000 connections: throughput rises from 1,754 requests per second with 200 Java platform threads to 6,149 with Java 21 virtual threads and 9,109 with Go; holding a synchronized lock across the call drops Java 21 to 110 but leaves Java 27 at 7,983; p99 latency falls from 741 ms to 157 ms](/assets/img/posts/performance/java-virtual-threads-wrk-output.webp){: width="1200" height="1220" }
_Median of nine rounds, 1,000 connections, one 100 ms downstream call per request._

| Server | Req/s | p50 | p99 |
| --- | ---: | ---: | ---: |
| Java 21, 200 threads | 1,754 | 557 ms | 741 ms |
| Java 21, 1,000 threads | 3,831 | 238 ms | 514 ms |
| Java 21, virtual | 6,149 | 153 ms | 312 ms |
| Java 27, virtual | 7,766 | 119 ms | 253 ms |
| .NET 8, `await` | 8,268 | 116 ms | 192 ms |
| .NET 10, `await` | 8,477 | 114 ms | 174 ms |
| Go | 9,109 | 105 ms | 157 ms |

No request failed inside a measured window.

The machine was busy, so the servers ran one after another in every round, and the ratios below compare them within a round:

| Throughput ratio | Median | Range | Ahead |
| --- | ---: | ---: | ---: |
| Java 21 virtual / 200 threads | 3.40x | 2.68-5.01 | 9 of 9 |
| Java 21 virtual / 1,000 threads | 1.61x | 1.16-2.02 | 9 of 9 |
| Java 21 virtual / .NET 8 | 0.76x | 0.55-1.03 | 1 of 9 |
| Java 21 virtual / Go | 0.64x | 0.51-0.99 | 0 of 9 |
| Java 27 / Java 21, virtual | 1.13x | 0.87-1.48 | 8 of 9 |

**A fixed pool is capped by its size.** 200 threads that each wait 100 ms can finish at most 2,000 requests per second. The other 800 connections queue, which is why the median request took 557 ms.

**Virtual threads lift that cap without changing the handler.** They were also ahead of a pool of 1,000 platform threads in every round.

**They did not reach .NET or Go here.** Java 21 was behind Go in all nine rounds and behind .NET 8 in eight. The programming model is not the only difference: each row also includes that runtime's HTTP server and client. I did not trace which part costs Java the throughput, and Tomcat or Helidon may give another result.

**Memory differs more than throughput.** At its peak in a run, Go used 103 MB, .NET 8 315 MB, .NET 10 402 MB and Java 21 with virtual threads 606 MB (medians of nine). I left every heap setting at its default.

## Pinning: the trap in JDK 21

In JDK 21, a virtual thread that blocks inside a `synchronized` block stays pinned to its OS thread. I gave every request its own lock, so no request waited for another's, and held it across the downstream call:

| Virtual threads | Req/s | p50 | p99 |
| --- | ---: | ---: | ---: |
| Java 21, no lock | 6,149 | 153 ms | 312 ms |
| Java 21, `synchronized` | 110 | 8,832 ms | 9,278 ms |
| Java 27, no lock | 7,766 | 119 ms | 253 ms |
| Java 27, `synchronized` | 7,983 | 114 ms | 264 ms |

On Java 21 that cost a factor of 57 in the median round, and left the server far slower than the 200-thread pool. The rate fits 12 cores with one pinned carrier thread each: 12 / 0.1 s = 120 req/s. [JEP 491](https://openjdk.org/jeps/491) removed this limit in JDK 24, and Java 27 shows no loss.

The lock may sit in a library you call, so check for pinning before switching a JDK 21 service to virtual threads.

## Blocking in .NET: slow, or no answers at all

I also ran the blocking .NET endpoints for 60 s from a cold start, with all 1,000 connections arriving at once, five times each:

| Server, cold start | Answers in 60 s | First answer |
| --- | ---: | ---: |
| .NET 10, `await` | 415,199-498,002 | within 1 s |
| .NET 8, blocking `Send` | 9,960-18,773 | after 3-10 s |
| .NET 10, blocking `Send` | 11,350-19,414 | after 2-7 s |
| .NET 8, `.Result` | 0 | never |
| .NET 10, `.Result` | 0 | never |

**The `.Result` endpoint did not answer one request in a minute, in any of ten runs.** With a single connection the same .NET 10 endpoint works, at a p50 of 111 ms, so a quick manual test does not reveal the problem.

The likely reason is thread-pool starvation. Every pool thread waits for a `Task`, and that `Task` needs a pool thread to finish. The pool did grow, to about 280 OS threads in the process, but 1,000 requests were waiting to take each new one.

The `await` server was not clean from a cold start either. It answered 2,499 requests with status 500 across the five runs, about 0.1% of the total. I did not trace the cause. One blocking request on .NET 8 failed too.

## What to take from it

- **On Java with a full thread pool:** virtual threads are a small change worth measuring before a rewrite to reactive code. On JDK 21, look for pinning first.
- **On .NET with `.Result` on an I/O path:** fix that before anything else. Under a burst it can stop the service completely.
- **Choosing a runtime:** this test measures one waiting pattern on one machine. It is not a reason to change language.

## Reproduce it

```bash
python3 scripts/http-concurrency/run.py wait /tmp/http-concurrency 9
python3 scripts/http-concurrency/run.py cold /tmp/http-concurrency 5
```

It needs Go, a .NET 10 SDK, a .NET 8 runtime, JDK 21 and JDK 27. `summarise.py` in the same folder prints [the tables](https://github.com/lamplitlabs/blog/blob/main/scripts/data/http-concurrency/tables.txt).

- **Machine:** Apple M2 Pro with 12 cores, macOS 27.0.1, OpenJDK 21.0.13.1 and 27.0.1.1, .NET 8.0.14 and 10.0.10, Go 1.27.5.
- **Load:** 1,000 keep-alive connections from a Go client on the same machine. In the main test each run had a 5 s warm-up and a 10 s measured window.
- **Order:** every run started a fresh server, and the order rotated between rounds.
- **Noise:** the load average before a run had a median of 23.5 on 12 cores, and the job ran at low priority (nice 10).
- **Warm-up failures:** while 1,000 connections started at once, .NET 8 failed 764 requests over the nine rounds, .NET 10 551 and Go 416. The two Java rows with the most failures had one each.
- **The downstream:** the stub alone at 1,000 connections reached 8,694 req/s in one short check, with a p50 of 105.8 ms. The fastest rows are therefore close to what the test itself could deliver, so do not read much into the gap between Go and .NET.
- **JDK server settings:** I raised its idle-connection limit and turned on `TCP_NODELAY`. The defaults close idle connections above 200 and delay small writes.

## Related Performance posts

- [Go Goroutines vs .NET Tasks]({% post_url Performance/2026-09-30-go-vs-dotnet-goroutines-vs-tasks-concurrency-throughput %}) - the same harness with a JSON echo and a 20 ms downstream call.
- [Node.js 22 vs Deno 2 vs Bun 1.1]({% post_url Performance/2026-10-04-node-vs-deno-vs-bun-http-performance %}) - the single-threaded event-loop answer to the same question.
- [In-Process Cache vs Redis in .NET 8]({% post_url Performance/2026-09-30-dotnet-cache-latency-memory-vs-redis-hybridcache %}) - what a lookup costs once it is a cache instead of a service.
- [Java vs Kotlin for a Spring Boot Microservice](/posts/java-vs-kotlin-spring-boot-microservice/) - the language choice on top of the JVM.
