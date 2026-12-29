//! std::sync::RwLock vs parking_lot::RwLock, for the post rust-parking-lot-vs-std-rwlock.
//!
//! rwlockbench clock
//!     What the clock can resolve: the distribution of two back-to-back
//!     Instant::now() calls, the smallest step seen and the cost of one call.
//! rwlockbench read IMPL THREADS WORK THINK_NS SECS
//!     Every thread loops: think (busy-wait THINK_NS), take the read lock, do
//!     WORK under it, release. Phase 1 (SECS) reads no clock around the lock and
//!     gives the throughput; phase 2 (SECS) times every operation (acquire, work
//!     and release) and gives the percentiles.
//! rwlockbench write IMPL READERS WORK PERIOD_US SECS
//!     The same readers plus one writer that takes the write lock once every
//!     PERIOD_US. The writer spins on the clock until it is due: macOS may fire
//!     a background process's timers up to 150 ms late. Writer waits come from
//!     phase 1, where no reader is slowed by a clock; reader percentiles from
//!     phase 2.
//!
//! WORK is `bare` (load one u64) or `flag` (look one of 200 flags up in a HashMap).
//! IMPL is `std`, `parking_lot`, `none` (no lock, read only: the floor) or one of
//! three read-only toys that isolate how the two locks count their readers:
//!     toy-cas-cas      lock: CAS, retry at once    unlock: CAS loop   (as std's queue lock)
//!     toy-cas-sub      lock: CAS, retry at once    unlock: fetch_sub
//!     toy-backoff-sub  lock: CAS, back off, retry  unlock: fetch_sub  (as parking_lot)
//!
//! One line of key=value pairs per run; times in nanoseconds.

use std::cell::UnsafeCell;
use std::collections::HashMap;
use std::hint::{black_box, spin_loop};
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering::*};
use std::sync::{Arc, Barrier};
use std::time::{Duration, Instant};

const FLAGS: usize = 200;

#[derive(Clone, Copy)]
struct Flag {
    on: bool,
    percent: u32,
}

struct Snapshot {
    version: u64,
    flags: HashMap<String, Flag>,
}

/// One interface over all locks, monomorphised, so no call goes through a vtable.
trait Lock: Send + Sync + 'static {
    fn new(s: Snapshot) -> Self;
    fn read<R>(&self, f: impl FnOnce(&Snapshot) -> R) -> R;
    /// Runs `f` under the write lock and returns how long the acquisition took.
    fn write(&self, f: impl FnOnce(&mut Snapshot)) -> Duration;
}

impl Lock for std::sync::RwLock<Snapshot> {
    fn new(s: Snapshot) -> Self {
        Self::new(s)
    }
    #[inline]
    fn read<R>(&self, f: impl FnOnce(&Snapshot) -> R) -> R {
        f(&self.read().unwrap())
    }
    fn write(&self, f: impl FnOnce(&mut Snapshot)) -> Duration {
        let t0 = Instant::now();
        let mut g = self.write().unwrap();
        let waited = t0.elapsed();
        f(&mut g);
        waited
    }
}

impl Lock for parking_lot::RwLock<Snapshot> {
    fn new(s: Snapshot) -> Self {
        Self::new(s)
    }
    #[inline]
    fn read<R>(&self, f: impl FnOnce(&Snapshot) -> R) -> R {
        f(&self.read())
    }
    fn write(&self, f: impl FnOnce(&mut Snapshot)) -> Duration {
        let t0 = Instant::now();
        let mut g = self.write();
        let waited = t0.elapsed();
        f(&mut g);
        waited
    }
}

/// Read-only stand-ins: a reader count (or nothing) beside the data. They have
/// no write side at all, so `write` panics and nothing ever mutates the data.
struct Toy<const KIND: u8> {
    readers: AtomicUsize,
    data: UnsafeCell<Snapshot>,
}
const NONE: u8 = 0;
const CAS_CAS: u8 = 1;
const CAS_SUB: u8 = 2;
const BACKOFF_SUB: u8 = 3;
// SAFETY: the data is only ever read after construction.
unsafe impl<const KIND: u8> Sync for Toy<KIND> {}

impl<const KIND: u8> Lock for Toy<KIND> {
    fn new(s: Snapshot) -> Self {
        Toy { readers: AtomicUsize::new(0), data: UnsafeCell::new(s) }
    }
    #[inline]
    fn read<R>(&self, f: impl FnOnce(&Snapshot) -> R) -> R {
        if KIND != NONE {
            let mut s = self.readers.load(Relaxed);
            let mut spins = 0u32;
            while let Err(seen) = self.readers.compare_exchange_weak(s, s + 1, Acquire, Relaxed) {
                s = seen;
                if KIND == BACKOFF_SUB {
                    // parking_lot_core 0.9.12, SpinWait::spin_no_yield
                    spins = (spins + 1).min(10);
                    for _ in 0..1u32 << spins {
                        spin_loop();
                    }
                    s = self.readers.load(Relaxed);
                }
            }
        }
        // SAFETY: nobody writes, see `write`.
        let r = f(unsafe { &*self.data.get() });
        if KIND == CAS_CAS {
            // std's read_unlock: try_update(Release, Acquire, ..)
            let mut s = self.readers.load(Acquire);
            while let Err(seen) = self.readers.compare_exchange_weak(s, s - 1, Release, Acquire) {
                s = seen;
            }
        } else if KIND != NONE {
            self.readers.fetch_sub(1, Release);
        }
        r
    }
    fn write(&self, _: impl FnOnce(&mut Snapshot)) -> Duration {
        panic!("the toys have no write side")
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
    fn add(&mut self, d: Duration) {
        let v = d.as_nanos() as u64;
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
            " {name}_n={} {name}_p50={} {name}_p90={} {name}_p99={} {name}_p999={} {name}_max={}",
            self.n,
            self.q(0.5),
            self.q(0.9),
            self.q(0.99),
            self.q(0.999),
            self.max
        );
    }
}

/// Cache lines of its own (128 bytes on Apple silicon), so the stop flag never
/// shares one with the lock.
#[repr(align(256))]
struct Alone<T>(T);

fn spin_until(due: Instant) {
    while Instant::now() < due {
        spin_loop();
    }
}

struct Phase {
    ops_per_s: f64,
    writes_per_s: f64,
    reads: Hist,
    waits: Hist,
}

struct Load {
    threads: usize,
    flag_work: bool,
    think: Duration,
    write_every: Option<Duration>,
    secs: f64,
}

fn phase<L: Lock>(lock: &Arc<Alone<L>>, keys: &Arc<Vec<String>>, load: &Load, timed: bool) -> Phase {
    let stop = Arc::new(Alone(AtomicBool::new(false)));
    let gate = Arc::new(Barrier::new(load.threads + 1 + load.write_every.is_some() as usize));
    let readers: Vec<_> = (0..load.threads)
        .map(|t| {
            let (lock, keys, stop, gate) = (lock.clone(), keys.clone(), stop.clone(), gate.clone());
            let (think, flag_work) = (load.think, load.flag_work);
            std::thread::spawn(move || {
                let mut h = Hist::new();
                let mut ops = 0u64;
                let mut k = t * 17;
                gate.wait();
                while !stop.0.load(Relaxed) {
                    if !think.is_zero() {
                        spin_until(Instant::now() + think);
                    }
                    k = if k + 1 >= FLAGS { 0 } else { k + 1 };
                    let t0 = timed.then(Instant::now);
                    if flag_work {
                        let key = keys[k].as_str();
                        black_box(lock.0.read(|s| s.flags.get(key).map(|f| (f.on, f.percent))));
                    } else {
                        black_box(lock.0.read(|s| s.version));
                    }
                    if let Some(t0) = t0 {
                        h.add(t0.elapsed());
                    }
                    ops += 1;
                }
                (ops, h)
            })
        })
        .collect();
    let writer = load.write_every.map(|period| {
        let (lock, keys, stop, gate) = (lock.clone(), keys.clone(), stop.clone(), gate.clone());
        std::thread::spawn(move || {
            let mut h = Hist::new();
            let mut k = 0;
            gate.wait();
            let mut due = Instant::now() + period;
            loop {
                spin_until(due);
                if stop.0.load(Relaxed) {
                    return h;
                }
                h.add(lock.0.write(|s| {
                    s.version += 1;
                    if let Some(f) = s.flags.get_mut(&keys[k]) {
                        f.percent = (f.percent + 1) % 100;
                    }
                }));
                k = (k + 1) % FLAGS;
                // A write that waited past its next slot skips the slot.
                let now = Instant::now();
                while due <= now {
                    due += period;
                }
            }
        })
    });
    gate.wait();
    // This sleep only ends the phase, and the wall time is measured, so a late
    // timer makes a phase longer but not wrong.
    let t0 = Instant::now();
    std::thread::sleep(Duration::from_secs_f64(load.secs));
    stop.0.store(true, Relaxed);
    let wall = t0.elapsed().as_secs_f64();
    let (mut ops, mut reads) = (0, Hist::new());
    for r in readers {
        let (o, h) = r.join().unwrap();
        ops += o;
        reads.merge(&h);
    }
    let waits = writer.map_or_else(Hist::new, |w| w.join().unwrap());
    Phase { ops_per_s: ops as f64 / wall, writes_per_s: waits.n as f64 / wall, reads, waits }
}

fn run<L: Lock>(load: &Load) {
    let keys: Arc<Vec<String>> = Arc::new((0..FLAGS).map(|i| format!("checkout.flag-{i:03}")).collect());
    let flags = keys.iter().enumerate().map(|(i, k)| (k.clone(), Flag { on: i % 2 == 0, percent: i as u32 % 100 }));
    let lock = Arc::new(Alone(L::new(Snapshot { version: 1, flags: flags.collect() })));
    let plain = phase(&lock, &keys, load, false);
    let timed = phase(&lock, &keys, load, true);
    print!(" ops_per_s={:.0} timed_ops_per_s={:.0}", plain.ops_per_s, timed.ops_per_s);
    timed.reads.print("read");
    if load.write_every.is_some() {
        print!(" writes_per_s={:.0}", plain.writes_per_s);
        plain.waits.print("wait");
    }
    println!();
}

fn clock() {
    const N: u32 = 5_000_000;
    let mut h = Hist::new();
    let mut step = Duration::MAX;
    let t = Instant::now();
    for _ in 0..N {
        let a = Instant::now();
        let d = a.elapsed();
        if !d.is_zero() {
            step = step.min(d);
        }
        h.add(d);
    }
    // Two clock reads and one histogram update per turn.
    let turn = t.elapsed().as_nanos() as f64 / N as f64;
    let t = Instant::now();
    for _ in 0..N {
        black_box(Instant::now());
    }
    let call = t.elapsed().as_nanos() as f64 / N as f64;
    print!("cmd=clock smallest_step={} call_ns={call:.1} turn_ns={turn:.1}", step.as_nanos());
    h.print("pair");
    println!(
        " std_rwlock_u64_bytes={} parking_lot_rwlock_u64_bytes={}",
        size_of::<std::sync::RwLock<u64>>(),
        size_of::<parking_lot::RwLock<u64>>()
    );
}

fn main() {
    let a: Vec<String> = std::env::args().collect();
    if a.get(1).is_some_and(|c| c == "clock") {
        return clock();
    }
    assert!(a.len() == 7, "see the usage at the top of src/main.rs");
    let num = |i: usize| a[i].parse::<u64>().expect("a number");
    let flag_work = match a[4].as_str() {
        "bare" => false,
        "flag" => true,
        other => panic!("unknown work {other}"),
    };
    let mut load =
        Load { threads: num(3) as usize, flag_work, think: Duration::ZERO, write_every: None, secs: a[6].parse().unwrap() };
    let head = format!("cmd={} impl={} threads={} work={}", a[1], a[2], a[3], a[4]);
    match a[1].as_str() {
        "read" => {
            load.think = Duration::from_nanos(num(5));
            print!("{head} think_ns={}", a[5]);
        }
        "write" => {
            load.write_every = Some(Duration::from_micros(num(5)));
            print!("{head} period_us={}", a[5]);
        }
        other => panic!("unknown command {other}"),
    }
    match a[2].as_str() {
        "std" => run::<std::sync::RwLock<Snapshot>>(&load),
        "parking_lot" => run::<parking_lot::RwLock<Snapshot>>(&load),
        "none" => run::<Toy<NONE>>(&load),
        "toy-cas-cas" => run::<Toy<CAS_CAS>>(&load),
        "toy-cas-sub" => run::<Toy<CAS_SUB>>(&load),
        "toy-backoff-sub" => run::<Toy<BACKOFF_SUB>>(&load),
        other => panic!("unknown impl {other}"),
    }
}
