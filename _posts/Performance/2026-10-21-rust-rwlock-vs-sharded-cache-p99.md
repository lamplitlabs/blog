---
layout: post
title: "Rust Lock Contention Under Load: When RwLock Loses to a Sharded Cache"
date: 2026-10-21 16:00:00 -0500
last_modified_at: 2026-12-29 06:00:00 +0000
categories: performance rust
tags: [rust, rwlock, mutex, sharding, lock-contention, tail-latency, benchmark, performance]
author: manishtiwari25
description: "With 12 threads hammering one Rust cache, 32 RwLock shards cut lookup p99 from 56.8 to 1.04 µs. At 500 lookups a second, the lock choice did not show."
image:
  path: /assets/img/headers/performance/rust-rwlock-vs-sharded-cache-p99.webp
  alt: "Bar chart of Rust cache lookup p99 with 12 threads flat out and 1.8% writes: one RwLock 56.8 µs, one Mutex 72.7 µs, 32 Mutex shards 23.3 µs, 32 RwLock shards 1.04 µs"
---

> **Correction, 29 December 2026.** The first version of this post reported a p99 of 89 ms for one `RwLock` and 6.2 ms for 32 `Mutex` shards, from "a 500 RPS load test". Those figures are withdrawn. The `wrk` command it showed has no rate limit, so it could not have held 500 requests a second, and no harness or raw data was kept. Every result below was measured again with code and output you can read. The advice changed too: shard with `RwLock`, not `Mutex`, and only if your threads really compete for the cache.

A shared in-memory cache in Rust usually starts as `Arc<RwLock<HashMap<K, V>>>`. Reads dominate, `RwLock` lets readers in together, and the compiler is happy. The common next step is sharding: split the map into 32 smaller maps, each with its own lock.

I measured when that step pays off on an Apple M2 Pro:

- **Threads that do nothing but use the cache:** 32 `RwLock` shards had a lookup p99 of **1.04 µs** at 12 threads, against **56.8 µs** for one `RwLock`. They also did 5.13x the operations.
- **500 lookups a second:** p99 was between 8.16 and 13.7 µs with every lock I tried. Sharding bought nothing you would notice.
- **32 `Mutex` shards**, which this post used to recommend, came second to 32 `RwLock` shards.

## The cache

The values are tool schemas, the JSON definitions an LLM gateway sends to a model, keyed by tenant:

```rust
use std::collections::HashMap;
use std::sync::{Arc, RwLock};

#[derive(Clone)]
pub struct SchemaCache {
    inner: Arc<RwLock<HashMap<String, Arc<ToolSchema>>>>,
}

impl SchemaCache {
    pub fn get(&self, tenant: &str) -> Option<Arc<ToolSchema>> {
        self.inner.read().ok()?.get(tenant).cloned()
    }

    pub fn upsert(&self, tenant: String, schema: ToolSchema) {
        if let Ok(mut map) = self.inner.write() {
            map.insert(tenant, Arc::new(schema));
        }
    }
}
```

`get()` copies an `Arc` and releases the lock at once. The benchmark fills the map with 40,000 tenants and makes 1.8% of all operations upserts.

## How it was measured

The harness is one Rust file that uses only the standard library, in `scripts/rust-lock-sharding/` of this blog's repository. It calls the cache directly, with no HTTP server in between, so the times are for the cache call alone. It has two modes:

- **Flat out:** each thread runs one operation after another, optionally with a fixed amount of busy work in between.
- **Paced:** 12 reader threads share a schedule of 500 lookups a second while another thread makes 9 upserts a second.

Each result is the median of 21 rounds. All locks ran back to back within a round, in rotating order. A ratio such as 5.13x is computed inside each round first, so it can differ from the ratio of two medians in a table.

**The machine was busy.** Its load average had a median of 15.4 before the runs, on 12 cores. Absolute numbers moved a lot between rounds, so I also say in how many rounds a result held. The toolchain was rustc 1.95.0 on macOS 27.0.1.

## Flat out: sharding wins, and RwLock shards win most

Lookup p99 in microseconds, with 1.8% writes and no pause between operations:

| Threads | One RwLock | One Mutex | 32 x Mutex | 32 x RwLock |
|---|---|---|---|---|
| 1 | 0.37 | 0.33 | 0.37 | 0.37 |
| 2 | 0.75 | 5.34 | 1.21 | 0.42 |
| 4 | 5.89 | 27.1 | 5.31 | 0.71 |
| 8 | 32.5 | 44.8 | 14.9 | 0.96 |
| 12 | **56.8** | 72.7 | 23.3 | **1.04** |
| 16 | 86.0 | 115 | 34.8 | 1.08 |

Throughput in the same runs, in million operations a second:

| Threads | One RwLock | One Mutex | 32 x Mutex | 32 x RwLock |
|---|---|---|---|---|
| 1 | 18.4 | 14.1 | 10.6 | 10.3 |
| 2 | 10.5 | 8.51 | 12.8 | 17.9 |
| 4 | 5.21 | 2.66 | 11.0 | 20.7 |
| 8 | 3.24 | 2.58 | 9.14 | 17.1 |
| 12 | 3.19 | 4.49 | 8.39 | 18.2 |
| 16 | 3.10 | 3.38 | 6.77 | 14.9 |

![Two line charts by thread count from 1 to 16. Throughput of one RwLock falls from 18.4 to 3.10 million operations a second while 32 RwLock shards rise from 10.3 to 14.9. Lookup p99 of one RwLock climbs to 86.0 µs and one Mutex to 115 µs, while 32 RwLock shards stay near 1 µs](/assets/img/posts/performance/rust-lock-sharding-threads.webp){: width="1500" height="788" }

- **One lock gets slower as you add threads.** A single `RwLock` did 18.4 million operations a second with one thread and 3.19 million with 12.
- **`RwLock` shards beat `Mutex` shards** at 12 threads in all 21 rounds, on both throughput (2.12x) and p99.
- **`Mutex` shards against one `RwLock` is less clear.** They had more throughput in 19 of 21 rounds, but the lower p99 in only 14.
- **With one thread, sharding costs you.** Picking a shard hashes the key a second time, and 32 `RwLock` shards ran at 0.57x the speed of the single lock.

## Why one RwLock slows down

Two separate things happen, and only one of them needs a writer.

**Readers compete even when nobody writes.** Taking a read lock updates a reader count inside the lock, so every core has to fetch and change the same cache line. With no upserts at all, 12 threads still managed only 3.39 million operations a second on one `RwLock`. The 32 `RwLock` shards did 21.2 million. A profile of the single lock put most of the samples in `get()` itself, not in waiting.

The first version of this post said a cache with no writers has nothing to gain from sharding. That was wrong for threads running flat out.

**A writer puts readers to sleep.** With 1.8% upserts, the top line of the same profile became `semaphore_wait_trap`: threads parked by the operating system. Lookup p99 rose from 15.1 µs without writes to 56.8 µs with them.

On macOS, Rust's `RwLock` is the standard library's own queue-based lock. The [source](https://github.com/rust-lang/rust/blob/1.95.0/library/std/src/sys/sync/rwlock/queue.rs) describes it as "writer-preferring, even if some readers may still slip through". Once a thread is queued, new readers generally queue behind it. It does not call `pthread_rwlock_rdlock`, as this post used to claim. Linux uses a different, futex-based lock, so expect other numbers there.

## At realistic rates the difference disappears

Threads in a real service do other work between two lookups. This is the lookup p99 in microseconds at 12 threads as that work grows, followed by the paced load:

| Load | One RwLock | One Mutex | 32 x Mutex | 32 x RwLock |
|---|---|---|---|---|
| No pause | 56.8 | 72.7 | 23.3 | 1.04 |
| 1 µs of work between | 54.5 | 141 | 21.5 | 1.04 |
| 10 µs of work between | 1.62 | 227 | 1.91 | 1.04 |
| 100 µs of work between | 1.08 | 122 | 1.42 | 1.21 |
| 500 lookups/s, 9 upserts/s | 12.2 | 13.7 | 10.1 | 8.16 |

![Grouped bars of lookup p99 on a log scale at 12 threads. With no pause one RwLock is at 56.8 µs and 32 RwLock shards at 1.04 µs. With 10 µs of work between operations they are at 1.62 and 1.04 µs. At 500 lookups a second all four locks are between 8.16 and 13.7 µs](/assets/img/posts/performance/rust-lock-sharding-pause.webp){: width="1500" height="788" }

With 10 µs of work between operations, one `RwLock` is within a microsecond of the shards. Only the single `Mutex` keeps a long tail.

At 500 lookups a second, a map with **no lock at all** had a p99 of 7.90 µs, so most of that time is not the lock. The threads sleep between lookups, and waking up with cold caches is the likely cost. The median upsert on the single `RwLock` took 13.3 µs. Nine of those a second leave the lock free almost all the time.

Millisecond delays did appear, but they don't point to the lock. In the worst paced round, one `RwLock` had a p99 of 10,158 µs and the `Mutex` shards had 10,224 µs. The slowest single lookup without any lock took 12,017 µs. On a machine this busy, a thread sometimes just waits for a core.

## The sharded version

```rust
use std::collections::HashMap;
use std::hash::{BuildHasher, RandomState};
use std::sync::{Arc, RwLock};

const SHARDS: usize = 32; // a power of two, so the index is a bit mask

type Shard = RwLock<HashMap<String, Arc<ToolSchema>>>;

#[derive(Clone)]
pub struct ShardedCache {
    shards: Arc<Vec<Shard>>,
    hasher: RandomState,
}

impl ShardedCache {
    pub fn new() -> Self {
        Self {
            shards: Arc::new((0..SHARDS).map(|_| Shard::default()).collect()),
            hasher: RandomState::new(),
        }
    }

    fn shard_for(&self, key: &str) -> &Shard {
        &self.shards[self.hasher.hash_one(key) as usize & (SHARDS - 1)]
    }

    pub fn get(&self, tenant: &str) -> Option<Arc<ToolSchema>> {
        self.shard_for(tenant).read().ok()?.get(tenant).cloned()
    }

    pub fn upsert(&self, tenant: String, schema: ToolSchema) {
        if let Ok(mut map) = self.shard_for(&tenant).write() {
            map.insert(tenant, Arc::new(schema));
        }
    }
}
```

If you would rather not maintain this, the `dashmap` crate is built on the same idea. I did not measure it here.

## When sharding helps less

- **One very popular key.** Sharding spreads keys, not requests for the same key. When half of all operations hit one tenant, `RwLock` shards did only 1.45x the operations of one `RwLock`, and `Mutex` shards did 0.93x.
- **Work across the whole map.** Counting, listing or clearing entries now means visiting 32 locks, and you no longer see one consistent snapshot unless you hold them all.
- **Data that rarely changes.** Consider replacing a whole `Arc<HashMap>` on each reload. I did not measure that either.

## What to do

1. **Start with one `RwLock`.** If your threads do 10 µs or more of other work per lookup, it is probably fine.
2. **Profile before you shard.** Look for time spent in the lock's own code or in threads parked on it.
3. **If the lock is the problem, use `RwLock` shards.** Then measure again with your own keys and thread count.

These results cover one laptop chip, one operating system and very short lookups. They don't tell you how your service will behave under real traffic.

## Run it yourself

```bash
bash scripts/rust-lock-sharding/measure.sh /tmp/lock-work        # about half an hour
python3 scripts/rust-lock-sharding/summarise.py /tmp/lock-work   # writes scripts/data/rust-lock-sharding/
python3 scripts/rust-lock-sharding/gen_images.py                 # draws the three charts
```

In `scripts/data/rust-lock-sharding/`, `runs.txt` has the raw line of every run and `tables.txt` has the medians, ranges and ratios quoted here.

## Related

- [Rust parking_lot vs std RwLock on macOS: Readers and Writers, Measured](/posts/rust-parking-lot-vs-std-rwlock/): swapping the lock instead of the data structure.
- [Go False Sharing and Cache-Line Padding, Measured](/posts/go-false-sharing-cache-line-padding-measured/): another case of cores competing for one cache line.
