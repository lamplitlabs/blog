---
layout: post
title: "Rust dyn Trait vs enum vs Generics: Where You Dispatch Matters More, Measured"
date: 2026-12-07 12:00:00 +0000
categories: performance rust
tags: [rust, performance, benchmark, llm, inference, compiler, apple-silicon]
author: manishtiwari25
description: "A dyn Trait call per logit cost 1,520 µs per 152k-vocab pass on an M2 Pro; one dyn call per slice cost 55 µs. Switching to an enum barely helped."
image:
  path: /assets/img/headers/performance/rust-dyn-trait-vs-enum-vs-generics.webp
  alt: "Header chart for the Rust dyn Trait vs enum vs generics post: time for one pass of a four-stage logit pipeline over 152,064 logits on an Apple M2 Pro with rustc 1.95.0, median of 5 interleaved runs. dyn called per logit 1,520 µs, enum per logit 1,251 µs, dyn called once per slice 55 µs, generic per logit 41 µs. Moving the dyn call out of the inner loop made it 27x faster."
---

"Avoid `dyn Trait` in hot code, use an enum or generics" is one of the most repeated pieces of Rust performance advice. It is half right. I measured it on an Apple M2 Pro, and the type of dispatch was rarely what decided the speed. What decided it was **where** the dispatch happened: once per element or once per batch. The other factor was whether the CPU could predict which implementation came next.

The short version, median of 5 interleaved runs:

- A four-stage logit pipeline (temperature, repetition penalty, bias, clamp) over a 152,064-token vocabulary took **1,520 µs** per pass as `Vec<Box<dyn Stage>>` with one call per logit per stage. Switching to an enum took it to **1,251 µs**, only 18% faster. Keeping `dyn` but calling it once per slice took it to **55 µs**, which is **27x faster**, and the same speed as the enum and the generic version at that granularity.
- Summing a million small items of four kinds in random order cost **6.46 ns** per item with `Box<dyn>` and **6.52 ns** with an enum: no difference at all. Storing one `Vec` per concrete type cost **0.86 ns**, 7.5x less. Both `dyn` and the enum were paying for branch mispredictions, not for the call.
- `Box<dyn>` has one cost an enum does not: every item is a separate heap allocation. When those allocations were scattered across the heap, the same predictable loop went from 0.87 to **2.09 ns** per item.

## The setup

Everything is in this blog's repository under `scripts/rust-dyn-dispatch/`: one binary of about 350 lines with no dependencies, built with `cargo build --release --offline`. `measure.sh` runs every cell once per round for 5 rounds, interleaved so that host load affects all cells alike. Each run keeps the fastest of its own repetitions (at least 0.4 s of them). `summarise.py` writes the medians to `scripts/data/rust-dyn-dispatch-m2pro.json`, and `gen_images.py` draws the charts from that file and from the `otool` disassembly that `measure.sh` saves.

The machine was an Apple M2 Pro running macOS 27.0.1 with rustc 1.95.0 and the default release profile. The load average was 4.2 at the start and 5.2 at the end, because other jobs were running on the same Mac. The spread between the fastest and slowest of the 5 runs was within 8% of the median for every cell, except two scattered-heap cells (11% and 18%).

Every implementation computes the same answer from the same seeded data, and `summarise.py` records the checksums. Parameters such as the temperature come from a seeded RNG at run time, so the compiler cannot constant-fold them away.

There are two workloads, because they answer different questions.

**Mixed items.** Four small structs implement `trait Score { fn score(&self) -> f32 }`: a multiply, a sign-dependent divide or multiply, an add and a clamp. The loop sums `score()` over `n` items stored four ways:

| Name in the charts | Storage | Dispatch |
|---|---|---|
| `Vec<Box<dyn Score>>` | one heap box per item, allocated in order | vtable call |
| `Box<dyn>` on a scattered heap | the same boxes, allocated in shuffled order | vtable call |
| `Vec<enum Item>` | 12 bytes inline per item | `match` |
| one `Vec<T>` per type | four vectors, one per struct | generic `fn sum<T: Score>`, monomorphised |

The kinds come in three orders: all the same kind (`single`), four long runs (`sorted`), or seeded random (`random`).

**Logit pipeline.** Four stages implement `trait Stage { fn apply(&self, x: f32) -> f32 }`, the per-token logit processing an inference server does before sampling. The pipeline runs over a vocabulary-sized `f32` buffer, once with 32,000 logits (Llama-2-sized) and once with 152,064 (Qwen-sized). It does this at two granularities:

```rust
// element: the stage is called once per logit
for x in xs {
    let mut v = *x;
    for s in stages { v = s.apply(v); }
    *x = v;
}

// slice: the stage is called once per buffer and loops inside
for s in stages { s.apply_slice(xs); }
```

`apply_slice` is a default method on the trait. Default methods are monomorphised for each implementing type, so even through `&dyn Stage` the loop inside calls `apply` directly and can be inlined. That is the whole trick, and it costs one line in the trait.

## The logit pipeline: granularity wins

| One pass over the logits | 32,000 logits | 152,064 logits | ns per logit |
|---|---:|---:|---:|
| `Vec<Box<dyn Stage>>`, call per logit | 320 µs | 1,520 µs | 10.00 |
| `Vec<StageEnum>`, `match` per logit | 262 µs | 1,251 µs | 8.23 |
| `Vec<Box<dyn Stage>>`, call per slice | 11.9 µs | **55.5 µs** | 0.365 |
| `Vec<StageEnum>`, `match` per slice | 11.9 µs | 55.5 µs | 0.365 |
| generic `Chain<A, B, C, D>`, per slice | 11.8 µs | 55.5 µs | 0.365 |
| generic `Chain<A, B, C, D>`, per logit | 9.1 µs | **40.8 µs** | 0.268 |

Here the stage order is the same for every logit, so the branch predictor is never wrong. The `dyn` call itself is cheap: an indirect call that is always predicted correctly costs a few cycles. What it costs is everything the compiler can no longer do across the call boundary. The disassembly shows it:

![Two columns of otool disassembly from the dyndispatch binary, rustc 1.95.0 on aarch64. Left, Vec of Box dyn Stage called per logit, the whole loop: a load of the logit into s0, then an inner loop of ldp x0, x8 to load the data and vtable pointers, ldr x8 to load apply from the vtable, blr x8 as an indirect call, cmp and b.ne, then a store of the result and a branch back; 10.00 ns per logit, no SIMD possible. Right, the generic Chain of Temperature, Penalty, Bias and SoftClamp: ldp q17, q18 and ldp q19, q20 load 16 logits into four 128-bit NEON registers, followed by fmul.4s, fcmgt.4s, fdiv.4s, bif.16b and fadd.4s on all four; all 4 stages inlined into one loop body, 0.27 ns per logit.](/assets/img/posts/performance/rust-dyn-trait-vs-enum-vs-generics-asm.webp){: width="1500" height="788" }

`run_dyn_element` is 26 instructions in total, and its outer loop is the 11 shown. The inner loop is five of them: load the data and vtable pointers, load `apply` from the vtable, call it, and loop. Each call returns one `f32` in a register, so the CPU handles one logit at a time, makes four calls for it, and cannot use SIMD. The generic version inlines all four stages into one loop body that processes 16 logits per iteration in four NEON registers. The repetition penalty's `if x > 0.0` becomes a compare and a bit-select (`fcmgt.4s` and `bif.16b`) instead of a branch.

The enum does not fix this. A `match` per logit per stage is a branch the CPU predicts well, but the compiler still emits a scalar loop that branches to one of four bodies for every value (`run_enum_element` has no SIMD instructions at all). It is 18% faster than `dyn`, and 30x slower than the generic loop.

Moving the dispatch one level out is what fixes it. With one call per slice, `dyn`, the enum and the generic chain all run at 55.5 µs. Four calls per pass cost nothing measurable, and each `apply_slice` body is vectorised. The fully generic per-logit loop is faster again (40.8 µs) for a different reason: it passes over the buffer once instead of four times. Loop fusion like that needs all four types known at compile time, which only generics give you. A `Vec<Box<dyn Stage>>` that a config file fills at run time cannot fuse, but it can run at 55 µs.

On a 152k vocabulary at 50 tokens per second per sequence, the per-logit `dyn` loop is 76 ms of CPU per second for every sequence. The per-slice version is 2.8 ms. That is the difference between a logit processor you need to think about and one you don't.

## Mixed items: prediction wins

The second workload is the one the "use an enum" advice usually has in mind: a heterogeneous collection.

![Bar chart of nanoseconds per item for summing 4 kinds of small item on an Apple M2 Pro with rustc 1.95.0, median of 5 interleaved runs, lower is better. 16,384 items in random order: Vec of Box dyn Score 5.35 ns, Box dyn on a scattered heap 5.37, Vec of enum Item 3.78, one Vec per type with a generic fn 0.84. 1,000,000 items in random order: 6.46, 7.78, 6.52 and 0.86. 1,000,000 items sorted into 4 runs: 1.82, 3.28, 1.69 and 0.86.](/assets/img/posts/performance/rust-dyn-trait-vs-enum-vs-generics-mixed.webp){: width="1500" height="788" }

| ns per item | 1,024 random | 16,384 random | 1,000,000 random | 1,000,000 sorted | 1,000,000 single kind |
|---|---:|---:|---:|---:|---:|
| `Vec<Box<dyn Score>>` | 1.75 | 5.35 | 6.46 | 1.82 | 0.87 |
| `Box<dyn>`, scattered heap | 1.75 | 5.37 | 7.78 | 3.28 | 2.09 |
| `Vec<enum Item>` | 1.06 | 3.78 | 6.52 | 1.69 | 0.86 |
| one `Vec<T>` per type | 0.57 | 0.84 | **0.86** | 0.86 | 0.86 |

Three things stand out.

**When the kinds are predictable, nothing matters.** With a single kind, or kinds in four long runs, `dyn`, the enum and the split vectors all cost 0.86 ns per item, about 3 cycles. That is the latency of one floating-point add: the sum is a serial chain of `fadd`s, and Rust (correctly) will not reorder float additions to vectorise it. The predicted `dyn` call hides inside that chain.

**When the kinds are random, `dyn` and the enum are equally slow.** At a million random items, `dyn` costs 6.46 ns and the enum 6.52 ns. One is an indirect call and the other is a jump to one of four bodies, but both make the CPU guess the next kind, and with four random kinds it guesses wrong about three times in four. Each wrong guess costs a pipeline flush; from these numbers, about 7.5 ns or 25 cycles. The enum only wins in the middle (3.78 vs 5.35 ns at 16,384 items) and at 1,024 items, where the M2's branch predictor partly learns the repeating sequence. That is a benchmark artefact: a microbenchmark that loops over the same short array keeps training the predictor, and a real workload does not.

**Removing the guess is the real optimisation.** Storing one `Vec<T>` per concrete type, and summing each with a monomorphised generic function, costs 0.86 ns per item whatever the order: **7.5x faster** than either `dyn` or the enum at a million random items. If you can't change the storage, sorting the items by kind gets most of the way there (1.82 ns for `dyn`, 1.69 ns for the enum).

One small surprise in the disassembly: the `Clamped` instance of the generic sum stayed scalar while the other three were vectorised. `f32::clamp` panics when `min > max`, and here `min` and `max` come from each item, so the check and its panic path stay in the loop.

## The cost `dyn` adds that enums don't: the heap

A `Vec<enum Item>` stores 12 bytes per item, contiguously. A `Vec<Box<dyn Score>>` stores a 16-byte fat pointer per item and puts each item in its own heap allocation. In a fresh benchmark process those allocations come out of the allocator in order, so they end up next to each other anyway. In a service that has been running for a day, they don't.

The scattered-heap rows allocate the same boxes in shuffled order. The `Vec` still holds them in the original order, so each step of the loop jumps to an unrelated address. Within cache (16,384 items) it makes no difference. At a million items it does: the predictable single-kind loop goes from 0.87 to 2.09 ns per item (2.4x), and the sorted one from 1.82 to 3.28 ns. A benchmark that builds its `Box<dyn>` collection in a tight loop just before measuring it is showing you the best case.

## Code size: what generics cost instead

Generics are not free either: every instantiation is another copy of the function. From `nm -n` in the same binary:

| Function | Machine code |
|---|---:|
| `sum_dyn` | 84 bytes |
| `sum_enum` | 232 bytes |
| `sum_generic::<T>`, 4 instances | 1,328 bytes (152 + 360 + 360 + 456) |
| `run_dyn_element` | 104 bytes |
| `run_enum_element` | 256 bytes |
| `run_generic_element::<Chain<..>>` | 556 bytes |
| `Stage::apply_slice`, 4 instances | 1,096 bytes |

Here that is about a kilobyte per function. In a real crate where a generic function is instantiated with dozens of types and calls other generic code, the same multiplication is what makes binaries and compile times grow. That is the honest reason to keep `dyn` at the boundaries: plugin lists, middleware stacks, and anything a config file chooses. The fix for its cost is to give it a batch of work per call, not to remove it.

## What I'd do with this

1. **Look at the granularity first.** If a `dyn` (or `match`) call sits inside a per-element loop over numbers, add a slice method to the trait (a default method is enough) and call it once per batch. In this test that was the 27x change, and the type of dispatch stopped mattering.
2. **Don't switch to an enum just to avoid `dyn`.** When the next kind is random, both pay the same misprediction. The enum's real benefit is inline storage, not a cheaper call.
3. **Group by type when the kinds are random.** One `Vec` per type (an ECS-style layout) or a sort by kind removes the misprediction, and that was 7.5x here.
4. **Benchmark with a realistic heap and realistic order.** A fresh `Vec<Box<dyn>>` over a short, repeating array flatters `dyn` twice: by layout and by branch-predictor training.

To reproduce:

```bash
bash scripts/rust-dyn-dispatch/measure.sh /tmp/dd-work        # about 2 minutes
python3 scripts/rust-dyn-dispatch/summarise.py /tmp/dd-work   # -> scripts/data/rust-dyn-dispatch-m2pro.json
python3 scripts/rust-dyn-dispatch/gen_images.py /tmp/dd-work  # charts and the disassembly panel
```

*Every number here came from a script in the repository and can be measured again with one command. Changes in this blog are handled the same way: the self-improvement (RSI) loop in [**Hive**](https://hivefleet.dev/), Lamplit Labs' open-source agent harness for AI-native software delivery, has an agent propose a change and a check measure it, and only changes that pass the check land. This post was written and measured as one of those jobs.*

## Related posts

- [Go Generics and GC Shapes: When a Generic Call Costs 3.5x, Measured](/posts/go-generics-gc-shape-stenciling-performance-measured/): the same question in Go, where generics are only partly monomorphised.
- [Rust Release Profiles in Production: LTO, codegen-units, and target-cpu](/posts/rust-lto-codegen-units-release-profile/): build settings that change how much the compiler can inline.
- [Rust Profiling Practical Guide: sample, Flame Graphs and a Counting Allocator, Measured](/posts/rust-profiling-practical-guide-sample-flamegraph/): how to find the loop before you change its dispatch.
- [Rust HashMap Hashers vs HashDoS: FxHash, foldhash, aHash and SipHash, Measured](/posts/rust-hashmap-hasher-hashdos-fxhash-measured/): another Rust default, measured the same way.
- [Hive: Lamplit Labs' open-source, self-improving (RSI) agent harness](/posts/hive-self-improving-rsi-agent-harness/): the product mentioned above.
