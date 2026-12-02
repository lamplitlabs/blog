//! iobench: the same LLM-gateway access log written and read several ways, to
//! measure what Rust's standard I/O buffering costs and where it hides.
//!
//!   iobench gen <lines>                  print <lines> seeded log lines (BufWriter)
//!   iobench write <variant> <lines>      write <lines> log lines one of the ways below
//!   iobench read <variant> [path]        read a log (stdin, or path for file_*), sum tokens_out
//!
//! Write variants (all format the same line with the same format string):
//!   println          println!(..) per line
//!   eprintln         eprintln!(..) per line (stderr is unbuffered)
//!   lock             one io::stdout().lock(), writeln!(..) per line
//!   bufwriter        BufWriter::new(io::stdout().lock()) (8 KiB), writeln!(..)
//!   bufwriter_64k    BufWriter::with_capacity(64 KiB, ..), writeln!(..)
//!   bufwriter_format BufWriter, but write_all(format!(..).as_bytes()) per line
//!   bufwriter_exit   BufWriter, then std::process::exit(0) without flush()
//!   bufwriter_fd1    BufWriter over a File on fd 1, so stdout's LineWriter is bypassed
//!
//! Read variants (all parse tokens_out=N out of every line and sum it):
//!   lines            io::stdin().lock().lines(): a new String per line
//!   read_line        one String, read_line + clear
//!   read_until       one Vec<u8>, read_until(b'\n') + clear, no UTF-8 check
//!   read_to_string   io::read_to_string(stdin) once, then str::lines()
//!   file_bytes_raw   File::open(path).bytes(): no BufReader
//!   file_bytes_buf   BufReader::new(File::open(path)).bytes()
//!
//! When IOBENCH_STATS names a file, one line of `key=value` pairs is appended to
//! it at the end (variant, lines, ns_per_line, checksum, allocations); that is
//! one extra write(2) and open(2), which measure.sh subtracts from its counts.
use std::env;
use std::fs::{File, OpenOptions};
use std::hint::black_box;
use std::io::{self, BufRead, BufReader, BufWriter, Read, Write};
use std::time::Instant;

#[cfg(feature = "count-alloc")]
mod count {
    use std::alloc::{GlobalAlloc, Layout, System};
    use std::sync::atomic::{AtomicU64, Ordering::Relaxed};
    pub static ALLOCS: AtomicU64 = AtomicU64::new(0);
    pub struct Counting;
    unsafe impl GlobalAlloc for Counting {
        unsafe fn alloc(&self, l: Layout) -> *mut u8 {
            ALLOCS.fetch_add(1, Relaxed);
            unsafe { System.alloc(l) }
        }
        unsafe fn dealloc(&self, p: *mut u8, l: Layout) {
            unsafe { System.dealloc(p, l) }
        }
        unsafe fn realloc(&self, p: *mut u8, l: Layout, n: usize) -> *mut u8 {
            ALLOCS.fetch_add(1, Relaxed);
            unsafe { System.realloc(p, l, n) }
        }
    }
    #[global_allocator]
    static A: Counting = Counting;
}

fn allocs() -> u64 {
    #[cfg(feature = "count-alloc")]
    return count::ALLOCS.load(std::sync::atomic::Ordering::Relaxed);
    #[cfg(not(feature = "count-alloc"))]
    return 0;
}

const MODELS: [&str; 4] = ["smollm2-135m", "smollm3-3b", "qwen3-8b", "llama-3.1-8b"];

/// One log record, derived from the line number alone so every variant (and a
/// rerun) produces byte-identical output.
struct Rec {
    id: u64,
    model: &'static str,
    tokens_in: u32,
    tokens_out: u32,
    ms: f64,
}

fn rec(i: u64) -> Rec {
    // splitmix64 of the line number
    let mut z = i.wrapping_add(0x9E37_79B9_7F4A_7C15);
    z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    z ^= z >> 31;
    Rec {
        id: i,
        model: MODELS[(z & 3) as usize],
        tokens_in: 32 + ((z >> 8) % 4000) as u32,
        tokens_out: 1 + ((z >> 24) % 900) as u32,
        ms: ((z >> 40) % 2_000_000) as f64 / 1000.0,
    }
}

macro_rules! line_fmt {
    () => {
        "req={:07} model={} tokens_in={} tokens_out={} ms={:.3}"
    };
}

fn write_variant(variant: &str, n: u64) -> io::Result<()> {
    match variant {
        "println" => {
            for i in 0..n {
                let r = rec(i);
                println!(line_fmt!(), r.id, r.model, r.tokens_in, r.tokens_out, r.ms);
            }
        }
        "eprintln" => {
            for i in 0..n {
                let r = rec(i);
                eprintln!(line_fmt!(), r.id, r.model, r.tokens_in, r.tokens_out, r.ms);
            }
        }
        "lock" => {
            let mut o = io::stdout().lock();
            for i in 0..n {
                let r = rec(i);
                writeln!(o, line_fmt!(), r.id, r.model, r.tokens_in, r.tokens_out, r.ms)?;
            }
        }
        "bufwriter" | "bufwriter_exit" => {
            let mut o = BufWriter::new(io::stdout().lock());
            for i in 0..n {
                let r = rec(i);
                writeln!(o, line_fmt!(), r.id, r.model, r.tokens_in, r.tokens_out, r.ms)?;
            }
            if variant == "bufwriter_exit" {
                // The classic mistake: exit() runs no destructors, so the
                // BufWriter never flushes what is still in its buffer.
                stats(variant, n, 0);
                std::process::exit(0);
            }
            o.flush()?;
        }
        "bufwriter_64k" => {
            let mut o = BufWriter::with_capacity(64 * 1024, io::stdout().lock());
            for i in 0..n {
                let r = rec(i);
                writeln!(o, line_fmt!(), r.id, r.model, r.tokens_in, r.tokens_out, r.ms)?;
            }
            o.flush()?;
        }
        "bufwriter_format" => {
            let mut o = BufWriter::new(io::stdout().lock());
            for i in 0..n {
                let r = rec(i);
                let s = format!(line_fmt!(), r.id, r.model, r.tokens_in, r.tokens_out, r.ms);
                o.write_all(s.as_bytes())?;
                o.write_all(b"\n")?;
            }
            o.flush()?;
        }
        "bufwriter_fd1" => {
            use std::os::fd::FromRawFd;
            // SAFETY: fd 1 is open for the life of the process; ManuallyDrop
            // keeps the File from closing it.
            let f = std::mem::ManuallyDrop::new(unsafe { File::from_raw_fd(1) });
            let mut o = BufWriter::new(&*f);
            for i in 0..n {
                let r = rec(i);
                writeln!(o, line_fmt!(), r.id, r.model, r.tokens_in, r.tokens_out, r.ms)?;
            }
            o.flush()?;
        }
        _ => {
            eprintln!("unknown write variant {variant}");
            std::process::exit(2);
        }
    }
    Ok(())
}

/// tokens_out=N out of one line; 0 when the field is missing.
fn tokens_out(line: &[u8]) -> u64 {
    const KEY: &[u8] = b"tokens_out=";
    let Some(p) = line.windows(KEY.len()).position(|w| w == KEY) else {
        return 0;
    };
    let mut v = 0u64;
    for &b in &line[p + KEY.len()..] {
        if !b.is_ascii_digit() {
            break;
        }
        v = v * 10 + u64::from(b - b'0');
    }
    v
}

/// Byte-at-a-time line splitter for the .bytes() variants.
fn sum_bytes(it: impl Iterator<Item = io::Result<u8>>) -> io::Result<(u64, u64)> {
    let (mut sum, mut lines) = (0u64, 0u64);
    let mut cur = Vec::with_capacity(128);
    for b in it {
        let b = b?;
        if b == b'\n' {
            sum += tokens_out(&cur);
            lines += 1;
            cur.clear();
        } else {
            cur.push(b);
        }
    }
    Ok((sum, lines))
}

fn read_variant(variant: &str, path: Option<&str>) -> io::Result<(u64, u64)> {
    let (mut sum, mut lines) = (0u64, 0u64);
    match variant {
        "lines" => {
            for l in io::stdin().lock().lines() {
                sum += tokens_out(l?.as_bytes());
                lines += 1;
            }
        }
        "read_line" => {
            let mut inp = io::stdin().lock();
            let mut buf = String::new();
            while inp.read_line(&mut buf)? != 0 {
                sum += tokens_out(buf.as_bytes());
                lines += 1;
                buf.clear();
            }
        }
        "read_until" => {
            let mut inp = io::stdin().lock();
            let mut buf = Vec::new();
            while inp.read_until(b'\n', &mut buf)? != 0 {
                sum += tokens_out(&buf);
                lines += 1;
                buf.clear();
            }
        }
        "read_to_string" => {
            let all = io::read_to_string(io::stdin())?;
            for l in all.lines() {
                sum += tokens_out(l.as_bytes());
                lines += 1;
            }
        }
        "file_bytes_raw" => return sum_bytes(File::open(path.expect("path"))?.bytes()),
        "file_bytes_buf" => return sum_bytes(BufReader::new(File::open(path.expect("path"))?).bytes()),
        _ => {
            eprintln!("unknown read variant {variant}");
            std::process::exit(2);
        }
    }
    Ok((sum, lines))
}

static mut T0: Option<Instant> = None;
static mut A0: u64 = 0;

fn elapsed_ns() -> f64 {
    // SAFETY: single-threaded program; T0 is set once in main before any work.
    unsafe { (*&raw const T0).unwrap() }.elapsed().as_nanos() as f64
}

fn stats(variant: &str, lines: u64, checksum: u64) {
    stats_ns(variant, lines, checksum, elapsed_ns());
}

fn stats_ns(variant: &str, lines: u64, checksum: u64, ns: f64) {
    // SAFETY: single-threaded program; A0 is set once in main before any work.
    let a = allocs() - unsafe { A0 };
    if let Ok(p) = env::var("IOBENCH_STATS") {
        let s = format!(
            "variant={variant} lines={lines} ns_per_line={:.2} checksum={checksum} allocs={a} allocs_per_line={:.4}\n",
            ns / lines.max(1) as f64,
            a as f64 / lines.max(1) as f64
        );
        let _ = OpenOptions::new().create(true).append(true).open(p).and_then(|mut f| f.write_all(s.as_bytes()));
    }
}

fn main() -> io::Result<()> {
    let args: Vec<String> = env::args().collect();
    let arg = |i: usize| args.get(i).map(String::as_str);
    // SAFETY: set once, before anything reads them.
    unsafe {
        T0 = Some(Instant::now());
        A0 = allocs();
    }
    match (arg(1), arg(2)) {
        (Some("gen"), Some(n)) => {
            let n: u64 = n.parse().expect("lines");
            write_variant("bufwriter", n)?;
        }
        (Some("write"), Some(v)) => {
            let n: u64 = arg(3).unwrap_or("1000000").parse().expect("lines");
            write_variant(v, n)?;
            let ns = elapsed_ns();
            let sum: u64 = (0..n).map(|i| u64::from(rec(i).tokens_out)).sum();
            stats_ns(v, n, black_box(sum), ns);
        }
        (Some("read"), Some(v)) => {
            let (sum, lines) = read_variant(v, arg(3))?;
            stats(v, lines, sum);
        }
        _ => {
            eprintln!("usage: iobench gen <lines> | write <variant> [lines] | read <variant> [path]");
            std::process::exit(2);
        }
    }
    Ok(())
}
