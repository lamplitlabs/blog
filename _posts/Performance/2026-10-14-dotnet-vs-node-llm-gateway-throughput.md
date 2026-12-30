---
layout: post
title: ".NET 9 vs Node 22 as an LLM API Gateway: Event Loop, Garbage Collection, Memory, and How to Choose"
date: 2026-10-14 03:00:00 +0200
categories: performance languages ai
tags: dotnet nodejs ai-inference gateway streaming latency memory performance benchmark enterprise-ai
author: manishtiwari25
description: "How to choose .NET 9 or Node 22 for an LLM API gateway: event loop, garbage collection, flushing, memory per core. The figures shown are unpublished data."
image:
  path: /assets/img/headers/performance/dotnet-vs-node-llm-gateway-throughput.webp
  alt: "Header card labelled unpublished data, readers cannot check these figures: added p99 latency at 3,000 requests per second reported as 6.8 ms for .NET 9 and 14.9 ms for a single Node 22 process"
---

> **Note, 30 December 2026.** Every latency, throughput, CPU, memory, start-up, image-size and effort figure in this post is unpublished data. No source, harness or raw data is published for the runs they are attributed to, so you cannot check them. An earlier version presented them as measured results, with a picture of terminal output, a monthly saving and a production decision that nothing here backs; those claims are gone. Please do not quote the figures as verified; test your own gateway instead. The advice on the event loop, allocation, flushing and memory does not depend on them.

Many teams that put an LLM behind their own API do not write the gateway in Go or Rust. They write it in whatever the product backend is already in, which often means C# or TypeScript. The gateway validates a token, picks a deployment, rewrites the request to the Azure OpenAI or vLLM wire format, and streams Server-Sent Events back. It does almost no compute, so the question is how much tail latency and memory the runtime adds for that plumbing, and how many pods you need.

This post covers where .NET and Node differ for that shape of work, and how to choose. It also lists figures for one example gateway whose data is not published, so treat those as unverified. A related post covers [Go vs Rust for an inference gateway](/posts/go-vs-rust-ai-inference-gateway-latency-memory/); its figures are unpublished data too.

## The setup the figures are attributed to

- **Shape**: HTTP/1.1 JSON in, SSE out. Each request carries a 400-token prompt and asks for 128 output tokens.
- **Logic**: JWT validation against a cached JWKS, tenant lookup in an in-process dictionary, routing by model name to one of four backend pools, per-tenant token-bucket rate limit, and a pass-through of streamed tokens with a usage counter per chunk.
- **Backend**: a stub that streams one token every 14 ms after a 90 ms first-token delay, so the gateway and not the GPU is what varies.
- **Hardware**: one 4 vCPU / 8 GB pod per gateway (AKS, Standard_D4s_v5), with the load generator on a separate node.
- **Load**: 1,000, 3,000 and 6,000 req/s open-loop with 1,500 concurrent streaming connections, then a ramp to the highest rate with p99 added latency under 25 ms.
- **Versions**: a .NET 9 minimal API on Kestrel with `System.Text.Json` and `HttpClient`; Node 22 with the built-in `http` server and `undici` for the upstream, as one process and under `cluster` with four workers.

The list says what the figures claim to describe; it is not enough to repeat the runs. It also does not add up. A stream of 128 tokens at 14 ms each, after a 90 ms wait, holds its connection for about 1.9 seconds. HTTP/1.1 carries one response at a time per connection, so 1,500 connections could complete only about 800 such requests a second, not 3,000 or more. That is one more reason not to rely on the figures, and a check worth doing on your own load plan: concurrent streams = requests per second x seconds per stream.

## Unpublished figures: added latency at 3,000 req/s

"Added" means gateway-in minus backend-out, so the backend's token delays are excluded. "Node x1" is one process, "Node x4" is `cluster` with four workers.

| Unpublished<br>data | .NET | Node<br>x1 | Node<br>x4 |
| --- | ---: | ---: | ---: |
| p50, ms | 1.6 | 2.4 | 2.1 |
| p99, ms | 6.8 | 14.9 | 9.7 |
| p99.9, ms | 18.2 | 46.3 | 23.5 |
| Max, ms | 34 | 112 | 61 |
| CPU cores | 2.1 | 1.0 | 3.3 |

![Summary card labelled unpublished data, readers cannot check these figures, and not a captured run: at 3,000 requests per second .NET 9 is reported at p99 6.8 ms and 212 MB, one Node 22 process at p99 14.9 ms and 168 MB, and four Node workers at p99 9.7 ms and 632 MB](/assets/img/posts/performance/dotnet-vs-node-llm-gateway-bench-output.webp){: width="1200" height="760" }
_Unpublished data that readers cannot check: the figures reported at 3,000 req/s, drawn as a card. It is not the output of a program. It replaces a picture of terminal output that no published run backs._

## Where the event loop costs you in Node

A Node process runs your JavaScript on one thread. Every SSE chunk of every open stream, every `JSON.parse` of a request body and every token check takes its turn there, and work that arrives in a burst waits behind whatever is already queued. The median can look healthy while the tail grows, because only some requests arrive behind a long turn. To see whether it happens to you, record `perf_hooks.monitorEventLoopDelay` next to your request latency, and use `--cpu-prof` to see what fills the loop.

`cluster` gives you one event loop per worker and so more than one core. Each worker is a separate process with its own heap and its own JWKS cache, so memory and warm-up work multiply with the number of workers.

## Where allocation costs you in .NET

.NET spreads the streams over a thread pool, so one slow request does not hold up the rest in the same way. Its tail is more likely to come from garbage: a handler that creates a `string` and a `JsonDocument` per chunk allocates on every token of every stream. Reading with `Utf8JsonReader` over the buffers from a `PipeReader` avoids most of that. `dotnet-counters` shows the allocation rate and the time spent in GC, so check those before you rewrite anything.

Then decide on the collector. Server GC, the ASP.NET Core default on a machine with more than one core, favours throughput and usually holds more memory than Workstation GC. In a small container, try both under your own load.

## Unpublished figures: throughput ceiling and memory

![Two bar charts labelled unpublished data, readers cannot check these figures: highest rate with p99 added latency under 25 ms reported as 11,200 requests per second for .NET 9 and 6,400 for four Node 22 workers, and memory at 3,000 requests per second reported as 212 MB for .NET and 168 MB for one Node process](/assets/img/posts/performance/dotnet-vs-node-llm-gateway-throughput-memory.webp){: width="1200" height="700" }
_Unpublished data that readers cannot check. Left: the highest rate reported with p99 added latency under 25 ms, with four Node workers. Right: the memory (RSS) reported at 3,000 req/s, with one Node process. No harness or raw data is published for either._

The rates in the first column are requests per second, p99 is in milliseconds and RSS in megabytes. "Max" is the highest rate reported with p99 under 25 ms: 11,200 req/s for .NET, 3,100 for one Node process and 6,400 for four workers.

| Unpublished<br>data | .NET | Node<br>x1 | Node<br>x4 |
| --- | ---: | ---: | ---: |
| p99 at 1,000 | 3.2 | 5.1 | 4.4 |
| p99 at 3,000 | 6.8 | 14.9 | 9.7 |
| p99 at 6,000 | 12.4 | - | 24.8 |
| RSS at 1,000 | 176 | 121 | 498 |
| RSS at 3,000 | 212 | 168 | 632 |
| RSS at 6,000 | 263 | - | 741 |
| RSS at max | 318 | 171 | 790 |

What holds without the figures is the shape of the memory cost. Node uses more cores by running more processes, and each one carries a full runtime. .NET uses more cores inside one process. So compare the two at the number of cores you will really give a replica, and add up the memory of all the workers. Turn a difference into pods and money only with your own rates, pod sizes and prices.

## What Node does better

- **Streaming code**: `for await (const chunk of upstream.body)` is the obvious shape for this problem, and it is short. Still check the return value of `res.write` and wait for `drain`, or a slow client fills your memory. In .NET, call `HttpResponse.BodyWriter.FlushAsync` after every event, or tokens wait in the response buffer. Unpublished effort figures for the example: 2 days in Node, 3 in .NET.
- **Cold start**: it matters if your gateway scales to zero. ReadyToRun shortens the .NET start, and Native AOT can shorten it more if your libraries support it. Unpublished figures, from container start to the first successful request: 180 ms for Node, 640 ms for .NET, 310 ms for .NET with ReadyToRun.
- **Image size**: unpublished figures for the example are 142 MB on `node:22-alpine` and 221 MB on `aspnet:9.0-alpine`. You can check the size of your own image in a minute.

## How to choose

- **Your team already ships one of the two.** Stay with it. The time a model takes to produce its first token is usually far larger than anything the gateway adds.
- **Each replica gets one core and you scale by adding replicas**, as on a small Container Apps deployment. Node fits well: one process uses the core, and there is no cluster to run.
- **Each replica gets several cores and many tenants share it.** .NET fits well: one process uses all the cores without multiplying the runtime.

Before you commit, put the busiest route of your own gateway behind a stub backend, send it your real request rate and stream length, and compare p99, p99.9, CPU and total memory. Keep the harness and the raw output, so that the next person can check the decision.

## Related

- [Go vs Rust for an AI Inference Gateway](/posts/go-vs-rust-ai-inference-gateway-latency-memory/) - how to choose between the two languages platform teams usually reach for, and what Go's GC costs. Its figures are unpublished data.
- [Go vs Node.js JSON API Throughput](/posts/go-vs-nodejs-json-api/) - Node's event loop against Go's scheduler on a plain JSON API, where the single-thread ceiling shows up the same way.
- [Java Virtual Threads vs .NET async Throughput](/posts/java-virtual-threads-vs-dotnet-async-throughput/) - how .NET's thread pool compares on a pure I/O-bound service.
- [gRPC Server-Streaming vs REST Long-Polling Latency on .NET 8](/posts/grpc-server-streaming-vs-rest-long-polling-latency-dotnet/) - the streaming-shape question that sits behind the SSE choice here. Its figures are unpublished data.
