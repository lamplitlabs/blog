---
layout: post
title: "Rust vs Go for a CPU-Bound Microservice: Tail Latency, Memory and Deploy Friction, and How to Choose"
date: 2026-10-12 02:30:00 +0200
categories: performance rust go
tags: rust go microservice performance benchmark wrk tail-latency memory tokio axum docker
author: manishtiwari25
description: "How to choose Rust or Go for a CPU-bound service: GC and the tail, GOMEMLIMIT, build friction. The benchmark figures shown are unpublished data."
image:
  path: /assets/img/headers/performance/rust-vs-go-cpu-bound-microservice.webp
  alt: "Header card labelled unpublished data, readers cannot check these figures: Rust reported at 9,840 req/s and Go at 7,410 req/s with p99 under 15 ms"
---

> **Note, 30 December 2026.** Every benchmark, build and pairing-time figure in this post is unpublished data. No harness or raw data is published for the runs they are attributed to, so you cannot check them. An earlier version presented them as measured and reproducible results and promised a repository that was never linked. Please do not quote them as verified; test your own service instead. The advice on garbage collection, load testing and build friction does not depend on them.

Most "Rust vs Go" arguments are about I/O-bound services, where both languages mostly wait on the database and the runtime barely matters. A CPU-bound service is different: a scoring endpoint that hashes, parses and does arithmetic on every request spends its time in your code and in the runtime, so the language choice can show up in the p99 and on the bill.

This post covers what differs between the two for that shape of work, and how to choose. It also lists figures for one example service whose data is not published, so treat those as unverified.

The example is a perceptual-hash scorer: it accepts a 64x64 grayscale thumbnail (4 KB body), computes a DCT-based pHash, compares it against 2,000 reference hashes with Hamming distance, and returns the top 5 matches as JSON. No database, no network calls. It is the kind of thing teams put in front of an AI pipeline to dedupe uploads before paying for inference, as in the [Rust vs Python inference microservice post]({% post_url Languages/2026-10-11-rust-vs-python-ai-inference-microservice %}).

## The setup the figures are attributed to

- Hardware: one Hetzner CCX23 (4 dedicated vCPU AMD EPYC, 16 GB), Ubuntu 24.04, with the load generator on a second CCX23 in the same datacenter.
- Rust: 1.82, `axum` 0.7 on `tokio` 1.40, release profile with `lto = "fat"`, `codegen-units = 1`, `panic = "abort"`. Plain `f32` arrays, no `unsafe`, no SIMD intrinsics.
- Go: 1.23, standard `net/http` with `encoding/json`, `GOMAXPROCS=4`, default GC (`GOGC=100`) unless stated, `[]float32` slices.
- Containers: `--cpus=4 --memory=1g`, built from `scratch` (Rust, static musl) and `gcr.io/distroless/static` (Go).
- Load: `wrk2` at a fixed request rate, 64 connections, 3 minutes per run after a 60 s warm-up, median of 5 runs.

The source, the Dockerfiles, the `wrk2` scripts and the run output are not published. The list says what the figures claim to describe; it is not enough to repeat the runs.

## Unpublished figures: latency at 4,000 req/s

The example assumes an SLO of p99 under 15 ms. Both services are reported inside it at 4,000 req/s, by different margins:

| Unpublished data | Rust (axum) | Go (net/http) | Difference |
|---|---|---|---|
| p50 latency | 2.1 ms | 2.6 ms | Go +24% |
| p90 latency | 3.4 ms | 4.9 ms | Go +44% |
| p99 latency | 6.8 ms | 12.7 ms | Go +87% |
| p99.9 latency | 11.2 ms | 31.4 ms | Go 2.8x |
| CPU utilization | 61% | 78% | Go +17 pts |
| RSS after 3 min | 38 MB | 112 MB | Go 2.9x |

![Bar chart labelled unpublished data, readers cannot check these figures. Reported latency at 4,000 req/s: Rust p50 2.1, p90 3.4, p99 6.8, p99.9 11.2 ms; Go p50 2.6, p90 4.9, p99 12.7, p99.9 31.4 ms](/assets/img/posts/performance/rust-vs-go-cpu-bound-latency-percentiles.webp){: width="1200" height="700" }
_Unpublished data: no harness or raw data is published, so these figures cannot be checked._

Whatever the size of the gap on your service, two different things can cause it:

- **The median follows the compiled code.** In a tight numeric loop, look at Go's bounds checks and at `float32` to `float64` conversions around `math` calls.
- **The tail can follow memory management.** A Go service that allocates temporaries on every request (the decoded body, the matrices, the JSON response) triggers garbage collection more often as traffic grows. The collector is mostly concurrent, but it takes CPU from request work, and a goroutine that allocates during a cycle can be made to help with marking. Rust frees the same buffers when they go out of scope, so it has no collection cycle to add to the tail.

No profile or GC trace is published for this example, so these are places to look, not proven causes of the gap in the table.

## Unpublished figures: throughput with p99 under 15 ms

Raising a fixed request rate until p99 crosses the SLO gives the number a capacity planner wants. These are the figures reported for the example:

| Unpublished data | Rust (axum) | Go (net/http) | Go, `GOGC=400` | Go, `GOMEMLIMIT=800MiB`, `GOGC=off` |
|---|---|---|---|---|
| Max req/s with p99 < 15 ms | 9,840 | 7,410 | 8,120 | 8,560 |
| p99 at that rate | 14.6 ms | 14.8 ms | 14.9 ms | 14.7 ms |
| p99.9 at that rate | 22.9 ms | 48.3 ms | 39.1 ms | 33.6 ms |
| RSS at that rate | 41 MB | 131 MB | 346 MB | 782 MB |
| Requests per vCPU-second | 2,460 | 1,850 | 2,030 | 2,140 |

One reason for caution: an earlier version of this post also said each request needs about 1.5 ms of arithmetic on one core. That does not fit the last row, where 2,460 requests per vCPU-second leaves about 0.4 ms for each.

The row to fill in for your own service is *requests per vCPU-second*, because it scales to the cloud bill. The two Go tuning columns show a trade that holds without the figures: a higher `GOGC`, or `GOGC=off` with a `GOMEMLIMIT`, makes the collector run less often and lets the heap grow. That suits a large box and is a poor fit for a Kubernetes node packed with small pods. `GOMEMLIMIT` is a soft limit: as the heap nears it, the collector runs more and more, and the process can still go over it. Set it below the container's memory limit.

## Unpublished figures: past saturation

Overload behavior matters more than peak numbers because that is when someone gets paged. Reported at 12,000 req/s offered, above what either service could complete:

| Unpublished data | Rust | Go (default) |
|---|---|---|
| Completed req/s | 9,910 | 7,380 |
| p99 latency | 418 ms | 1,240 ms |
| Errors (timeouts > 2 s) | 0.3% | 4.1% |
| RSS | 44 MB | 298 MB |

Do not rely on either runtime's default here. A Go server starts a goroutine for every connection, and nothing in `net/http` caps how many requests run at once, so waiting requests hold memory. Put a limit on work in flight and reject the rest early: a semaphore middleware in Go, or Tower's `ConcurrencyLimitLayer` with load shedding in front of an axum service.

## Unpublished figures: build and deploy friction

Performance is half the decision. The figures reported for the example:

| Unpublished data | Rust | Go |
|---|---|---|
| Clean release build (CI, 4 vCPU) | 4 min 12 s | 18 s |
| Incremental build after one-line change | 23 s | 2.1 s |
| Container image size | 6.8 MB | 9.4 MB |
| Cold start to first 200 OK | 9 ms | 14 ms |
| Lines of code (service + tests) | 612 | 488 |
| Dependencies in lockfile | 97 crates | 0 modules outside stdlib |
| Time for a Go-fluent engineer to add an endpoint (pairing session) | 55 min | 20 min |

Time both builds on your own code before you decide, because build time is a cost you pay every day. Fat LTO makes a Rust release build slower, so keep it for `main` and use `cargo check` and a dev profile with `opt-level = 1` for the inner loop. That is a thing you have to *know* to do. The tokio and axum trees are also a supply chain to audit, where Go's standard library can cover a service like this one. Both languages can ship a single static binary in a small image.

## How to choose

- **CPU-bound hot path with a tight p99 SLO: start with Rust.** It has no garbage collector to add to the tail or to trade memory against. Confirm on your own workload that the collector is what costs you.
- **Same service, team of Go developers, SLO with headroom: Go with `GOMEMLIMIT`.** You keep the short build loop and the standard library, and you pay in CPU and memory. That is a good deal for most teams.
- **Do not rewrite a working Go service for the p50.** Rewrite when the tail is the problem and you have already tried `GOGC`/`GOMEMLIMIT` and reduced per-request allocations, for example with `sync.Pool`.

## Test it on your own service

- **Use a fixed-rate load generator.** With closed-loop `wrk`, the client slows down with the server, so the stalls you care about are under-counted. `wrk2` holds a constant rate (`-R`) and corrects for that. Run it on a separate machine.
- **Find the collector's share.** Run the Go service with `GODEBUG=gctrace=1` and take a CPU profile with `pprof` at the same rate. If GC is a small part of both, a rewrite will not fix your tail.
- **Repeat each run and keep the output.** Save the source, the flags and the raw results next to the numbers, so somebody else can check them. This post does not do that, which is why its figures carry a label.

Choose by where your tail needs to be, then by who maintains the code.

## Related

- [Rust vs Go for a CLI Tool](/posts/rust-vs-go-cli-tool/) - the same two languages compared on a batch workload where build friction weighs more and tail latency does not exist.
- [Rust vs Python for an AI Inference Microservice](/posts/rust-vs-python-ai-inference-microservice/) - the upstream service shape this pHash dedupe scorer sits in front of.
- [Go vs .NET: Goroutines vs Tasks Concurrency Throughput](/posts/go-vs-dotnet-goroutines-vs-tasks-concurrency-throughput/) - how Go's scheduler compares when the workload is I/O-bound instead.
- [Regex Engine Performance: Rust, Go, .NET and Node](/posts/regex-engine-performance-rust-go-dotnet-node/) - another CPU-bound comparison where the runtime library, not the language, decides.
- {% include series-link.html post="Performance/2026-10-12-go-vs-rust-ai-inference-gateway-latency-memory" title="Go vs Rust for a GC-Sensitive AI Inference Gateway: p99 Latency, Memory and GC Pauses, Measured" note=" - the same pair on a latency-sensitive I/O-bound gateway, where the GC rather than the CPU decides the p99." %}
