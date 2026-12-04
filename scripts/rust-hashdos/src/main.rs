//! hashdos: how fast are Rust's HashMap hashers on ordinary keys, and what do
//! crafted keys cost each of them?
//!
//!   hashdos benign <hasher> <u64|str> <n>       insert n seeded random keys, then look each up once
//!   hashdos attack <hasher> <crafted|random> <n> insert n u64 keys, then 1,000 lookups that miss
//!   hashdos json <hasher> <crafted|random> <n>   serde_json body {"doc_ids":[n ids]} -> HashMap<String, HashSet<u64, H>>
//!   hashdos keys <n>                             print the first n crafted keys with their FxHash and tag
//!   hashdos spin <hasher> <n> <secs>             rebuild the crafted set for secs (for /usr/bin/sample)
//!
//! Hashers:
//!   sip       std::collections::hash_map::RandomState (SipHash-1-3, random keys per process)
//!   fx        rustc_hash::FxBuildHasher (FxHash, no seed)
//!   fxseed    rustc_hash::FxSeededState with a random 64-bit seed per process
//!   foldhash  foldhash::fast::RandomState (random per-process and per-map seed)
//!   ahash     ahash::RandomState (default features, runtime-rng)
//!
//! Every command prints one line of key=value pairs; measure.sh collects them.
//! The crafted keys come from FxHash's public multiplier alone: nothing about
//! the running process (its seed, an address, a timing) is read or guessed.
use std::collections::{HashMap, HashSet};
use std::env;
use std::hash::{BuildHasher, Hash};
use std::hint::black_box;
use std::time::{Duration, Instant};

/// rustc-hash 2.x multiplier on 64-bit targets (src/lib.rs, `const K`).
const FX_K: u64 = 0xf1357aea2e62a9c5;

/// Inverse of an odd number modulo 2^64 by Newton's iteration.
fn inv64(a: u64) -> u64 {
    let mut x = a; // correct to 3 bits for any odd a
    for _ in 0..6 {
        x = x.wrapping_mul(2u64.wrapping_sub(a.wrapping_mul(x)));
    }
    assert_eq!(a.wrapping_mul(x), 1);
    x
}

/// The i-th crafted key k satisfies k * FX_K == i + 1 (mod 2^64), so for
/// i < 2^31 the product's bits 31..63 are all zero. FxHasher::finish() rotates
/// the product left by 26: product bits 38..63 become the low hash bits that
/// hashbrown picks the bucket with, and product bits 31..37 the top 7 bits it
/// keeps as the control tag. Every key gets bucket 0 and tag 0. A seeded
/// FxHasher computes (seed + k) * FX_K = seed * FX_K + i + 1: the same
/// constant is added to every product, so the keys still share bucket and tag.
fn crafted(i: u64) -> u64 {
    (i + 1).wrapping_mul(inv64(FX_K))
}

/// SplitMix64: seeded, so the "random" key sets are the same in every run.
struct Rng(u64);
impl Rng {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e3779b97f4a7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d049bb133111eb);
        z ^ (z >> 31)
    }
}

fn keys(kind: &str, n: usize) -> Vec<u64> {
    match kind {
        "crafted" => (0..n as u64).map(crafted).collect(),
        "random" => {
            let mut r = Rng(42);
            (0..n).map(|_| r.next()).collect()
        }
        _ => panic!("key set must be crafted or random"),
    }
}

/// Short string ids like the ones an LLM gateway keys sessions or documents by.
fn str_keys(n: usize) -> Vec<String> {
    let mut r = Rng(7);
    (0..n).map(|_| format!("doc_{:016x}", r.next())).collect()
}

fn random_seed() -> u64 {
    // std's RandomState draws its SipHash keys from the OS; hashing a constant
    // with it gives an unpredictable 64-bit seed without another dependency.
    std::collections::hash_map::RandomState::new().hash_one(0x5eed_u64)
}

fn ns(d: Duration) -> f64 {
    d.as_secs_f64() * 1e9
}

fn benign<S: BuildHasher + Clone>(s: S, kind: &str, n: usize) -> String {
    fn run<K: Hash + Eq + Clone, S: BuildHasher>(s: S, ks: &[K]) -> (f64, f64, usize) {
        let mut m: HashMap<K, u32, S> = HashMap::with_hasher(s);
        let t = Instant::now();
        for (i, k) in ks.iter().enumerate() {
            m.insert(k.clone(), i as u32);
        }
        let ins = t.elapsed();
        let t = Instant::now();
        let mut sum = 0u64;
        for k in ks {
            sum = sum.wrapping_add(*m.get(k).unwrap() as u64);
        }
        let look = t.elapsed();
        black_box(sum);
        (ns(ins) / ks.len() as f64, ns(look) / ks.len() as f64, m.len())
    }
    let (ins, look, len) = match kind {
        "u64" => run(s, &keys("random", n)),
        "str" => run(s, &str_keys(n)),
        _ => panic!("key kind must be u64 or str"),
    };
    format!("insert_ns_per_key={ins:.2} lookup_ns_per_key={look:.2} len={len}")
}

fn attack<S: BuildHasher>(s: S, kind: &str, n: usize) -> String {
    let ks = keys(kind, n);
    let mut m: HashSet<u64, S> = HashSet::with_hasher(s);
    let t = Instant::now();
    for k in &ks {
        m.insert(*k);
    }
    let ins = t.elapsed();
    // 1,000 lookups of keys from the same family that are not in the set: the
    // worst case for a probe, which only stops at a group with an empty slot.
    let miss: Vec<u64> = match kind {
        "crafted" => (n as u64..n as u64 + 1000).map(crafted).collect(),
        _ => {
            let mut r = Rng(4242);
            (0..1000).map(|_| r.next()).collect()
        }
    };
    let t = Instant::now();
    let mut hits = 0u32;
    for k in &miss {
        hits += m.contains(k) as u32;
    }
    let look = t.elapsed();
    black_box(hits);
    format!(
        "insert_ms={:.3} insert_ns_per_key={:.1} miss_lookup_ns={:.1} len={}",
        ns(ins) / 1e6,
        ns(ins) / n as f64,
        ns(look) / 1000.0,
        m.len()
    )
}

fn json<S: BuildHasher + Default>(kind: &str, n: usize) -> String {
    let ks = keys(kind, n);
    let mut body = String::from("{\"doc_ids\":[");
    for (i, k) in ks.iter().enumerate() {
        if i > 0 {
            body.push(',');
        }
        body.push_str(&k.to_string());
    }
    body.push_str("]}");
    let t = Instant::now();
    let req: HashMap<String, HashSet<u64, S>> = serde_json::from_slice(body.as_bytes()).unwrap();
    let el = t.elapsed();
    format!("body_bytes={} parse_ms={:.3} ids={}", body.len(), ns(el) / 1e6, req["doc_ids"].len())
}

fn spin<S: BuildHasher + Clone>(s: S, n: usize, secs: f64) -> String {
    let end = Instant::now() + Duration::from_secs_f64(secs);
    let ks = keys("crafted", n);
    let mut rounds = 0;
    while Instant::now() < end {
        let mut m: HashSet<u64, S> = HashSet::with_hasher(s.clone());
        for k in &ks {
            m.insert(*k);
        }
        black_box(&m);
        rounds += 1;
    }
    format!("rounds={rounds}")
}

macro_rules! with_hasher {
    ($name:expr, $f:ident ( $($arg:expr),* )) => {
        match $name {
            "sip" => $f(std::collections::hash_map::RandomState::new(), $($arg),*),
            "fx" => $f(rustc_hash::FxBuildHasher, $($arg),*),
            "fxseed" => $f(rustc_hash::FxSeededState::with_seed(random_seed() as usize), $($arg),*),
            "foldhash" => $f(foldhash::fast::RandomState::default(), $($arg),*),
            "ahash" => $f(ahash::RandomState::new(), $($arg),*),
            other => panic!("unknown hasher {other}"),
        }
    };
}

fn main() {
    let a: Vec<String> = env::args().collect();
    let arg = |i: usize| a.get(i).map(String::as_str).unwrap_or("");
    let num = |i: usize| arg(i).parse::<usize>().expect("number");
    let out = match arg(1) {
        "benign" => with_hasher!(arg(2), benign(arg(3), num(4))),
        "attack" => with_hasher!(arg(2), attack(arg(3), num(4))),
        "json" => match arg(2) {
            "sip" => json::<std::collections::hash_map::RandomState>(arg(3), num(4)),
            "fx" => json::<rustc_hash::FxBuildHasher>(arg(3), num(4)),
            "foldhash" => json::<foldhash::fast::RandomState>(arg(3), num(4)),
            "ahash" => json::<ahash::RandomState>(arg(3), num(4)),
            other => panic!("no Default BuildHasher for {other}"),
        },
        "spin" => with_hasher!(arg(2), spin(num(3), arg(4).parse::<f64>().expect("seconds"))),
        "keys" => {
            let seeded = rustc_hash::FxSeededState::with_seed(random_seed() as usize);
            for i in 0..num(2) as u64 {
                let k = crafted(i);
                let h = rustc_hash::FxBuildHasher.hash_one(k);
                let hs = seeded.hash_one(k);
                println!(
                    "key={k:<20} fx=0x{h:016x} low16={} tag=0x{:02x}  fxseed=0x{hs:016x} low16={} tag=0x{:02x}",
                    h & 0xffff,
                    h >> 57,
                    hs & 0xffff,
                    hs >> 57
                );
            }
            return;
        }
        _ => {
            eprintln!("usage: see the comment at the top of src/main.rs");
            std::process::exit(2);
        }
    };
    println!("cmd={} hasher={} keys={} n={} {}", arg(1), arg(2), arg(3), arg(4), out);
}
