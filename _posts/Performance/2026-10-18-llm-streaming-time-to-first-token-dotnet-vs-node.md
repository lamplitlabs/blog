---
layout: post
title: "Time-to-First-Token for Streamed LLM Responses: .NET 10 vs Node 22, Measured"
date: 2026-10-18 09:00:00 +0200
categories: performance ai
tags: dotnet nodejs ai streaming time-to-first-token sse latency performance benchmark enterprise-ai
author: manishtiwari25
description: "A streaming LLM proxy at 1,000 streams added 4 ms at the median in .NET 10 and 56 to 88 ms in Node 22. Buffering the whole answer cost 1.8 s in both."
image:
  path: /assets/img/headers/performance/llm-streaming-time-to-first-token-dotnet-vs-node.webp
  alt: "Bar chart of the median delay a streaming proxy adds to the first token at 500 open streams: whole answer buffered 1,779 ms, StreamWriter without a flush 155 ms, Node 22 relaying chunk by chunk 21 ms, .NET 10 relaying chunk by chunk 3 ms"
---

> **Correction, 30 December 2026.** The first version of this post had no published harness or raw data. It reported an added p99 of 46 ms for .NET 9 and 69 ms for Node 22 at 1,500 streams, and mentioned a staging environment and an ingress. I could not check any of that, so I removed it and measured again. Every number below comes from a [committed harness](https://github.com/lamplitlabs/blog/tree/main/scripts/llm-ttft-proxy) and its [raw rows](https://github.com/lamplitlabs/blog/tree/main/scripts/data/llm-ttft-proxy), up to 1,000 streams on one Mac. The advice to flush after every event is gone too: it made no measurable difference to a plain `WriteAsync` loop.

People who use an LLM feature notice the pause before the first word. That pause is the time to first token (TTFT). Most of it belongs to the model, but a proxy between the model and the user can add to it.

This post measures only what the proxy adds, in .NET 10 and Node 22.

## What was measured

A stub plays the model. It waits 90 ms, then streams 128 tokens 14 ms apart as server-sent events, so a whole answer takes about 1.9 s. The stub stamps each event with the time it wrote it.

The proxy checks an HS256 token, parses the JSON body and relays the stream. A client keeps 100, 500 or 1,000 answers open at once. **Added TTFT** is the moment the client has the first event minus the moment the stub wrote it. All three run on the same machine and read the same clock.

## Four ways to relay a stream

**.NET, chunk by chunk.** `ResponseHeadersRead` matters: without it, `HttpClient` waits for the whole answer.

```csharp
using var response = await client.SendAsync(
    request, HttpCompletionOption.ResponseHeadersRead, ct);
ctx.Response.ContentType = "text/event-stream";
await using var body = await response.Content.ReadAsStreamAsync(ct);

var chunk = new byte[4096];
int n;
while ((n = await body.ReadAsync(chunk, ct)) > 0)
    await ctx.Response.Body.WriteAsync(chunk.AsMemory(0, n), ct);
```

**Node, chunk by chunk.** I measured the built-in `fetch`, and `node:http` with `pipe`:

```js
const answer = await fetch(upstream, { method: "POST", headers, body });
res.writeHead(200, { "content-type": "text/event-stream" });
for await (const chunk of answer.body) res.write(chunk);
res.end();
```

**Do not copy this `fetch` loop as it stands.** It is what I measured, but it ignores what `res.write` returns. The call never blocks, so when a client reads more slowly than the model writes, Node keeps the unsent chunks in memory. `false` means the queue has passed its high-water mark (64 KiB by default on Node 22), and `drain` fires once it is empty. Wait for it, and stop when the client has gone:

```js
import { once } from "node:events";

const clientGone = new AbortController();
res.once("close", () => clientGone.abort());   // register before the first await

const answer = await fetch(upstream, { method: "POST", headers, body });
res.writeHead(200, { "content-type": "text/event-stream" });
for await (const chunk of answer.body) {
  if (!res.write(chunk)) {
    await once(res, "drain", { signal: clientGone.signal }).catch(() => {});
    if (res.destroyed) break;                  // drain never fires for a client that left
  }
}
res.end();
```

The `pipe` call in the `node:http` version already pauses the upstream answer while the client is behind. The timings below come from the first loop; I did not measure the second one.

**.NET through a `StreamWriter`.** It reads the answer line by line and writes each line to a `StreamWriter`, which keeps its own buffer:

```csharp
await using var writer = new StreamWriter(ctx.Response.Body);
while (await reader.ReadLineAsync(ct) is { } line)
    await writer.WriteAsync(line + "\n");      // stays in the buffer until it is full
```

**The whole answer first.** `await answer.text()` in Node, or `SendAsync` without `ResponseHeadersRead` in .NET.

## The code shape decides the delay

At 500 open streams:

| Relay | p50 | p99 |
| --- | ---: | ---: |
| .NET, chunk by chunk | 3.1 ms | 33 ms |
| .NET, plus a flush | 2.5 ms | 33 ms |
| Node, `node:http` | 8.5 ms | 97 ms |
| Node, `fetch` | 21 ms | 127 ms |
| .NET, `StreamWriter` | 155 ms | 196 ms |
| .NET, whole answer | 1,779 ms | 1,842 ms |
| Node, whole answer | 1,791 ms | 1,881 ms |

**Waiting for the whole answer costs the whole answer.** 127 gaps of 14 ms are 1,778 ms, and that is the added delay in both runtimes. The proxy still returns correct answers and status 200, so error rates and throughput do not show the problem.

**A `StreamWriter` hides about eleven tokens.** The first event waits until later ones fill the buffer: 155 ms is about eleven gaps. If you use one, call `FlushAsync` after each event.

**An extra flush did nothing for the plain loop.** Writing to `Response.Body` with `WriteAsync` already sent each chunk. Adding `FlushAsync` changed the p50 by 0.09 ms in the median round, with no consistent direction.

## .NET against Node as streams grow

![Bar charts of added time to first token at p99 for 100, 500 and 1,000 open streams: .NET 10 adds 25, 33 and 57 ms, Node 22 with node:http 41, 97 and 277 ms, and Node 22 with fetch 56, 127 and 216 ms](/assets/img/posts/performance/llm-streaming-ttft-vs-concurrency.webp){: width="1200" height="828" }
_Median of nine rounds, one process per proxy._

| Streams | .NET 10 | Node `http` | Node `fetch` |
| --- | ---: | ---: | ---: |
| 100, p50 | 1.9 ms | 1.6 ms | 2.3 ms |
| 100, p99 | 25 ms | 41 ms | 56 ms |
| 500, p50 | 3.1 ms | 8.5 ms | 21 ms |
| 500, p99 | 33 ms | 97 ms | 127 ms |
| 1,000, p50 | 4.4 ms | 56 ms | 88 ms |
| 1,000, p99 | 57 ms | 277 ms | 216 ms |

- **At 100 streams the medians are equal** for any practical purpose. Node's tail was longer in most rounds.
- **At 500 and 1,000 streams .NET added less in all nine rounds**, at p50 and at p99, against both Node versions.
- **`node:http` had the lower median than `fetch` at 500 streams in all nine rounds.** Their p99 values changed places between rounds, so I would not choose on the tail.

Node runs its JavaScript on one thread, while .NET spreads requests over its thread pool. That fits the result, but I did not profile either proxy.

Four Node workers under `cluster` cut the `fetch` median at 1,000 streams from 88 ms to 21 ms, and were faster in every round. The p99 did not improve reliably: it was lower in five rounds of nine. Memory rose from 349 MB to 766 MB. The .NET proxy used 392 MB at that level.

## What to do with this

1. **Check the relay before you compare runtimes.** Buffering cost up to 1.8 s. Changing the runtime moved the median by less than 0.1 s.
2. **Measure TTFT from the client.** Time the first event there. A total-duration metric looks normal when a proxy buffers.
3. **Below a few hundred streams per process, keep the runtime your team knows.** The median difference at 500 streams was 5 to 18 ms, small beside a model's own first-token time.
4. **Near 1,000 streams on one process, test your own load.** This is where a single Node process fell behind here.

## Reproduce it

```bash
python3 scripts/llm-ttft-proxy/run.py /tmp/llm-ttft-proxy 9
python3 scripts/llm-ttft-proxy/summarise.py /tmp/llm-ttft-proxy
```

It needs Go, a .NET 10 SDK and Node 22. [The tables](https://github.com/lamplitlabs/blog/blob/main/scripts/data/llm-ttft-proxy/tables.txt) hold every median, range and per-round comparison.

- **Machine:** Apple M2 Pro with 12 cores, macOS 27.0.1, .NET 10.0.10, Node 22.18.0, Go 1.27.5.
- **Runs:** nine rounds in rotating order, each with a fresh proxy, a 6 s warm-up and a 12 s measured window.
- **Noise:** the load average before a run had a median of 24 on 12 cores, and the job ran at low priority (nice 10). The tails contain that noise, and an idle server should do better.
- **The harness itself:** with no proxy, the client saw the first event after 0.2 ms at the median and 19 ms at p99 with 1,000 streams.
- **Errors:** 3 failed requests in all measured windows together, one each in three different variants.
- **Not covered:** a real model, TLS, a network between the parts, or a reverse proxy in front. A reverse proxy can buffer as well, so check yours.

## Related

- [Streaming Azure OpenAI Responses in .NET](/posts/streaming-azure-openai-responses-dotnet/) - how to call and relay a streamed answer in .NET, including an `IAsyncEnumerable` handler.
- [.NET 9 vs Node 22 as an LLM API Gateway](/posts/dotnet-vs-node-llm-gateway-throughput/) - how to choose between .NET and Node on throughput, added latency and memory. Its figures are unpublished data.
- [vLLM vs TGI vs TensorRT-LLM Serving Latency](/posts/vllm-vs-tgi-vs-tensorrt-llm-serving-latency/) - the model servers whose TTFT the proxy overhead here sits on top of. Its figures are unpublished data.
- [gRPC Server-Streaming vs REST Long-Polling Latency on .NET 8](/posts/grpc-server-streaming-vs-rest-long-polling-latency-dotnet/) - the transport choice behind SSE.
