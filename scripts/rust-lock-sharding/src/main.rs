//! RwLock vs Mutex vs sharded cache, for the post rust-rwlock-vs-sharded-cache-p99.
//!
//! locksharding closed IMPL THREADS THINK_NS KEYS WRITES_PER_1000 SECS
//!     Every thread loops: think (busy-wait THINK_NS), then one cache operation,
//!     WRITES_PER_1000 of a thousand being upserts (the post's mix is 18, 1.8%). Phase 1 (SECS) is untimed and gives the throughput;
//!     phase 2 (SECS) times every operation and gives the latency percentiles.
//!     KEYS is `uniform` or `hot` (half of all operations hit one tenant).
//! locksharding paced IMPL THREADS READS_PER_S WRITES_PER_S SECS
//!     Open loop: THREADS readers share a fixed schedule of READS_PER_S, one
//!     extra thread upserts WRITES_PER_S. Reports the time inside get() and,
//!     separately, how long after its due time the reader began.
//!
//! One line of key=value pairs per run; times in nanoseconds.

use std::collections::HashMap;
use std::hash::{BuildHasher, RandomState};
use std::hint::{black_box, spin_loop};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering::*};
use std::sync::{Arc, Barrier, Mutex, RwLock};
use std::time::{Duration, Instant};

const ENTRIES: usize = 40_000;
const SHARDS: usize = 32;

pub struct ToolSchema {
    pub name: String,
    pub json: String,
}

fn schema(i: usize) -> ToolSchema {
    ToolSchema { name: format!("tool-{i}"), json: "x".repeat(1024) }
}

type Map = HashMap<String, Arc<ToolSchema>>;

trait Cache: Send + Sync {
    fn get(&self, tenant: &str) -> Option<Arc<ToolSchema>>;
    fn upsert(&self, tenant: String, schema: ToolSchema);
}

/// The floor: no lock at all. Upserts are dropped, so this is not a usable
/// cache; it shows what the lookup, the clock and the scheduler cost alone.
struct NoLock(Map);
impl Cache for NoLock {
    fn get(&self, tenant: &str) -> Option<Arc<ToolSchema>> {
        self.0.get(tenant).cloned()
    }
    fn upsert(&self, tenant: String, schema: ToolSchema) {
        black_box((tenant, Arc::new(schema)));
    }
}

struct RwLockCache(RwLock<Map>);
impl Cache for RwLockCache {
    fn get(&self, tenant: &str) -> Option<Arc<ToolSchema>> {
        self.0.read().ok()?.get(tenant).cloned()
    }
    fn upsert(&self, tenant: String, schema: ToolSchema) {
        if let Ok(mut map) = self.0.write() {
            map.insert(tenant, Arc::new(schema));
        }
    }
}

struct MutexCache(Mutex<Map>);
impl Cache for MutexCache {
    fn get(&self, tenant: &str) -> Option<Arc<ToolSchema>> {
        self.0.lock().ok()?.get(tenant).cloned()
    }
    fn upsert(&self, tenant: String, schema: ToolSchema) {
        if let Ok(mut map) = self.0.lock() {
            map.insert(tenant, Arc::new(schema));
        }
    }
}

struct Sharded<L> {
    shards: Vec<L>,
    hasher: RandomState,
}
impl<L> Sharded<L> {
    fn new(make: impl Fn() -> L) -> Self {
        Self { shards: (0..SHARDS).map(|_| make()).collect(), hasher: RandomState::new() }
    }
    #[inline]
    fn shard_for(&self, key: &str) -> &L {
        &self.shards[self.hasher.hash_one(key) as usize & (SHARDS - 1)]
    }
}
impl Cache for Sharded<Mutex<Map>> {
    fn get(&self, tenant: &str) -> Option<Arc<ToolSchema>> {
        self.shard_for(tenant).lock().ok()?.get(tenant).cloned()
    }
    fn upsert(&self, tenant: String, schema: ToolSchema) {
        if let Ok(mut map) = self.shard_for(&tenant).lock() {
            map.insert(tenant, Arc::new(schema));
        }
    }
}
impl Cache for Sharded<RwLock<Map>> {
    fn get(&self, tenant: &str) -> Option<Arc<ToolSchema>> {
        self.shard_for(tenant).read().ok()?.get(tenant).cloned()
    }
    fn upsert(&self, tenant: String, schema: ToolSchema) {
        if let Ok(mut map) = self.shard_for(&tenant).write() {
            map.insert(tenant, Arc::new(schema));
        }
    }
}

/// Log-linear histogram: 128 buckets per power of two, so a percentile is
/// within 0.8% of the true sample. The maximum is kept exactly.
struct Hist {
    b: Vec<u64>,
    n: u64,
    max: u64,
}
impl Hist {
    fn new() -> Self {
        Hist { b: vec![0; 64 * 128], n: 0, max: 0 }
    }
    #[inline]
    fn index(v: u64) -> usize {
        if v < 128 {
            return v as usize;
        }
        let shift = 63 - v.leading_zeros() as usize - 7;
        (shift + 1) * 128 + ((v >> shift) as usize & 127)
    }
    fn low(i: usize) -> u64 {
        if i < 128 {
            return i as u64;
        }
        let shift = i / 128 - 1;
        (128 + (i % 128) as u64) << shift
    }
    #[inline]
    fn add(&mut self, v: u64) {
        self.b[Self::index(v)] += 1;
        self.n += 1;
        self.max = self.max.max(v);
    }
    fn merge(&mut self, o: &Hist) {
        self.b.iter_mut().zip(&o.b).for_each(|(a, b)| *a += b);
        self.n += o.n;
        self.max = self.max.max(o.max);
    }
    fn q(&self, q: f64) -> u64 {
        let want = ((self.n as f64 * q).ceil() as u64).max(1);
        let mut seen = 0;
        for (i, c) in self.b.iter().enumerate() {
            seen += c;
            if seen >= want {
                return Self::low(i);
            }
        }
        self.max
    }
    fn print(&self, name: &str) {
        print!(
            " {name}_n={} {name}_p50={} {name}_p99={} {name}_p999={} {name}_max={}",
            self.n,
            self.q(0.5),
            self.q(0.99),
            self.q(0.999),
            self.max
        );
    }
}

struct Rng(u64);
impl Rng {
    fn new(seed: u64) -> Self {
        Rng(seed.wrapping_mul(0x9E37_79B9_7F4A_7C15) | 1)
    }
    #[inline]
    fn next(&mut self) -> u64 {
        self.0 ^= self.0 << 13;
        self.0 ^= self.0 >> 7;
        self.0 ^= self.0 << 17;
        self.0.wrapping_mul(0x2545_F491_4F6C_DD1D) >> 16
    }
}

/// The stop flag gets cache lines of its own, so it never shares one with a lock.
#[repr(align(256))]
struct Stop(AtomicBool);

fn closed(cache: Arc<dyn Cache>, keys: Arc<Vec<String>>, threads: usize, think: u64, hot: bool, wpm: u64, secs: f64) {
    let think = Duration::from_nanos(think);
    let run = |timed: bool| {
        let stop = Arc::new(Stop(AtomicBool::new(false)));
        let gate = Arc::new(Barrier::new(threads + 1));
        let hs: Vec<_> = (0..threads)
            .map(|t| {
                let (cache, keys, stop, gate) = (cache.clone(), keys.clone(), stop.clone(), gate.clone());
                std::thread::spawn(move || {
                    let mut rng = Rng::new(t as u64 + 1);
                    let (mut reads, mut writes) = (Hist::new(), Hist::new());
                    let mut ops = 0u64;
                    gate.wait();
                    while !stop.0.load(Relaxed) {
                        if !think.is_zero() {
                            let t0 = Instant::now();
                            while t0.elapsed() < think {
                                spin_loop();
                            }
                        }
                        let r = rng.next();
                        let i = if hot && r & 1 == 0 { 0 } else { (r >> 1) as usize % ENTRIES };
                        let write = rng.next() % 1000 < wpm;
                        // An upsert's key and value are built before the clock starts.
                        let new = write.then(|| (keys[i].clone(), schema(i)));
                        let t0 = timed.then(Instant::now);
                        match new {
                            Some((k, v)) => cache.upsert(k, v),
                            None => {
                                black_box(cache.get(&keys[i]));
                            }
                        }
                        if let Some(t0) = t0 {
                            let ns = t0.elapsed().as_nanos() as u64;
                            if write { writes.add(ns) } else { reads.add(ns) }
                        }
                        ops += 1;
                    }
                    (ops, reads, writes)
                })
            })
            .collect();
        gate.wait();
        let t0 = Instant::now();
        std::thread::sleep(Duration::from_secs_f64(secs));
        stop.0.store(true, Relaxed);
        let wall = t0.elapsed().as_secs_f64();
        let (mut ops, mut reads, mut writes) = (0, Hist::new(), Hist::new());
        for h in hs {
            let (o, r, w) = h.join().unwrap();
            ops += o;
            reads.merge(&r);
            writes.merge(&w);
        }
        (ops as f64 / wall, reads, writes)
    };
    let (rate, _, _) = run(false);
    let (timed_rate, reads, writes) = run(true);
    print!(" ops_per_s={rate:.0} timed_ops_per_s={timed_rate:.0}");
    reads.print("read");
    writes.print("write");
    println!();
}

/// Park until the dispatcher has released ticket `i`.
fn wait_for(released: &AtomicU64, i: u64) {
    while released.load(Acquire) <= i {
        std::thread::park();
    }
}

fn paced(cache: Arc<dyn Cache>, keys: Arc<Vec<String>>, threads: usize, rps: u64, wps: u64, secs: f64) {
    let start = Instant::now() + Duration::from_millis(50);
    let due = move |i: u64, rate: u64| start + Duration::from_nanos(i * 1_000_000_000 / rate);
    let (reads, writes) = ((rps as f64 * secs) as u64, (wps as f64 * secs) as u64);
    let read_ticket = Arc::new(AtomicU64::new(0));
    let write_ticket = Arc::new(AtomicU64::new(0));
    let hs: Vec<_> = (0..threads as u64)
        .map(|t| {
            let (cache, keys, ticket) = (cache.clone(), keys.clone(), read_ticket.clone());
            std::thread::spawn(move || {
                let mut rng = Rng::new(t + 1);
                let (mut get, mut late) = (Hist::new(), Hist::new());
                for i in (t..reads).step_by(threads) {
                    wait_for(&ticket, i);
                    let key = &keys[rng.next() as usize % ENTRIES];
                    let t0 = Instant::now();
                    black_box(cache.get(key));
                    get.add(t0.elapsed().as_nanos() as u64);
                    late.add((t0 - due(i, rps)).as_nanos() as u64);
                }
                (get, late)
            })
        })
        .collect();
    let writer = {
        let (cache, keys, ticket) = (cache.clone(), keys.clone(), write_ticket.clone());
        std::thread::spawn(move || {
            let mut rng = Rng::new(999);
            let mut h = Hist::new();
            for i in 0..writes {
                let k = rng.next() as usize % ENTRIES;
                let (key, val) = (keys[k].clone(), schema(k));
                wait_for(&ticket, i);
                let t0 = Instant::now();
                cache.upsert(key, val);
                h.add(t0.elapsed().as_nanos() as u64);
            }
            h
        })
    };
    // The dispatcher spins on the clock instead of sleeping: macOS may fire a
    // background process's timers up to 150 ms late, which would bunch the load.
    let (mut r, mut w) = (0, 0);
    while r < reads || w < writes {
        let now = Instant::now();
        if r < reads && now >= due(r, rps) {
            read_ticket.store(r + 1, Release);
            hs[r as usize % threads].thread().unpark();
            r += 1;
        }
        if w < writes && now >= due(w, wps) {
            write_ticket.store(w + 1, Release);
            writer.thread().unpark();
            w += 1;
        }
        spin_loop();
    }
    let (mut get, mut late) = (Hist::new(), Hist::new());
    for h in hs {
        let (g, l) = h.join().unwrap();
        get.merge(&g);
        late.merge(&l);
    }
    let wall = start.elapsed().as_secs_f64();
    print!(" reads_per_s={:.1}", get.n as f64 / wall);
    get.print("get");
    late.print("late");
    writer.join().unwrap().print("write");
    println!();
}

fn main() {
    let a: Vec<String> = std::env::args().collect();
    let num = |i: usize| a[i].parse::<u64>().expect("a number");
    let keys: Arc<Vec<String>> = Arc::new((0..ENTRIES).map(|i| format!("tenant-{i:06}")).collect());
    let cache: Arc<dyn Cache> = match a[2].as_str() {
        "nolock" => Arc::new(NoLock(keys.iter().enumerate().map(|(i, k)| (k.clone(), Arc::new(schema(i)))).collect())),
        "rwlock" => Arc::new(RwLockCache(RwLock::default())),
        "mutex" => Arc::new(MutexCache(Mutex::default())),
        "sharded-mutex" => Arc::new(Sharded::new(Mutex::<Map>::default)),
        "sharded-rwlock" => Arc::new(Sharded::new(RwLock::<Map>::default)),
        other => panic!("unknown impl {other}"),
    };
    for (i, k) in keys.iter().enumerate() {
        cache.upsert(k.clone(), schema(i));
    }
    let threads = num(3) as usize;
    match a[1].as_str() {
        "closed" => {
            let secs: f64 = a[7].parse().unwrap();
            print!(
                "cmd=closed impl={} threads={threads} think_ns={} keys={} writes_per_1000={}",
                a[2], a[4], a[5], a[6]
            );
            closed(cache, keys, threads, num(4), a[5] == "hot", num(6), secs);
        }
        "paced" => {
            let secs: f64 = a[6].parse().unwrap();
            print!("cmd=paced impl={} threads={threads} rps={} wps={} secs={secs}", a[2], a[4], a[5]);
            paced(cache, keys, threads, num(4), num(5), secs);
        }
        other => panic!("unknown command {other}"),
    }
}
