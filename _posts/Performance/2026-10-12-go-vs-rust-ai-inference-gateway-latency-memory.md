---
layout: post
title: "Go vs Rust for an AI Inference Gateway: GC Work, Tail Latency, Memory, and How to Choose"
date: 2026-10-12 03:00:00 +0200
categories: performance languages ai
tags: go rust ai-inference gateway batching latency garbage-collection memory performance benchmark enterprise-ai
author: manishtiwari25
description: "How to choose Go or Rust for an AI inference gateway: GC assists and the tail, GOGC, GOMEMLIMIT, cancellation. The figures shown are unpublished data."
image:
  path: /assets/img/headers/performance/go-vs-rust-ai-inference-gateway.webp
  alt: "Header card labelled unpublished data, readers cannot check these figures: added p99 latency at 3,000 requests per second reported as 9.4 ms for Go and 2.7 ms for Rust"
---

> **Note, 30 December 2026.** Every latency, garbage-collection, CPU, memory, build-time and effort figure in this post is unpublished data. No source, harness or raw data is published for the runs they are attributed to, so you cannot check them. An earlier version presented them as measured results, with a monthly saving and a production rollout that nothing here backs; those claims are gone. Please do not quote the figures as verified; test your own gateway instead. The advice on garbage collection, memory limits and cancellation does not depend on them.

An inference gateway is the thin service between your clients and the model servers: it authenticates, picks a backend (model, version, region), coalesces requests into micro-batches, and streams tokens back. It does almost no compute of its own, so it is tempting to call the language choice irrelevant. But the gateway sits on the path of every token, so any time it spends on garbage collection is added to what the model already takes.

This post covers where Go and Rust differ for that shape of work, and how to choose. It also lists figures for one example gateway whose data is not published, so treat those as unverified. A related post covers the two languages on a [CPU-bound microservice](/posts/rust-vs-go-cpu-bound-microservice/); its figures are unpublished data too.

## The setup the figures are attributed to

- **Shape**: HTTP/1.1 JSON in, Server-Sent Events out. Each request carries a 400-token prompt and asks for 128 output tokens.
- **Logic**: JWT validation (cached key set), tenant lookup, routing by model name to one of four vLLM pools, a 5 ms micro-batcher that merges up to 16 requests per pool, and fan-out of streamed tokens back to each client.
- **Backend**: a stub that streams one token every 14 ms after a 90 ms first-token delay, so the gateway and not the GPU is what varies.
- **Hardware**: one 4 vCPU / 8 GB pod per gateway (AKS, Standard_D4s_v5), with the load generator on a separate node.
- **Load**: 1,000, 3,000 and 6,000 req/s open-loop with 2,000 concurrent streaming connections.
- **Versions**: Go 1.23 with `net/http` and `encoding/json`; Rust 1.82 with `axum`, `tokio` and `serde_json`.

The list says what the figures claim to describe; it is not enough to repeat the runs. It also does not add up. A stream of 128 tokens at 14 ms each, after a 90 ms wait, holds its connection for about 1.9 seconds. HTTP/1.1 carries one response at a time per connection, so 2,000 connections could complete only about 1,060 such requests a second, not 3,000 or 6,000. That is one more reason not to rely on the figures, and a check worth doing on your own load plan: concurrent streams = requests per second x seconds per stream.

## Unpublished figures: added latency at 3,000 req/s

"Added" means gateway-in minus backend-out, so the backend's token delays are excluded.

| Unpublished data | Go 1.23 | Rust 1.82 |
| --- | ---: | ---: |
| p50 | 1.9 ms | 1.1 ms |
| p99 | 9.4 ms | 2.7 ms |
| p99.9 | 27.8 ms | 4.6 ms |
| Max | 41 ms | 9 ms |
| CPU used | 2.9 cores | 1.6 cores |

Whatever your own numbers turn out to be, compare p99 and p99.9 and not only the median. A periodic cost such as a collection cycle touches a small share of requests, so a median can hide it completely.

## Where Go's garbage collector costs you

Go's collector is concurrent and its stop-the-world phases are short, so the pause time in a `gctrace` line is often not the whole cost. The other part is the *assist* phase: when goroutines allocate faster than the background workers mark, the goroutines doing the allocating are drafted into marking. A gateway that allocates a small buffer per token on every open stream is exposed to exactly that. To see whether it happens to you, record a `runtime/trace` under load and look for mark assists inside slow requests.

Two settings trade memory for less collector work. The figures attributed to the Go gateway at 3,000 req/s are below. The columns are `GOGC=100`, `GOGC=400`, and "Off" for `GOGC=off` with `GOMEMLIMIT=6GiB`; times are in milliseconds, and "Max pause" is the longest stop-the-world pause.

| Unpublished data | 100 | 400 | Off |
| --- | ---: | ---: | ---: |
| Cycles/s | 2.3 | 0.6 | 0.1 |
| Max pause | 0.4 | 0.5 | 0.6 |
| Max assist | 3.1 | 1.2 | 0.3 |
| Added p99 | 9.4 | 5.8 | 3.9 |
| Added p99.9 | 27.8 | 12.1 | 6.3 |
| RSS, GB | 0.148 | 0.512 | 4.9 |

The direction of the trade holds without the figures. A higher `GOGC` lets the heap grow further before the next cycle, so cycles come less often and memory use goes up. With `GOGC=off`, the heap grows until it nears `GOMEMLIMIT`. That limit is soft: close to it the collector runs more and more, and the process can still go over it, so set it well below the container's memory limit.

Rust has no collector and so no equivalent table: a buffer is freed when its owner is dropped. That removes one source of tail latency, not all of them. Task scheduling, timers in the batcher and the allocator can still delay a token.

## Unpublished figures: memory under load

![Bar chart labelled unpublished data, readers cannot check these figures: reported gateway resident memory of 96, 148 and 241 MB for Go and 31, 34 and 39 MB for Rust at 1,000, 3,000 and 6,000 requests per second, and 512 MB for Go with GOGC=400 at 3,000](/assets/img/posts/performance/go-vs-rust-ai-inference-gateway-memory.webp){: width="1200" height="700" }
_Unpublished data that readers cannot check: resident set size reported for each offered rate. No harness or raw data is published for it._

| Unpublished data | Go | Rust |
| --- | ---: | ---: |
| RSS at 1,000 req/s | 96 MB | 31 MB |
| RSS at 3,000 req/s | 148 MB | 34 MB |
| RSS at 6,000 req/s | 241 MB | 39 MB |
| p99 at 1,000 req/s | 4.1 ms | 1.9 ms |
| p99 at 3,000 req/s | 9.4 ms | 2.7 ms |
| p99 at 6,000 req/s | 31.6 ms | 4.8 ms |

With `GOGC=100`, Go starts the next cycle when the heap has grown by about as much as was live after the last one, so expect it to hold more memory than the live data needs. When you test, watch CPU at the highest rate as well: once a gateway runs out of CPU, its p99 shows queueing and says little about the collector. Turn a difference into pods and money only with your own rates, pod sizes and prices.

## What Go does better

- **Time to a working build**: in Rust, expect to spend time on ownership of the shared batcher state and on cancellation when a client disconnects mid-stream. `tokio::select!` with a `CancellationToken` is a good starting point. In Go, pass the request's `context.Context` through and stop when it is done. Unpublished effort figures for the example: 3 days in Go, 7 in Rust.
- **Compile time**: Go's short builds help when you iterate all day. Unpublished figures for an incremental release build: 4 s in Go, 71 s in Rust.
- **Finding a leak**: a goroutine left behind after a disconnect shows up in the `pprof` goroutine profile, which is in the standard library. In Rust, dropping a Tokio `JoinHandle` detaches the task and nothing reports it by default; you add a tool such as `tokio-console` to see it.
- **Operational familiarity**: if your platform team already runs Go services, a Rust gateway adds a toolchain, a dependency audit step and a second set of profiler habits.

## How to choose

Start from where your latency target applies:

- **The target is on the whole request.** The model's time to first token is usually far larger than anything the gateway adds. Pick the language your team ships and debugs fastest, which for many platform teams is Go.
- **The target is on the gateway itself**, for example because the inference team and the platform team are separate. Then the collector's share of the tail counts. Try Go first with a higher `GOGC` or a `GOMEMLIMIT`, if your pods have the memory to spare.
- **Tuned Go still misses the target, or memory per pod is what limits you.** That is the case for Rust, and for the extra time it takes to build.

Before you commit, put the busiest route of your own gateway behind a stub backend, send it your real request rate and stream length, and compare p99, p99.9, CPU and memory. Keep the harness and the raw output, so that the next person can check the decision.

## Related

- [Rust vs Go for a CPU-Bound Microservice](/posts/rust-vs-go-cpu-bound-microservice/) - how to choose between the same two languages for a compute-heavy service. Its figures are unpublished data.
- [vLLM vs TGI vs TensorRT-LLM: LLM Serving Latency](/posts/vllm-vs-tgi-vs-tensorrt-llm-serving-latency/) - the model servers a gateway like this sits in front of.
- [Go vs .NET: Goroutines vs Tasks Concurrency Throughput](/posts/go-vs-dotnet-goroutines-vs-tasks-concurrency-throughput/) - how Go's scheduler and GC behave on a pure I/O-bound workload.
