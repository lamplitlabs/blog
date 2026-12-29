---
layout: post
title: "Rust parking_lot vs std RwLock on macOS: Readers and Writers, Measured"
date: 2026-10-25
categories: performance rust
tags: [rust, parking_lot, rwlock, concurrency, benchmark, performance]
author: manishtiwari25
description: "parking_lot vs std RwLock on an Apple M2 Pro: 1.87x the reads at 8 busy threads, shorter writer waits, a longer p99.9, no throughput gain on a quiet lock."
image:
  path: /assets/img/headers/performance/rust-parking-lot-vs-std-rwlock.webp
  alt: "Bar chart of two Rust locks with 8 busy reader threads on an Apple M2 Pro. Reads per second: std 4.12 million, parking_lot 9.48 million. Median wait of a writer that comes once a millisecond: std 42.5 µs, parking_lot 1.58 µs"
---

> **Correction, 29 December 2026.** The first version of this post reported a large p99 and throughput win on x86-64 Linux and a production story to go with it. No harness or raw data was kept for any of it, so those figures and the story are withdrawn. It also blamed `pthread_rwlock_rdlock`, which Rust's Linux `RwLock` had stopped using long before the version it named. Everything below was measured again, on macOS, with code and output you can read.

Swapping `std::sync::RwLock` for `parking_lot::RwLock` is a small edit, and it is often recommended as a free speedup. I measured it on an Apple M2 Pro with Rust 1.95.0 and `parking_lot` 0.12.5:

- **Threads that hammer the lock:** at 8 readers `parking_lot` did **1.87x** the reads of `std` and won all 21 rounds.
- **A writer among those readers:** its median wait was **1.58 µs** with `parking_lot` and **42.5 µs** with `std`.
- **The far tail went the other way:** at 8 readers the p99.9 of a read was **62.2 µs** with `parking_lot` and **27.6 µs** with `std`.
- **Threads with other work to do:** with 10 µs of work between lookups, throughput was the same.

These results are for macOS. Linux uses a different `std` lock, so do not carry the numbers over.

## What I measured

The data is a snapshot of 200 feature flags in a `HashMap`, behind one lock. Each reader thread loops: take the read lock, look up one flag, release. A second variant only loads one integer under the lock, which leaves almost nothing but the cost of the lock.

```rust
// std: a panic while writing poisons the lock, so read() returns a Result
let on = flags.read().unwrap().get(key).map(|f| f.on);

// parking_lot: no poisoning, read() returns the guard
let on = flags.read().get(key).map(|f| f.on);
```

Three things about the method affect how to read the numbers:

- **The host was busy.** The load average before a run had a median of 19.1 on 12 cores, and the job ran at nice 10. So both locks ran back to back in each of 21 rounds, in rotating order. A ratio below is the median of the per-round ratios. It can differ from the ratio of the two medians beside it.
- **The clock ticks every 41 ns.** One `Instant::now()` took about 50 ns. A p50 of 42 ns therefore means "one tick", and differences of a tick or two mean nothing.
- **Timing changes the load.** Throughput comes from a phase without clock reads around the lock. The percentiles come from a second phase that times every operation.

## Readers only

![Two bar charts of million reads per second for std and parking_lot RwLock at 1, 2, 4, 8 and 16 reader threads. Empty critical section: std 59.9, 19.7, 11.0, 4.11, 3.76; parking_lot 138.1, 34.0, 19.3, 12.9, 10.5. One HashMap lookup: std 34.4, 12.5, 7.60, 4.12, 3.48; parking_lot 39.5, 28.2, 21.5, 9.48, 9.78](/assets/img/posts/performance/rust-parking-lot-vs-std-rwlock-throughput.webp){: width="1500" height="788" }

With one `HashMap` lookup under the lock:

| Readers | `std` | `parking_lot` | Ratio per round | `parking_lot` won |
|---:|---:|---:|---:|---:|
| 1 | 34.4 M/s | 39.5 M/s | 1.15x | 16 of 21 |
| 2 | 12.5 M/s | 28.2 M/s | 2.59x | 21 of 21 |
| 4 | 7.60 M/s | 21.5 M/s | 2.50x | 21 of 21 |
| 8 | 4.12 M/s | 9.48 M/s | 1.87x | 21 of 21 |
| 16 | 3.48 M/s | 9.78 M/s | 1.94x | 21 of 21 |

The bigger lesson is in the columns, not between them. With either lock, one thread did more reads than 16 threads together. A read lock lets readers in together, but each one still has to update the same reader count, and the cores take turns at it. The same loop without any lock reached 168.3 M/s at 8 threads.

## Read latency: no single winner

| Readers | p50 `std` | p50 `parking_lot` | p99 `std` | p99 `parking_lot` | p99.9 `std` | p99.9 `parking_lot` |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 42 ns | 42 ns | 125 ns | 125 ns | 209 ns | 208 ns |
| 2 | 125 ns | 167 ns | 416 ns | 664 ns | 748 ns | 1.37 µs |
| 4 | 332 ns | 208 ns | 3.04 µs | 2.24 µs | 5.82 µs | 11.2 µs |
| 8 | 540 ns | 374 ns | 10.8 µs | 7.07 µs | 27.6 µs | 62.2 µs |
| 16 | 624 ns | 500 ns | 14.0 µs | 9.15 µs | 108.5 µs | 90.6 µs |

Which lock looks better depends on the reader count and the percentile:

- **At 1 reader** the clock cannot tell the two apart.
- **At 2 readers** `std` had the lower p99 in 19 of 21 rounds.
- **At 8 readers** `parking_lot` had the lower p99 in 17 of 21 rounds, and `std` had the lower p99.9 in 17 of 21.

A likely reason for the longer tail is back-off. When a `parking_lot` reader loses the race to update the count, it pauses before it tries again, and the pause doubles up to [1,024 spin hints](https://docs.rs/parking_lot_core/0.9.12/src/parking_lot_core/spinwait.rs.html). That leaves the count to the other threads, but an unlucky reader waits longer. I did not test that explanation separately.

## Why parking_lot does more reads

On macOS, `std` does not wrap the system's pthread lock. Since [a change merged in February 2024](https://github.com/rust-lang/rust/pull/110211) it uses [its own queue-based lock](https://github.com/rust-lang/rust/blob/1.95.0/library/std/src/sys/sync/rwlock/queue.rs). The two locks count readers in different ways:

| | `std` on macOS | `parking_lot` |
|---|---|---|
| Take a read lock | compare-and-swap (CAS), retry at once | compare-and-swap, back off, retry |
| Release it | compare-and-swap loop | one atomic subtract |

To see which difference matters, I wrote three small read-only counters that copy these steps and ran them on the empty critical section. The "CAS copy" releases like `std`, the "subtract copy" like `parking_lot`, and the last one also backs off:

| Readers | `std` | CAS copy | Subtract copy | Subtract + back-off | `parking_lot` |
|---:|---:|---:|---:|---:|---:|
| 1 | 59.4 M/s | 63.7 M/s | 127.8 M/s | 142.5 M/s | 143.6 M/s |
| 2 | 20.1 M/s | 21.7 M/s | 34.4 M/s | 40.8 M/s | 35.2 M/s |
| 8 | 4.21 M/s | 6.45 M/s | 9.77 M/s | 10.9 M/s | 12.7 M/s |

In these copies the release step matters most. Replacing the compare-and-swap loop with a subtract gave 2.36x the reads at 1 reader and 1.45x at 8. Back-off added 1.19x at 8 readers, in 15 of 21 rounds. At 8 readers the CAS copy was still faster than the real `std` lock, so the copies do not explain the whole gap.

**This is also why the result may not hold on Linux.** Rust 1.62 [moved the Linux locks to futexes](https://blog.rust-lang.org/2022/06/30/Rust-1.62.0/), and that [futex `RwLock`](https://github.com/rust-lang/rust/blob/1.95.0/library/std/src/sys/sync/rwlock/futex.rs) already releases a read lock with one atomic subtract. I did not measure Linux.

## A writer among the readers

Next I added one writer that wants the lock once a millisecond. It spins on the clock until its time comes, because macOS can fire a background process's timers very late.

![Bar chart on a log scale of a writer's wait for the write lock at 0, 1, 2, 4, 8 and 16 readers. Median with std: 42 ns, 458 ns, 9.54 µs, 16.8 µs, 42.5 µs, 292.9 µs. With parking_lot: 41 ns, 332 ns, 416 ns, 458 ns, 1.58 µs, 43.3 µs. Lines above the bars mark the p90, which reaches 4.29 ms for std and 69.6 µs for parking_lot at 16 readers](/assets/img/posts/performance/rust-parking-lot-vs-std-rwlock-writer-wait.webp){: width="1500" height="788" }

| Readers | p50 `std` | p50 `parking_lot` | p90 `std` | p90 `parking_lot` |
|---:|---:|---:|---:|---:|
| 1 | 458 ns | 332 ns | 13.7 µs | 956 ns |
| 2 | 9.54 µs | 416 ns | 52.0 µs | 1.25 µs |
| 4 | 16.8 µs | 458 ns | 75.3 µs | 2.21 µs |
| 8 | 42.5 µs | 1.58 µs | 2.69 ms | 38.7 µs |
| 16 | 292.9 µs | 43.3 µs | 4.29 ms | 69.6 µs |

From 2 readers up, `parking_lot` had the shorter median wait in all 21 rounds. At 8 readers the per-round ratio was 11.78x, but it ranged from 1.32x to 369.44x, so trust the direction more than the size.

The writer was due 1,000 times a second and skipped a slot when it was late. At 8 readers it managed 833 writes a second with `parking_lot` and 492 with `std`; at 16 readers, 553 and 276.

The writer's p99 also favoured `parking_lot`, in 17 to 21 of the 21 rounds at 1 to 16 readers. Its size is unstable: at 4 readers the median p99 was 2.44 ms with `std` and 7.37 ms with `parking_lot`, although `parking_lot` won 18 of 21 rounds there. With either lock, expect an occasional wait of milliseconds on a host this busy.

Both locks try to protect writers, but they do it at different moments:

- **`parking_lot`** marks the lock as wanted [as soon as a writer arrives](https://docs.rs/parking_lot/0.12.5/src/parking_lot/raw_rwlock.rs.html). New readers then stop, and the writer spins briefly while the current ones leave. The [documentation](https://docs.rs/parking_lot/0.12.5/parking_lot/type.RwLock.html) calls this a task-fair policy that avoids both reader and writer starvation. It adds eventual fairness: a forced fair unlock on average every 0.5 ms.
- **`std` on macOS** lets a writer spin first without leaving a mark, so new readers keep getting in. Only when the writer joins the queue do they stop, and by then it is going to sleep and has to be woken. The source describes the lock as "writer-preferring, even if some readers may still slip through" and "unfair". The [public documentation](https://doc.rust-lang.org/std/sync/struct.RwLock.html) promises no particular policy.

## When the lock is not the bottleneck

Most services do something between two lookups. I gave each of 8 readers a fixed amount of other work:

| Work between lookups | Reads, `std` | Reads, `parking_lot` | p99, `std` | p99, `parking_lot` |
|---:|---:|---:|---:|---:|
| 1 µs | 3.80 M/s | 3.52 M/s | 2.16 µs | 1.04 µs |
| 10 µs | 0.60 M/s | 0.61 M/s | 664 ns | 540 ns |
| 100 µs | 0.06 M/s | 0.06 M/s | 540 ns | 540 ns |

Throughput is close to a tie in all three rows. At 1 µs `std` has the higher median, yet the per-round ratio is 1.05x in favour of `parking_lot`, which won 15 of 21 rounds. The p99 was lower with `parking_lot` in 20 of 21 rounds at 1 µs and at 10 µs. At 100 µs that gap was gone too.

## Should you switch?

- **Profile first.** If threads spend their time on other work, the swap will not show up in throughput.
- **Switch on macOS** if many threads hit one lock, or if a writer must get in quickly among busy readers. If your target is the p99.9 of a read, measure that first.
- **Measure on Linux before you switch there.** The `std` lock is a different one.
- **Check the behaviour, not only the speed.** `parking_lot` has no poisoning: after a panic in a writer, the next thread gets the data as it was left. Its documentation also warns that taking a read lock twice in one thread may deadlock.
- **If the lock really is the bottleneck,** a faster lock only helps so far. The loop without a lock was far ahead of both. [Sharding the map](/posts/rust-rwlock-vs-sharded-cache-p99/) removes more of the contention.

## Run it yourself

You need macOS, a Rust toolchain, and `parking_lot` 0.12.5 in your local cargo registry, because the build is offline:

```bash
bash scripts/rust-parking-lot-rwlock/measure.sh /tmp/rwlock-work        # about half an hour
python3 scripts/rust-parking-lot-rwlock/summarise.py /tmp/rwlock-work   # writes scripts/data/rust-parking-lot-rwlock/
python3 scripts/rust-parking-lot-rwlock/gen_images.py                   # draws the three charts
```

In `scripts/data/rust-parking-lot-rwlock/`, `runs.txt` has the raw line of every run and `tables.txt` has every median, range and ratio quoted here.

## Related

- [Rust RwLock vs a sharded cache](/posts/rust-rwlock-vs-sharded-cache-p99/): what to do when a better lock is not enough.
- [Rust Tokio performance pitfalls](/posts/rust-tokio-async-performance-pitfalls-measured/): the `Mutex` types of `std`, `parking_lot` and Tokio side by side.
- [Go False Sharing and Cache-Line Padding, Measured](/posts/go-false-sharing-cache-line-padding-measured/): another case of cores competing for one cache line.
