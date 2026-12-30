---
layout: post
title: "Rust Async Under Load: Tokio Backpressure in an LLM Gateway"
date: 2026-10-22
categories: performance rust
tags: rust tokio async llm gateway backpressure axum sse performance
description: "How to add backpressure to a Rust LLM gateway: bound the Tokio channel, refuse streams at admission, pick a full-queue policy. Figures are unpublished data."
image:
  path: /assets/img/headers/performance/rust-tokio-async-llm-gateway-backpressure.webp
  alt: "Header card labelled unpublished data, readers cannot check these figures: p99 added queueing delay at 4,000 SSE streams reported as 46 s for an unbounded channel, 7.3 s for a bounded one and 58 ms for a bounded one with load shedding"
---

> **Note, 30 December 2026.** Every delay and rejection figure in this post is unpublished data. No source, harness or raw data is published for the runs they are attributed to, so you cannot check them. An earlier version presented them as benchmark results from a gateway of ours, with peak traffic and users that nothing here backs; those claims are gone. Please do not quote the figures as verified; test your own gateway instead. The advice on bounded channels and load shedding does not depend on them.

Backpressure is the property you only notice when it is missing. A Rust inference gateway, like the one described in the [Go vs Rust comparison](/posts/go-vs-rust-ai-inference-gateway-latency-memory/) (its figures are unpublished data), can easily be built without it, because a natural way to wire a streaming LLM relay in Tokio is `mpsc::unbounded_channel`, and an unbounded channel never says no. When clients read slowly, the queue becomes the place where latency piles up unseen. This post shows how that fails and how to fix it. It also lists figures for one example gateway whose data is not published, so treat those as unverified.

## The workload

Take a gateway that fronts a GPU cluster and exposes one streaming endpoint per tenant. Each response is a server-sent event (SSE) stream relaying tokens from the model runner to the browser:

1. A request arrives and the gateway opens an upstream streaming call to the model runner.
2. A relay task forwards each token chunk from the upstream stream into a Tokio channel.
3. An axum handler consumes the channel and writes each chunk as an SSE event on the client socket.

Stage 2 is where backpressure lives or dies. The upstream produces at GPU speed; the client consumes at network speed. A phone on hotel Wi-Fi can fall behind, and the channel between them absorbs the difference.

The naive wiring:

```rust
use tokio::sync::mpsc;
use tokio_stream::wrappers::UnboundedReceiverStream;

let (tx, rx) = mpsc::unbounded_channel::<TokenChunk>();

tokio::spawn(async move {
    while let Some(chunk) = upstream.next().await {
        // Never blocks, never fails: the queue just grows.
        let _ = tx.send(chunk);
    }
});

let stream = UnboundedReceiverStream::new(rx);
Sse::new(stream.map(Ok::<_, Infallible>))
```

While every client keeps up, this is fine: chunks leave the channel as fast as they enter it. The number to watch is the *queueing delay*, the time a chunk spends sitting in the channel instead of moving.

## The failure mode

With a mix of fast and slow clients, the unbounded version does not fall over. It does something worse: it keeps accepting work. Memory grows with every queued chunk, and for a client that reads more slowly than the model writes, the delay grows for as long as the stream runs. That user waits, then gets text that was generated long ago. There is no error and nothing to alert on except the memory graph. Node can hide the same stall, because `res.write` keeps buffering when the caller ignores its return value.

A queue that never says no is not a buffer; it is a leak with good manners.

## The fix, in two moves

**Move one: bound the channel.** `mpsc::channel(4096)` makes `send` async: when 4,096 chunks are waiting for one slow client, the relay task suspends instead of allocating. The gateway then stops reading that response from the model runner, and flow control on the connection (TCP, or HTTP/2 per stream) slows the sender. What the runner does next is up to the runner, so check whether yours pauses, buffers or cancels. The bound caps the memory per stream, but a full queue is still a long queue: a client 4,096 chunks behind is reading old text. Pick the depth from the delay you can accept, not from a round number.

```rust
use tokio::sync::mpsc;
use tokio_stream::wrappers::ReceiverStream;

const QUEUE_DEPTH: usize = 4096;

let (tx, rx) = mpsc::channel::<TokenChunk>(QUEUE_DEPTH);

tokio::spawn(async move {
    while let Some(chunk) = upstream.next().await {
        // Suspends when the queue is full: flow control, not a pile.
        if tx.send(chunk).await.is_err() {
            break; // client disconnected, stop pulling upstream
        }
    }
});
```

**Move two: refuse work at admission.** A bounded queue slows one stream down; it does not limit how many streams you accept. Do that before a new stream enters a tenant's pool, with a semaphore and `try_acquire`:

```rust
match tenant_slots.try_acquire() {
    Ok(permit) => serve_stream(req, permit).await,
    Err(_) => (
        StatusCode::TOO_MANY_REQUESTS,
        [(header::RETRY_AFTER, "1")],
        "gateway at capacity",
    ).into_response(),
}
```

A refused client gets an immediate answer it can retry, instead of a place in a queue that nobody sees. The check has to come first: once the response has started, its status is already sent and a 429 is no longer possible. All you can do for a stream that falls too far behind is end it. Hold the permit until the stream ends, not until the handler returns; `try_acquire_owned` on an `Arc<Semaphore>` gives you a permit that can move into the stream.

The same holds for a worker pool in Go: the correct number of things in flight is the number you chose, not the number that arrived.

## Unpublished figures: queueing delay by channel type

The figures are attributed to one 4 vCPU, 8 GiB pod with a stub model runner and a closed-loop load generator that holds N SSE streams open, 15% of them throttled to 100 kb/s. They are described as the median of three 10-minute runs, with p99 taken over the gaps between chunks and given as the delay added to the upstream's own timing. That says what the figures claim to describe; it is not enough to repeat the runs.

Each row is a number of open streams. The columns are p99 added delay in milliseconds: "None" is the unbounded channel, "4,096" the channel bounded at that depth, and "Shed" the bounded channel with load shedding.

| Unpublished<br>data | None | 4,096 | Shed |
| --- | ---: | ---: | ---: |
| 500 | 41 | 38 | 39 |
| 1,000 | 220 | 96 | 87 |
| 2,000 | 4,200 | 610 | 54 |
| 4,000 | 46,000 | 7,300 | 58 |

The share of requests that the shedding variant refused is unpublished data too: 0% at 500 and 1,000 streams, 0.4% at 2,000 and 7.3% at 4,000.

![Grouped bar chart on a log scale, labelled unpublished data, readers cannot check these figures: reported p99 added queueing delay from 500 to 4,000 streams grows from 41 ms to 46 s unbounded and from 38 ms to 7.3 s bounded, and is 58 ms at 4,000 streams with load shedding](/assets/img/posts/performance/rust-tokio-async-llm-gateway-backpressure.webp){: width="1200" height="700" }
_Unpublished data that readers cannot check: p99 added queueing delay reported for each number of streams, on a log scale. No harness or raw data is published for it._

When you run your own test, include slow clients. A load generator that reads as fast as it can never fills the queue, so the test passes and the problem waits for real networks. Report the refused share next to the delay as well: shedding always makes the delay of the remaining streams look better.

## The discipline

The channel shape is a policy decision, not a performance tweak, and Tokio makes the policy explicit in the type you pick:

- **`unbounded_channel`** — you have decided that memory is the queue. Acceptable when the producer is strictly internal and rate-limited by something else (a fixed thread pool, a bounded iterator). Never acceptable at a network edge.
- **`channel(n)` with `.send().await`** — you have decided to slow the producer. Correct when the producer can afford to wait and slowness upstream is safe, as with TCP flow control here.
- **`channel(n)` with a `Semaphore` and `try_acquire` at admission** — you have decided to refuse work. Correct when a late answer is no use to the caller, as with a chat reply.
- **`channel(n)` with `try_send`** — you have decided what to do with a full queue yourself: drop the item or end the stream. For tokens, end the stream, because a gap in the text is an error the user cannot see.
- **`broadcast` with lagging receivers** — you have decided slow consumers lose messages. Right for metrics fan-out, wrong for anything a user reads.

A rule worth putting in your code review template: every channel in the gateway has a declared owner, a declared bound, and a declared policy for when it is full. Writing them down is what finds the unbounded channel in a corner nobody load-tests, such as a health check.

## Related reading

- [Go vs Rust for an AI Inference Gateway](/posts/go-vs-rust-ai-inference-gateway-latency-memory/) - how to choose the language for a gateway like this one. Its figures are unpublished data.
- [LLM Streaming: Time to First Token, .NET vs Node](/posts/llm-streaming-time-to-first-token-dotnet-vs-node/) - how buffering between the model and the user behaves in two other runtimes.
- [.NET 9 vs Node 22 as an LLM API Gateway](/posts/dotnet-vs-node-llm-gateway-throughput/) - how to choose between two other runtimes for the same job. Its figures are unpublished data.
- [Rust vs Go: CPU-Bound Microservice Performance](/posts/rust-vs-go-cpu-bound-microservice/) - how to choose when the work is computation rather than flow control. Its figures are unpublished data.
