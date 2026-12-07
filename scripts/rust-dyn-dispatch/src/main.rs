//! dyndispatch: what does `dyn Trait` cost next to an enum and next to
//! generics, and when does the difference matter?
//!
//!   dyndispatch mixed <dyn|enum|split> <single|sorted|random> <n>
//!       n small items of four kinds, each with a tiny `score()` method;
//!       sum every score. `dyn` is Vec<Box<dyn Score>>, `enum` is a Vec of
//!       one enum, `split` is one Vec per concrete type summed by a generic fn.
//!       single: all items one kind; sorted: kinds in four runs;
//!       random: kinds in seeded random order.
//!   dyndispatch sampler <dyn|enum|generic> <element|slice> <vocab>
//!       a four-stage logit pipeline (temperature, repetition penalty, bias,
//!       soft clamp) over a vocab-sized f32 buffer. `element` calls the stage
//!       once per logit, `slice` once per buffer (the stage loops inside).
//!
//! Every command prints one line of key=value pairs; measure.sh collects them.
//! Kinds and parameters come from a seeded RNG read at run time, so the
//! compiler cannot see which concrete types the `dyn` vectors hold.
use std::env;
use std::hint::black_box;
use std::time::Instant;

/// SplitMix64: seeded, so every run builds the same items.
struct Rng(u64);
impl Rng {
    fn next(&mut self) -> u64 {
        self.0 = self.0.wrapping_add(0x9e3779b97f4a7c15);
        let mut z = self.0;
        z = (z ^ (z >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
        z = (z ^ (z >> 27)).wrapping_mul(0x94d049bb133111eb);
        z ^ (z >> 31)
    }
    fn f32(&mut self) -> f32 {
        (self.next() >> 40) as f32 / (1u64 << 24) as f32 // [0, 1)
    }
}

// ---------------------------------------------------------------- mixed items

pub trait Score {
    fn score(&self) -> f32;
}

pub struct Scaled { x: f32, k: f32 }
pub struct Penalised { x: f32, p: f32 }
pub struct Biased { x: f32, b: f32 }
pub struct Clamped { x: f32, c: f32 }

impl Score for Scaled {
    #[inline]
    fn score(&self) -> f32 { self.x * self.k }
}
impl Score for Penalised {
    #[inline]
    fn score(&self) -> f32 { if self.x > 0.0 { self.x / self.p } else { self.x * self.p } }
}
impl Score for Biased {
    #[inline]
    fn score(&self) -> f32 { self.x + self.b }
}
impl Score for Clamped {
    #[inline]
    fn score(&self) -> f32 { self.x.clamp(-self.c, self.c) }
}

pub enum Item {
    Scaled(Scaled),
    Penalised(Penalised),
    Biased(Biased),
    Clamped(Clamped),
}

impl Item {
    #[inline]
    fn score(&self) -> f32 {
        match self {
            Item::Scaled(s) => s.score(),
            Item::Penalised(s) => s.score(),
            Item::Biased(s) => s.score(),
            Item::Clamped(s) => s.score(),
        }
    }
}

fn kinds(order: &str, n: usize) -> Vec<u8> {
    let mut r = Rng(42);
    (0..n)
        .map(|i| match order {
            "single" => 0,
            "sorted" => (i * 4 / n) as u8,
            "random" => (r.next() % 4) as u8,
            _ => panic!("order must be single, sorted or random"),
        })
        .collect()
}

fn make(kind: u8, r: &mut Rng) -> Item {
    let x = r.f32() * 8.0 - 4.0;
    let a = 0.5 + r.f32();
    match kind {
        0 => Item::Scaled(Scaled { x, k: a }),
        1 => Item::Penalised(Penalised { x, p: 1.0 + a }),
        2 => Item::Biased(Biased { x, b: a - 1.0 }),
        _ => Item::Clamped(Clamped { x, c: 1.0 + a }),
    }
}

fn boxed(it: Item) -> Box<dyn Score> {
    match it {
        Item::Scaled(s) => Box::new(s),
        Item::Penalised(s) => Box::new(s),
        Item::Biased(s) => Box::new(s),
        Item::Clamped(s) => Box::new(s),
    }
}

#[inline(never)]
pub fn sum_dyn(v: &[Box<dyn Score>]) -> f32 {
    let mut s = 0.0;
    for it in v {
        s += it.score();
    }
    s
}

#[inline(never)]
pub fn sum_enum(v: &[Item]) -> f32 {
    let mut s = 0.0;
    for it in v {
        s += it.score();
    }
    s
}

#[inline(never)]
pub fn sum_generic<T: Score>(v: &[T]) -> f32 {
    let mut s = 0.0;
    for it in v {
        s += it.score();
    }
    s
}

/// Repeat `f` until at least ~0.4 s and `min_reps` have passed; return
/// nanoseconds per item of the fastest repetition and the checksum.
fn bench(n: usize, min_reps: u32, mut f: impl FnMut() -> f32) -> (f64, f32) {
    let start = Instant::now();
    let mut best = f64::INFINITY;
    let mut chk = 0.0;
    let mut reps = 0;
    while reps < min_reps || start.elapsed().as_secs_f64() < 0.4 {
        let t = Instant::now();
        chk = black_box(f());
        best = best.min(t.elapsed().as_secs_f64() * 1e9 / n as f64);
        reps += 1;
    }
    (best, chk)
}

fn mixed(imp: &str, order: &str, n: usize) -> String {
    let ks = kinds(order, n);
    let mut r = Rng(7);
    let items: Vec<Item> = ks.iter().map(|&k| make(k, &mut r)).collect();
    let (ns, chk) = match imp {
        "enum" => bench(n, 5, || sum_enum(black_box(&items))),
        "dyn" => {
            let v: Vec<Box<dyn Score>> = items.into_iter().map(boxed).collect();
            bench(n, 5, || sum_dyn(black_box(&v)))
        }
        "dyn_scattered" => {
            // Same items in the same order, but the boxes were allocated in a
            // shuffled order, so walking the Vec jumps around the heap the way
            // a long-lived service's objects do.
            let mut perm: Vec<usize> = (0..n).collect();
            let mut r = Rng(99);
            for i in (1..n).rev() {
                perm.swap(i, (r.next() % (i as u64 + 1)) as usize);
            }
            let mut slots: Vec<Option<Item>> = items.into_iter().map(Some).collect();
            let mut placed: Vec<Option<Box<dyn Score>>> = (0..n).map(|_| None).collect();
            for &i in &perm {
                placed[i] = Some(boxed(slots[i].take().unwrap()));
            }
            let v: Vec<Box<dyn Score>> = placed.into_iter().map(Option::unwrap).collect();
            bench(n, 5, || sum_dyn(black_box(&v)))
        }
        "split" => {
            // One Vec per concrete type. The per-type order is the order the
            // items were made in; the total is summed type by type.
            let (mut a, mut b, mut c, mut d) = (vec![], vec![], vec![], vec![]);
            for it in items {
                match it {
                    Item::Scaled(s) => a.push(s),
                    Item::Penalised(s) => b.push(s),
                    Item::Biased(s) => c.push(s),
                    Item::Clamped(s) => d.push(s),
                }
            }
            bench(n, 5, || {
                sum_generic(black_box(&a)) + sum_generic(black_box(&b))
                    + sum_generic(black_box(&c)) + sum_generic(black_box(&d))
            })
        }
        _ => panic!("impl must be dyn, dyn_scattered, enum or split"),
    };
    format!("ns_per_item={ns:.3} checksum={chk:.1}")
}

// ------------------------------------------------------------ logit sampler

pub trait Stage {
    fn apply(&self, x: f32) -> f32;
    /// Default slice method: monomorphised per implementing type, so the
    /// loop below inlines `apply` even when the caller holds a `&dyn Stage`.
    fn apply_slice(&self, xs: &mut [f32]) {
        for x in xs {
            *x = self.apply(*x);
        }
    }
}

pub struct Temperature { inv_t: f32 }
pub struct Penalty { p: f32 }
pub struct Bias { b: f32 }
pub struct SoftClamp { c: f32 }

impl Stage for Temperature {
    #[inline]
    fn apply(&self, x: f32) -> f32 { x * self.inv_t }
}
impl Stage for Penalty {
    #[inline]
    fn apply(&self, x: f32) -> f32 { if x > 0.0 { x / self.p } else { x * self.p } }
}
impl Stage for Bias {
    #[inline]
    fn apply(&self, x: f32) -> f32 { x + self.b }
}
impl Stage for SoftClamp {
    #[inline]
    fn apply(&self, x: f32) -> f32 { x.clamp(-self.c, self.c) }
}

pub enum StageE {
    Temperature(Temperature),
    Penalty(Penalty),
    Bias(Bias),
    SoftClamp(SoftClamp),
}

impl StageE {
    #[inline]
    fn apply(&self, x: f32) -> f32 {
        match self {
            StageE::Temperature(s) => s.apply(x),
            StageE::Penalty(s) => s.apply(x),
            StageE::Bias(s) => s.apply(x),
            StageE::SoftClamp(s) => s.apply(x),
        }
    }
    #[inline]
    fn apply_slice(&self, xs: &mut [f32]) {
        match self {
            StageE::Temperature(s) => s.apply_slice(xs),
            StageE::Penalty(s) => s.apply_slice(xs),
            StageE::Bias(s) => s.apply_slice(xs),
            StageE::SoftClamp(s) => s.apply_slice(xs),
        }
    }
}

/// The pipeline as one concrete type: every stage is known at compile time.
pub struct Chain<A, B, C, D>(A, B, C, D);

#[inline(never)]
pub fn run_dyn_element(st: &[Box<dyn Stage>], xs: &mut [f32]) {
    for x in xs {
        let mut v = *x;
        for s in st {
            v = s.apply(v);
        }
        *x = v;
    }
}

#[inline(never)]
pub fn run_dyn_slice(st: &[Box<dyn Stage>], xs: &mut [f32]) {
    for s in st {
        s.apply_slice(xs);
    }
}

#[inline(never)]
pub fn run_enum_element(st: &[StageE], xs: &mut [f32]) {
    for x in xs {
        let mut v = *x;
        for s in st {
            v = s.apply(v);
        }
        *x = v;
    }
}

#[inline(never)]
pub fn run_enum_slice(st: &[StageE], xs: &mut [f32]) {
    for s in st {
        s.apply_slice(xs);
    }
}

#[inline(never)]
pub fn run_generic_element<A: Stage, B: Stage, C: Stage, D: Stage>(ch: &Chain<A, B, C, D>, xs: &mut [f32]) {
    for x in xs {
        *x = ch.3.apply(ch.2.apply(ch.1.apply(ch.0.apply(*x))));
    }
}

#[inline(never)]
pub fn run_generic_slice<A: Stage, B: Stage, C: Stage, D: Stage>(ch: &Chain<A, B, C, D>, xs: &mut [f32]) {
    ch.0.apply_slice(xs);
    ch.1.apply_slice(xs);
    ch.2.apply_slice(xs);
    ch.3.apply_slice(xs);
}

fn sampler(imp: &str, gran: &str, vocab: usize) -> String {
    let mut r = Rng(11);
    let base: Vec<f32> = (0..vocab).map(|_| r.f32() * 20.0 - 10.0).collect();
    // Parameters read from the RNG at run time, as a request would set them.
    let t = Temperature { inv_t: 1.0 / (0.6 + r.f32()) };
    let p = Penalty { p: 1.1 + r.f32() * 0.2 };
    let b = Bias { b: r.f32() - 0.5 };
    let c = SoftClamp { c: 8.0 + r.f32() };
    let mut xs = base.clone();
    let mut run: Box<dyn FnMut(&mut [f32])> = match imp {
        "dyn" => {
            let st: Vec<Box<dyn Stage>> = vec![Box::new(t), Box::new(p), Box::new(b), Box::new(c)];
            match gran {
                "element" => Box::new(move |xs| run_dyn_element(black_box(&st), xs)),
                _ => Box::new(move |xs| run_dyn_slice(black_box(&st), xs)),
            }
        }
        "enum" => {
            let st = vec![StageE::Temperature(t), StageE::Penalty(p), StageE::Bias(b), StageE::SoftClamp(c)];
            match gran {
                "element" => Box::new(move |xs| run_enum_element(black_box(&st), xs)),
                _ => Box::new(move |xs| run_enum_slice(black_box(&st), xs)),
            }
        }
        "generic" => {
            let ch = Chain(t, p, b, c);
            match gran {
                "element" => Box::new(move |xs| run_generic_element(black_box(&ch), xs)),
                _ => Box::new(move |xs| run_generic_slice(black_box(&ch), xs)),
            }
        }
        _ => panic!("impl must be dyn, enum or generic"),
    };
    let (ns, _) = bench(vocab, 20, || {
        xs.copy_from_slice(&base);
        run(black_box(&mut xs));
        xs[vocab / 2]
    });
    let chk: f64 = xs.iter().map(|&x| x as f64).sum();
    format!("ns_per_logit={ns:.4} us_per_pass={:.2} checksum={chk:.3}", ns * vocab as f64 / 1e3)
}

fn main() {
    let a: Vec<String> = env::args().collect();
    let line = match a.get(1).map(String::as_str) {
        Some("mixed") => mixed(&a[2], &a[3], a[4].parse().unwrap()),
        Some("sampler") => sampler(&a[2], &a[3], a[4].parse().unwrap()),
        _ => {
            eprintln!("usage: dyndispatch mixed <dyn|enum|split> <single|sorted|random> <n> | sampler <dyn|enum|generic> <element|slice> <vocab>");
            std::process::exit(2);
        }
    };
    let args = a[1..].join(" ");
    let mut it = args.split(' ');
    let cmd = it.next().unwrap();
    let rest: Vec<&str> = it.collect();
    let names: &[&str] = if cmd == "mixed" { &["impl", "order", "n"] } else { &["impl", "gran", "n"] };
    let kv: Vec<String> = names.iter().zip(rest).map(|(k, v)| format!("{k}={v}")).collect();
    println!("cmd={cmd} {} {line}", kv.join(" "));
}
