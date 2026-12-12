---
layout: post
title: "Rust HashMap Hashers vs HashDoS: FxHash, foldhash, aHash and SipHash, Measured"
date: 2026-12-04 12:00:00 +0000
categories: performance rust
tags: [rust, performance, benchmark, ai-security, hashdos, hashing, serde, profiling, flamegraph, apple-silicon]
author: manishtiwari25
description: "FxHash beat std's SipHash by 2.6x on u64 keys. Then 50,000 crafted ids in a 1 MB JSON body took 1,174 ms to parse instead of 1.7 ms. foldhash took 1.7 ms."
image:
  path: /assets/img/headers/performance/rust-hashmap-hasher-hashdos.webp
  alt: "Header chart for the Rust HashMap hasher post: time for serde_json to parse a 1 MB JSON body with 50,000 crafted ids into a HashSet of u64, median of 5 runs on an Apple M2 Pro with rustc 1.95.0. FxHash 1,174 ms, std SipHash 2.62 ms, foldhash 1.66 ms, aHash 1.70 ms. FxHash is 680 times slower than the same body with random ids, 1.73 ms."
---

Swapping `std::collections::HashMap`'s default hasher for a faster one is one of the first changes people make when they profile a Rust service. The default is SipHash-1-3 with random keys. It is slow next to FxHash, the hasher `rustc` uses, and next to the newer foldhash and aHash. I measured the speedup on an Apple M2 Pro: FxHash inserted a million `u64` keys **2.6x faster** and looked them up **4x faster**.

There is a catch. The default hasher is slow because it defends against HashDoS. A client that picks keys so that they all collide turns every insert into a scan of one long chain. In an LLM gateway, an agent tool server or a RAG ingest service, request bodies come from clients you don't control: document ids, session ids, token ids, tool arguments. They are also, more and more often, written by a model that read an attacker's page. So this is an AI-security question as well as a performance one, and I measured both halves in one crate.

The short version: with FxHash, a 1 MB JSON body of 50,000 crafted ids took **1,174 ms** to deserialize into a `HashSet<u64>`. The same body with random ids took 1.73 ms. Seeding FxHash with a random value per process didn't help at all. foldhash and aHash were as fast as FxHash on ordinary keys and didn't slow down on the crafted ones.

## The setup

Everything is in this blog's repository under `scripts/rust-hashdos/`. It is one binary of about 220 lines, built with `cargo build --release --offline` against crates that were already in my cargo cache: `rustc-hash` 2.1.3, `foldhash` 0.2.0, `ahash` 0.8.12 and `serde_json` 1.0.154. `measure.sh` runs every cell once per round for 5 interleaved rounds, and `summarise.py` takes the median and keeps the minimum and maximum. The host was an Apple M2 Pro running macOS 27.0.1 with rustc 1.95.0. The load average was about 3.5 at the start and 5.0 at the end. All maps are the standard library's `HashMap`/`HashSet` (hashbrown inside); only the `BuildHasher` changes:

| Name in the charts | `BuildHasher` | Seed |
|---|---|---|
| SipHash (std) | `std::collections::hash_map::RandomState` | random keys per process (the default) |
| FxHash | `rustc_hash::FxBuildHasher` | none |
| FxHash + seed | `rustc_hash::FxSeededState::with_seed(random)` | random 64-bit seed per process |
| foldhash | `foldhash::fast::RandomState` | random per process and per map |
| aHash | `ahash::RandomState` | random (default `runtime-rng` feature) |

## Ordinary keys: the speedup is real

The first benchmark inserts one million seeded random keys, then looks each one up once. It runs once with `u64` keys and once with string ids shaped like `doc_` plus 16 hex digits.

![Bar chart of nanoseconds per HashMap insert and per lookup hit for 1,000,000 keys on an Apple M2 Pro, rustc 1.95.0, median of 5 runs. u64 keys, insert then lookup: std SipHash 60.4 and 28.0 ns, FxHash 22.8 and 6.9, FxHash with seed 22.6 and 7.3, foldhash 23.3 and 7.7, aHash 24.9 and 9.3. String ids: SipHash 119.8 and 48.5, FxHash 73.1 and 25.0, FxHash with seed 74.2 and 25.0, foldhash 78.9 and 25.0, aHash 81.4 and 28.8.](/assets/img/posts/performance/rust-hashmap-hasher-hashdos-benign.webp){: width="1500" height="800" }

| 1,000,000 keys | insert, ns/key | lookup hit, ns/key |
|---|---:|---:|
| `u64`, SipHash (std) | 60.4 | 28.0 |
| `u64`, FxHash | 22.8 | 6.9 |
| `u64`, foldhash | 23.3 | 7.7 |
| `u64`, aHash | 24.9 | 9.3 |
| string id, SipHash (std) | 119.8 | 48.5 |
| string id, FxHash | 73.1 | 25.0 |
| string id, foldhash | 78.9 | 25.0 |
| string id, aHash | 81.4 | 28.8 |

The three fast hashers are within about 10% of each other. The gap to SipHash is largest for small integer keys, where hashing is most of the work: lookups are 3.6x faster with foldhash and 4x with FxHash. With 21-byte string keys the gap is smaller, because comparing and moving the strings costs the same whichever hasher you use. A single run varied by up to 25% (SipHash string inserts ranged from 117 to 151 ns), so read the ratios as approximate rather than exact.

## Crafted keys: what one multiplication gives away

FxHash hashes a `u64` with one step, `hash = (hash + k) * K`, and then rotates the product left by 26 bits. `K` is a public constant in `rustc-hash`'s source (`0xf1357aea2e62a9c5`). Because `K` is odd, it has an inverse modulo 2^64, and that inverse is what the attack uses. Take the keys `k_i = (i + 1) * K⁻¹ mod 2^64`. Then `k_i * K = i + 1`: for the first two billion keys the product is a small number, and its high 33 bits are zero. After the rotation, those zero bits are exactly the ones hashbrown uses. The low bits pick the bucket, and the top 7 bits are the tag it compares against a whole group of slots at once. Every key gets bucket 0 and tag 0.

Now add a secret seed: `(seed + k_i) * K = seed * K + i + 1`. The seed adds the same constant to every product, so the crafted keys still differ only in their lowest bits. They land in one bucket with one tag (or two, if the addition happens to carry into the bucket bits). That bucket is a different one in every process, but that doesn't matter: the attacker never needs to know where it is. The `keys` command prints this directly. Below it is round 1 of the insert benchmark with 20,000 keys:

![Terminal output from the hashdos benchmark. The keys command lists the first 5 crafted keys: plain FxHash gives hashes 0x0000000004000000, 0x0000000008000000 and so on, all with low 16 bits 0 and tag 0x00, and FxHash with a random seed gives hashes that differ only in the middle bits, with the same low 16 bits 15897 and tag 0x11 for every key. Then 20,000 inserts per hasher: random keys take 0.3 to 0.9 ms everywhere, crafted keys take 177.9 ms with FxHash and 182.3 ms with seeded FxHash, while SipHash, foldhash and aHash stay at 0.30 to 0.82 ms.](/assets/img/posts/performance/rust-hashmap-hasher-hashdos-keys-terminal.webp){: width="1500" height="536" }

Building the keys needs no access to the process and no timing measurements, only the constant from the crate's source. That breaks one assumption that is easy to make: that "FxHash with a random seed" is a cheap HashDoS defence. Against this key family it gave no protection at all. `rustc_hash::FxRandomState` (behind the crate's `rand` feature) builds its hasher the same way, with a random starting value, so the same keys should defeat it too. I didn't build that feature here, so that part is reasoning, not a measurement.

foldhash and aHash mix a secret into the multiplication itself (foldhash computes `folded_multiply(x ^ secret1, y ^ secret2)`) and then fold the high half of the 128-bit product back into the low half. Without the secret, the keys above are just more random numbers to them.

## How the cost grows

When every key lands in the same place, inserting `n` keys costs about `n²/2` probes. Doubling `n` should take four times as long, and it does:

![Log-scale line chart of the total time to insert n crafted u64 keys into a HashSet, for n from 1,000 to 50,000, on an Apple M2 Pro, median of 5 runs. FxHash goes from 0.49 ms at 1,000 keys to 43.9 ms at 10,000 and 1,145 ms at 50,000. FxHash with a random seed follows the same line and ends at 1,257 ms. SipHash ends at 1.96 ms, aHash at 0.74 ms and foldhash at 0.71 ms, the same as their dashed lines for random keys.](/assets/img/posts/performance/rust-hashmap-hasher-hashdos-attack-scaling.webp){: width="1500" height="900" }

| Keys inserted | FxHash, random | FxHash, crafted | FxHash + seed, crafted | SipHash, crafted | foldhash, crafted | aHash, crafted |
|---:|---:|---:|---:|---:|---:|---:|
| 1,000 | 0.024 ms | 0.49 ms | 0.48 ms | 0.051 ms | 0.022 ms | 0.024 ms |
| 5,000 | 0.082 ms | 11.0 ms | 11.1 ms | 0.20 ms | 0.083 ms | 0.086 ms |
| 10,000 | 0.154 ms | 43.9 ms | 44.1 ms | 0.44 ms | 0.17 ms | 0.17 ms |
| 20,000 | 0.31 ms | 180 ms | 183 ms | 0.87 ms | 0.32 ms | 0.34 ms |
| 50,000 | 0.69 ms | 1,145 ms | 1,257 ms | 1.96 ms | 0.71 ms | 0.74 ms |

The damage doesn't stop once the map is built. After 50,000 crafted keys, each lookup of another key from the same family, one that isn't in the set, took **45 µs** with FxHash (50 µs with the seed). With foldhash it took 8 ns. A lookup that misses has to scan the whole chain before it finds an empty slot. So a cache, a dedup set or a rate-limit table keyed by attacker-chosen ids stays slow on every later request, not only while it is being filled.

## Where the time goes

I sampled 4 seconds of a loop that keeps rebuilding the 20,000-key set, using the macOS `sample` tool from the [Rust profiling guide](/posts/rust-profiling-practical-guide-sample-flamegraph/) and its scripts:

![Two flame graphs of the hashdos spin command, sampled for 4 seconds at 1 ms on an Apple M2 Pro. With FxHash, 94 percent of the samples are inside hashbrown HashMap insert itself and only a thin slice is reserve_rehash, because every insert probes one long chain of slots. With foldhash on the same keys, 56 percent of the samples are in reserve_rehash, the table growing, and the rest in insert, the normal profile of filling a hash table.](/assets/img/posts/performance/rust-hashmap-hasher-hashdos-flamegraphs.webp){: width="1448" height="684" }

With FxHash, 2,867 of 3,062 samples (94%) sit in `HashMap::insert` itself, with nothing below it: the CPU is comparing tags and keys along one chain. With foldhash, the larger share (1,645 of 2,919 samples, 56%) is `reserve_rehash`, the table growing, which is what filling any hash table looks like. If a production flame graph shows `insert` or `find` this wide on keys that came from a request, check the hasher before you tune anything else.

## The realistic shape: a JSON body

Nobody calls `insert` 50,000 times by hand. serde does it for you: `HashSet<T, S>` and `HashMap<K, V, S>` implement `Deserialize` for any `S: BuildHasher + Default`. So switching a request struct's field to `FxHashSet` speeds it up for normal traffic and makes it attackable. I timed `serde_json::from_slice::<HashMap<String, HashSet<u64, S>>>` on a body of the form `{"doc_ids":[...]}`:

| Body | SipHash (std) | FxHash | foldhash | aHash |
|---|---:|---:|---:|---:|
| 10,000 random ids, 204 KB | 0.54 ms | 0.37 ms | 0.38 ms | 0.38 ms |
| 10,000 crafted ids, 204 KB | 0.57 ms | **45.4 ms** | 0.37 ms | 0.36 ms |
| 50,000 random ids, 1.0 MB | 2.68 ms | 1.73 ms | 1.71 ms | 1.76 ms |
| 50,000 crafted ids, 1.0 MB | 2.62 ms | **1,174 ms** | 1.66 ms | 1.70 ms |
| 100,000 crafted ids, 2.0 MB | 5.13 ms | **4,999 ms** | 3.29 ms | 3.36 ms |

A 2.04 MB request, just under axum's default 2 MiB body limit, kept one core busy for five seconds. Twelve such requests in parallel would occupy all 12 cores of this machine for those five seconds. A timeout doesn't save you either: the parse is synchronous code, and a `tokio::time::timeout` around it is only checked once the parse returns.

## What I'd do

1. **Keep the default hasher, or use foldhash or aHash, for any map keyed by data from outside the process.** That includes request bodies, headers, tool-call arguments, documents pulled from the web during retrieval, and anything a model wrote. In these runs foldhash and aHash were as fast as FxHash and showed no slowdown on the crafted keys. Note the limits, though: foldhash's README says plainly that it does not claim HashDoS resistance against *interactive* attackers who can watch timings or iteration order. SipHash is the conservative choice, and it cost about 60 ns per `u64` insert in the million-key run.
2. **Use FxHash only where you control the keys:** compiler-style interning, ids you assigned yourself, keys after they have been validated and mapped to your own numbering.
3. **Don't treat "FxHash plus a random seed" as a defence.** It adds a constant to a linear function of the key, as measured above.
4. **Bound collection sizes in request types anyway.** With 1,000 crafted ids, FxHash took 0.49 ms instead of 0.024 ms. That is 20x worse, but harmless. A `#[serde(deserialize_with = ...)]` helper that refuses more than N elements, or a body-size limit in front of the parser, turns the quadratic case into a small constant.
5. **Grep for it in review.** `rg 'FxHash(Map|Set)|BuildHasherDefault<FxHasher>' src/` together with `rg 'Deserialize'` on the same types finds the risky combination in a minute. This is the kind of rule an AI code-review agent should check every time; see [measuring an AI code-review agent](/posts/ai-sdlc-code-review-agent-metrics/).

To reproduce:

```bash
bash scripts/rust-hashdos/measure.sh /tmp/hashdos-work      # ~70 s on an M2 Pro
python3 scripts/rust-hashdos/summarise.py /tmp/hashdos-work  # -> scripts/data/rust-hashdos-m2pro.json
```

*The measurements here follow the same loop as the rest of this series: write the attack down as a script, measure, change one thing, measure again. That loop also runs the self-improvement (RSI) cycle in [**Hive**](https://hivefleet.dev/), Lamplit Labs' open-source agent harness for AI-native software delivery, where agents propose a change, a check measures it, and only changes that pass the check land.*

## Related posts

- [AI Security: ReDoS in LLM Guardrail Regexes, Measured in Python, Node, Go and Rust](/posts/ai-security-guardrail-regex-redos-measured/): the other way crafted input turns linear work into super-linear work.
- [AI Security: Your Tool Gate and Your Rust Executor Read Different JSON, Measured](/posts/ai-security-tool-call-argument-parser-differentials-rust-serde-measured/): more on what serde does with input an agent passes on.
- [Rust Profiling Practical Guide: sample, Flame Graphs and a Counting Allocator, Measured](/posts/rust-profiling-practical-guide-sample-flamegraph/): the profiler and scripts used above.
- [Rust stdout Is Line-Buffered: println! vs BufWriter, Measured](/posts/rust-stdout-line-buffered-bufwriter-measured/): another default whose cost is easy to miss.
- [Hive: Lamplit Labs' open-source, self-improving (RSI) agent harness](/posts/hive-self-improving-rsi-agent-harness/): the product mentioned above.
