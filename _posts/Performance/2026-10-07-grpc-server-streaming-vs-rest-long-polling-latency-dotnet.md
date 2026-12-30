---
title: "gRPC Server-Streaming vs REST Long-Polling on .NET 8: Latency, Connections, and How to Choose"
date: 2026-10-07 08:00:00 +0200
categories: performance dotnet
tags: performance grpc rest streaming long-polling dotnet csharp aspnetcore benchmark http2
description: "How to choose gRPC streaming, long-polling or SSE to push events from .NET 8: gaps, proxies, slow clients. The latency figures shown are unpublished data."
image:
  path: /assets/img/headers/performance/grpc-streaming-vs-rest-polling-dotnet.webp
  alt: "Header card labelled unpublished data, readers cannot check these figures: p99 event latency at 5,000 clients reported as 14 ms for gRPC server-streaming, 61 ms for long-polling over HTTP/2, 148 ms over HTTP/1.1 and 412 ms for short-polling"
---

> **Note, 30 December 2026.** Every latency, throughput, CPU, memory and bandwidth figure in this post is unpublished data. No source, harness or raw data is published for the runs they are attributed to, so you cannot check them. An earlier version presented them as measured results and described a harness that readers could rerun, but nothing was ever linked. Please do not quote the figures as verified; test your own service instead. The advice on polling gaps, proxies, timeouts and slow clients does not depend on them.

The [gRPC vs REST JSON post]({% post_url Performance/2026-10-06-grpc-vs-rest-json-performance-dotnet-go %}) is about a request/response call. Server push is a different problem: "we push order status updates to thousands of clients; does gRPC streaming beat the long-polling endpoint we already have?" This post covers where the designs differ and how to choose.

## The four designs

The example service publishes `OrderStatusChanged` events. Each client follows one order.

- **gRPC server-streaming:** one call per client. The server writes to an `IServerStreamWriter<T>` as events arrive.
- **REST long-poll over HTTP/2:** `GET /orders/{id}/events?after={seq}`. The handler waits up to 30 s for the next event, then returns `200` with a batch or `204` on timeout, and the client asks again at once.
- **REST long-poll over HTTP/1.1:** the same endpoint with keep-alive clients, which use one connection for each poll in flight.
- **REST short-poll:** the same endpoint with no server-side wait, called every 250 ms.

## Unpublished figures: latency, throughput, CPU

These are reported for 5,000 clients with ten events per second each, .NET 8 and Kestrel on a 4-vCPU VM, and a load generator on a second VM.

![Table labelled unpublished data, readers cannot check these figures: gRPC server-streaming 3 ms p50, 14 ms p99, 49,900 events/s, 38% CPU, 71 bytes per event; REST long-poll HTTP/2 9 ms, 61 ms, 49,600, 57%, 412; REST long-poll HTTP/1.1 21 ms, 148 ms, 48,100, 71%, 438; REST short-poll 250 ms 131 ms, 412 ms, 47,200, 96%, 1,960](/assets/img/posts/performance/grpc-streaming-vs-rest-polling-table.webp){: width="1200" height="560" }
_Unpublished data: no harness or raw output backs this table._

What you can expect from the designs themselves, whatever the exact numbers:

1. **Long-polling has a hole in it.** Between the server returning a batch and the client's next request arriving, an event has to wait. That wait is up to a full round trip plus routing, authentication and model binding. A stream has no such gap, so the difference should show at the tail first.
2. **HTTP/1.1 long-polling is a connection problem.** Each held request occupies a connection, so 5,000 clients hold 5,000 sockets. When one process follows many orders, HTTP/2 puts those polls on a few connections. When every client is a separate device, each still needs its own.
3. **Short-polling pays for silence.** With a 250 ms interval an event waits about 125 ms on average before anyone asks for it, and each empty answer still costs a full request.

## What idle subscribers cost

Clients of a push design stay connected whether or not anything happens. The request rate at rest follows from the design, so you can work it out for your own numbers:

| Design, 5,000 idle clients | Requests per second |
|---|---|
| gRPC server-streaming | 0 |
| Long-poll, 30 s hold | 5,000 / 30 = 167 |
| Short-poll, every 250 ms | 5,000 x 4 = 20,000 |

The long-poll rate is small for the server, but every one of those requests also appears in access logs, metrics and API gateway quotas.

## Where the streaming cost hides

- **Load balancers hold streams.** A layer 7 proxy keeps a stream on one backend for as long as it lives, so a scale-out adds capacity only for new subscribers. End each stream after a few minutes and let the client reconnect, and the load spreads again.
- **Idle timeouts kill quiet streams.** A proxy may close a connection that carries nothing for a few minutes. Set Kestrel's `KeepAlivePingDelay` below the shortest idle timeout on the path, and check that your proxy counts HTTP/2 pings as activity. If it does not, send a small heartbeat message.
- **Browsers need another route.** A browser cannot make a native gRPC call. grpc-web supports server streaming but needs support on the server or a proxy. For browsers, compare long-polling with Server-Sent Events first.
- **Back-pressure is yours to handle.** `WriteAsync` waits when a client reads slowly. If one publisher loop awaits every subscriber in turn, one slow phone delays all the others. Give each subscriber its own bounded `Channel<T>` and decide what happens when it is full:

```csharp
var events = Channel.CreateBounded<OrderStatusChanged>(new BoundedChannelOptions(64)
{
    FullMode = BoundedChannelFullMode.DropOldest,  // a status update replaces the one before it
    SingleReader = true
});
```

`DropOldest` fits a status feed, where only the latest value matters. For events that must all arrive, close the stream instead and let the client resume from its last sequence number.

## How to choose

- **Service-to-service push with a latency target:** start with gRPC server-streaming. It has no polling gap and no idle requests.
- **An existing long-poll API with mixed callers:** keep it if it meets your target. Use HTTP/2 where one client process holds many polls.
- **Browser clients:** Server-Sent Events or long-polling.
- **Short-polling faster than once a second:** replace it. At rest it does the most work for the least information.

To test your own case, stamp each event when it is published, read the stamp in the client, and keep both on one machine or correct for the clock offset. Look at the p99 and at server CPU per delivered event, with as many subscribers as you expect to have.

## Related

- [gRPC vs REST JSON: What the Protocol Actually Buys You, Measured on .NET 8 and Go]({% post_url Performance/2026-10-06-grpc-vs-rest-json-performance-dotnet-go %}) - the request/response half of this topic.
- [Go Goroutines vs .NET Tasks: HTTP Concurrency Throughput, Measured]({% post_url Performance/2026-09-30-go-vs-dotnet-goroutines-vs-tasks-concurrency-throughput %}) - why a pending await costs .NET so much less than a blocked thread.
- [Java 21 Virtual Threads vs .NET 8 async/await: Blocking I/O Throughput, Measured with wrk]({% post_url Performance/2026-10-01-java-virtual-threads-vs-dotnet-async-throughput %}) - the same held-connection pattern on the JVM.
- [Cutting .NET Allocations with Span&lt;T&gt; and Memory&lt;T&gt;: Before/After BenchmarkDotNet Numbers]({% post_url Performance/2026-10-03-span-memory-allocation-reduction-dotnet %}) - the allocation discipline that keeps the per-event cost of streaming low.
