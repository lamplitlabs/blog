// fsharing is the workload of the "Go false sharing on Apple silicon" post.
// It runs one cell of the experiment per process, so /usr/bin/time -l can
// count cycles and instructions for that cell alone:
//
//	fsharing counters <layout> <workers> <work> <ops-per-worker> [cpuprofile]
//	fsharing ring <variant> <items> [cpuprofile]
//	fsharing layout
//
// counters: <workers> goroutines each bump their own pair of per-worker
// counters (a request count and a byte sum, as in a metrics shard) once per
// operation. <layout> decides where those counters sit in memory:
//
//	shared         one pair for everyone (true sharing, the naive version)
//	packed         []struct{n, sum atomic.Uint64}: 16 bytes a worker, so
//	               eight workers share one 128-byte cache line
//	packed-plain   the same layout with plain uint64 fields and +=, to show
//	               that false sharing is not an atomics problem (each worker
//	               writes only its own slot, so there is no data race)
//	pad128-plain   plain uint64 fields padded to 128 bytes (control for packed-plain)
//	pad64          padded to 64 bytes, the x86 habit: still two a line here
//	pad128         padded to 128 bytes, the M2's line (cpu.CacheLinePad)
//	local          counted in locals, written to a pad128 slot once at the end
//
// <work> is "tight" (only the counter bumps) or "hash" (FNV-1a over a seeded
// 64-byte record first, so the bumps are a small part of each operation).
//
// ring: a single-producer single-consumer ring buffer of 1024 uint64 slots,
// moving <items> values from one goroutine to another. <variant> is
// "packed" (head and tail indexes next to each other), "padded" (each on its
// own 128-byte line) or "cached" (padded, and each side keeps a private copy
// of the other side's index, re-reading the shared one only when the ring
// looks full or empty).
//
// Every run prints ns_per_op, the base address of the counter block modulo
// 128 (to show the padding really lands on line boundaries) and a checksum
// that must be the same for every layout of a given (workers, work, ops).
package main

import (
	"fmt"
	"os"
	"runtime"
	"runtime/pprof"
	"strconv"
	"sync"
	"sync/atomic"
	"time"
	"unsafe"
)

const lineSize = 128 // hw.cachelinesize on Apple M1/M2/M3; Go's internal/cpu.CacheLinePadSize on arm64

type packed struct {
	n, sum atomic.Uint64
}

type packedPlain struct {
	n, sum uint64
}

type pad128Plain struct {
	n, sum uint64
	_      [lineSize - 16]byte
}

type pad64 struct {
	n, sum atomic.Uint64
	_      [64 - 16]byte
}

type pad128 struct {
	n, sum atomic.Uint64
	_      [lineSize - 16]byte
}

const recLen = 64

// records builds a seeded buffer of 4096 records of 64 bytes per worker
// (256 KiB), small enough to stay in the core's L2 so the hash workload
// measures compute plus counters, not DRAM.
func records(worker int) []byte {
	buf := make([]byte, 4096*recLen)
	x := uint64(0x9E3779B97F4A7C15) ^ uint64(worker+1)*0xBF58476D1CE4E5B9
	for i := range buf {
		x ^= x << 13
		x ^= x >> 7
		x ^= x << 17
		buf[i] = byte('a' + x%26)
	}
	return buf
}

func fnv(b []byte) uint64 {
	h := uint64(14695981039346656037)
	for _, c := range b {
		h ^= uint64(c)
		h *= 1099511628211
	}
	return h
}

// start is a spinning barrier: every worker waits until all are running, so
// the timed window has all of them hammering the counters at once.
type start struct {
	ready atomic.Int64
	go_   atomic.Bool
}

func (s *start) wait() {
	s.ready.Add(1)
	for !s.go_.Load() {
	}
}

func (s *start) release(n int) {
	for s.ready.Load() < int64(n) {
	}
	s.go_.Store(true)
}

func addrMod(p unsafe.Pointer) uintptr { return uintptr(p) % lineSize }

func runCounters(layout string, workers int, work string, ops int) (time.Duration, uint64, uintptr) {
	var (
		shared  packed
		pk      = make([]packed, workers)
		pp      = make([]packedPlain, workers)
		p128p   = make([]pad128Plain, workers)
		p64     = make([]pad64, workers)
		p128    = make([]pad128, workers)
		recs    = make([][]byte, workers)
		st      start
		wg      sync.WaitGroup
		hashing = work == "hash"
	)
	var base uintptr
	switch layout {
	case "shared":
		base = addrMod(unsafe.Pointer(&shared))
	case "packed":
		base = addrMod(unsafe.Pointer(&pk[0]))
	case "packed-plain":
		base = addrMod(unsafe.Pointer(&pp[0]))
	case "pad128-plain":
		base = addrMod(unsafe.Pointer(&p128p[0]))
	case "pad64":
		base = addrMod(unsafe.Pointer(&p64[0]))
	case "pad128", "local":
		base = addrMod(unsafe.Pointer(&p128[0]))
	default:
		fmt.Fprintln(os.Stderr, "unknown layout", layout)
		os.Exit(2)
	}
	if work != "tight" && work != "hash" {
		fmt.Fprintln(os.Stderr, "unknown work", work)
		os.Exit(2)
	}
	for w := range workers {
		recs[w] = records(w)
	}
	// v is what each operation adds to the byte-sum counter: the record's
	// hash low byte for "hash", the operation index low byte for "tight".
	for w := range workers {
		wg.Add(1)
		go func(w int) {
			defer wg.Done()
			buf := recs[w]
			const mask = 4096 - 1
			st.wait()
			switch layout {
			case "shared":
				for i := range ops {
					v := uint64(i & 0xff)
					if hashing {
						off := (i & mask) * recLen
						v = fnv(buf[off:off+recLen]) & 0xff
					}
					shared.n.Add(1)
					shared.sum.Add(v)
				}
			case "packed":
				c := &pk[w]
				for i := range ops {
					v := uint64(i & 0xff)
					if hashing {
						off := (i & mask) * recLen
						v = fnv(buf[off:off+recLen]) & 0xff
					}
					c.n.Add(1)
					c.sum.Add(v)
				}
			case "packed-plain":
				c := &pp[w]
				for i := range ops {
					v := uint64(i & 0xff)
					if hashing {
						off := (i & mask) * recLen
						v = fnv(buf[off:off+recLen]) & 0xff
					}
					c.n++
					c.sum += v
				}
			case "pad128-plain":
				c := &p128p[w]
				for i := range ops {
					v := uint64(i & 0xff)
					if hashing {
						off := (i & mask) * recLen
						v = fnv(buf[off:off+recLen]) & 0xff
					}
					c.n++
					c.sum += v
				}
			case "pad64":
				c := &p64[w]
				for i := range ops {
					v := uint64(i & 0xff)
					if hashing {
						off := (i & mask) * recLen
						v = fnv(buf[off:off+recLen]) & 0xff
					}
					c.n.Add(1)
					c.sum.Add(v)
				}
			case "pad128":
				c := &p128[w]
				for i := range ops {
					v := uint64(i & 0xff)
					if hashing {
						off := (i & mask) * recLen
						v = fnv(buf[off:off+recLen]) & 0xff
					}
					c.n.Add(1)
					c.sum.Add(v)
				}
			case "local":
				var n, sum uint64
				for i := range ops {
					v := uint64(i & 0xff)
					if hashing {
						off := (i & mask) * recLen
						v = fnv(buf[off:off+recLen]) & 0xff
					}
					n++
					sum += v
				}
				p128[w].n.Add(n)
				p128[w].sum.Add(sum)
			}
		}(w)
	}
	st.release(workers)
	t0 := time.Now()
	wg.Wait()
	d := time.Since(t0)

	var n, sum uint64
	switch layout {
	case "shared":
		n, sum = shared.n.Load(), shared.sum.Load()
	case "packed":
		for i := range pk {
			n += pk[i].n.Load()
			sum += pk[i].sum.Load()
		}
	case "packed-plain":
		for i := range pp {
			n += pp[i].n
			sum += pp[i].sum
		}
	case "pad128-plain":
		for i := range p128p {
			n += p128p[i].n
			sum += p128p[i].sum
		}
	case "pad64":
		for i := range p64 {
			n += p64[i].n.Load()
			sum += p64[i].sum.Load()
		}
	default:
		for i := range p128 {
			n += p128[i].n.Load()
			sum += p128[i].sum.Load()
		}
	}
	if n != uint64(workers*ops) {
		fmt.Fprintf(os.Stderr, "lost updates: n=%d want %d\n", n, workers*ops)
		os.Exit(1)
	}
	return d, n*1_000_003 ^ sum, base
}

// ---------------------------------------------------------------- SPSC ring

const ringSize = 1024

type ringPacked struct {
	head atomic.Uint64 // next slot the consumer reads; written by the consumer
	tail atomic.Uint64 // next slot the producer writes; written by the producer
	buf  [ringSize]uint64
}

type ringPadded struct {
	head atomic.Uint64
	_    [lineSize - 8]byte
	tail atomic.Uint64
	_    [lineSize - 8]byte
	buf  [ringSize]uint64
}

func ringRun(variant string, items int) (time.Duration, uint64, uintptr) {
	var st start
	var wg sync.WaitGroup
	var sum uint64
	var base uintptr
	wg.Add(2)
	switch variant {
	case "packed":
		r := new(ringPacked)
		base = addrMod(unsafe.Pointer(r))
		go func() { // producer
			defer wg.Done()
			st.wait()
			for i := range items {
				t := r.tail.Load()
				for t-r.head.Load() == ringSize {
				}
				r.buf[t%ringSize] = uint64(i)
				r.tail.Store(t + 1)
			}
		}()
		go func() { // consumer
			defer wg.Done()
			st.wait()
			var s uint64
			for range items {
				h := r.head.Load()
				for r.tail.Load() == h {
				}
				s += r.buf[h%ringSize]
				r.head.Store(h + 1)
			}
			sum = s
		}()
	case "padded", "cached":
		r := new(ringPadded)
		base = addrMod(unsafe.Pointer(r))
		cached := variant == "cached"
		go func() { // producer
			defer wg.Done()
			st.wait()
			var headSeen uint64
			for i := range items {
				t := r.tail.Load()
				if cached {
					if t-headSeen == ringSize {
						for headSeen = r.head.Load(); t-headSeen == ringSize; headSeen = r.head.Load() {
						}
					}
				} else {
					for t-r.head.Load() == ringSize {
					}
				}
				r.buf[t%ringSize] = uint64(i)
				r.tail.Store(t + 1)
			}
		}()
		go func() { // consumer
			defer wg.Done()
			st.wait()
			var s, tailSeen uint64
			for range items {
				h := r.head.Load()
				if cached {
					if tailSeen == h {
						for tailSeen = r.tail.Load(); tailSeen == h; tailSeen = r.tail.Load() {
						}
					}
				} else {
					for r.tail.Load() == h {
					}
				}
				s += r.buf[h%ringSize]
				r.head.Store(h + 1)
			}
			sum = s
		}()
	default:
		fmt.Fprintln(os.Stderr, "unknown ring variant", variant)
		os.Exit(2)
	}
	st.release(2)
	t0 := time.Now()
	wg.Wait()
	d := time.Since(t0)
	want := uint64(items) * uint64(items-1) / 2
	if sum != want {
		fmt.Fprintf(os.Stderr, "ring lost items: sum=%d want %d\n", sum, want)
		os.Exit(1)
	}
	return d, sum, base
}

func profile(path string) func() {
	if path == "" {
		return func() {}
	}
	f, err := os.Create(path)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	if err := pprof.StartCPUProfile(f); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	return func() { pprof.StopCPUProfile(); f.Close() }
}

func atoi(s string) int {
	n, err := strconv.Atoi(s)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
	return n
}

func main() {
	if len(os.Args) < 2 {
		usage()
	}
	switch os.Args[1] {
	case "layout":
		fmt.Printf("lineSize=%d GOARCH=%s NumCPU=%d GOMAXPROCS=%d\n", lineSize, runtime.GOARCH, runtime.NumCPU(), runtime.GOMAXPROCS(0))
		fmt.Printf("sizeof packed=%d pad64=%d pad128=%d\n", unsafe.Sizeof(packed{}), unsafe.Sizeof(pad64{}), unsafe.Sizeof(pad128{}))
		fmt.Printf("ringPacked: head@%d tail@%d buf@%d\n", unsafe.Offsetof(ringPacked{}.head), unsafe.Offsetof(ringPacked{}.tail), unsafe.Offsetof(ringPacked{}.buf))
		var rp ringPadded
		fmt.Printf("ringPadded: head@%d tail@%d buf@%d\n", unsafe.Offsetof(rp.head), unsafe.Offsetof(rp.tail), unsafe.Offsetof(rp.buf))
		for _, w := range []int{8} {
			fmt.Printf("workers=%d: packed slots per 128-byte line=%d, pad64=%d, pad128=%d\n", w,
				lineSize/int(unsafe.Sizeof(packed{})), lineSize/int(unsafe.Sizeof(pad64{})), lineSize/int(unsafe.Sizeof(pad128{})))
		}
	case "counters":
		if len(os.Args) < 6 {
			usage()
		}
		prof := ""
		if len(os.Args) > 6 {
			prof = os.Args[6]
		}
		stop := profile(prof)
		d, sum, base := runCounters(os.Args[2], atoi(os.Args[3]), os.Args[4], atoi(os.Args[5]))
		stop()
		ops := atoi(os.Args[3]) * atoi(os.Args[5])
		fmt.Printf("wall_ns=%d ns_per_op=%.3f mops=%.2f base_mod128=%d checksum=%d\n",
			d.Nanoseconds(), float64(d.Nanoseconds())/float64(ops), float64(ops)/float64(d.Nanoseconds())*1e3, base, sum)
	case "ring":
		if len(os.Args) < 4 {
			usage()
		}
		prof := ""
		if len(os.Args) > 4 {
			prof = os.Args[4]
		}
		stop := profile(prof)
		items := atoi(os.Args[3])
		d, sum, base := ringRun(os.Args[2], items)
		stop()
		fmt.Printf("wall_ns=%d ns_per_op=%.3f mops=%.2f base_mod128=%d checksum=%d\n",
			d.Nanoseconds(), float64(d.Nanoseconds())/float64(items), float64(items)/float64(d.Nanoseconds())*1e3, base, sum)
	default:
		usage()
	}
}

func usage() {
	fmt.Fprintln(os.Stderr, "usage: fsharing counters <shared|packed|packed-plain|pad128-plain|pad64|pad128|local> <workers> <tight|hash> <ops-per-worker> [cpuprofile]")
	fmt.Fprintln(os.Stderr, "       fsharing ring <packed|padded|cached> <items> [cpuprofile]")
	fmt.Fprintln(os.Stderr, "       fsharing layout")
	os.Exit(2)
}
