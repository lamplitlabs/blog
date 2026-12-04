// gshape is the workload of the "Go generics and GC shapes" post. It runs
// one cell of the experiment per process, so /usr/bin/time -l can count
// cycles and instructions for that cell alone:
//
//	gshape scan <variant> <n> <passes> [cpuprofile]
//	gshape sort <variant> <n> <rounds> [cpuprofile]
//
// scan: find the record with the largest key in a slice of <n> records,
// <passes> times over. The records are 16-byte rec.Rec values with seeded
// pseudo-random keys. Only the way the comparison is expressed changes:
//
//	concrete        rec.MaxConcrete([]Rec), a hand-written loop
//	gen-method      rec.MaxBy[Rec]: generic, calls T's Less method
//	gen-func        rec.MaxFunc[Rec] with a func literal (slices.MaxFunc style)
//	gen-func-noinl  rec.MaxFuncNoInline[Rec]: the same, not inlined
//	gen-lessof      a hand-written loop calling rec.LessOf[Rec] (inlined)
//	gen-key         rec.MaxKey[Rec, uint64] with a key func
//	iface           rec.MaxIface([]LessI): pre-generics interface values
//	concrete-ptr    rec.MaxConcreteP([]*Rec), hand-written
//	gen-method-ptr  rec.MaxByP[*Rec]: every pointer shares one GC shape
//	gen-func-ptr    rec.MaxFunc[*Rec] with a func literal
//	ordered-u64     rec.MaxOrdered[uint64] over the keys alone
//	concrete-u64    a hand-written loop over the same []uint64
//	none            set up the data and do nothing (setup baseline)
//
// The []*Rec slice points into one contiguous []Rec in order, so the pointer
// variants pay for the indirection, not for cache misses on scattered nodes.
//
// sort: sort <n> records by key, <rounds> times, from the same unsorted copy
// each round (the copy is outside the timed window):
//
//	sort-interface  sort.Sort on a type implementing sort.Interface
//	sort-slice      sort.Slice with a less closure (reflection swapper)
//	slices-func     slices.SortFunc([]Rec, cmp.Compare on Key)
//	slices-func-ptr slices.SortFunc([]*Rec, cmp.Compare on Key)
//	slices-u64      slices.Sort([]uint64) of the keys alone (the floor)
//	none            the copies only (setup baseline)
//
// Every run prints ns_per_op (timed window / (n*passes) or / rounds) and a
// checksum that must be identical across the variants of one kind.
package main

import (
	"cmp"
	"fmt"
	"os"
	"runtime"
	"runtime/pprof"
	"slices"
	"sort"
	"strconv"
	"time"

	"example.com/gshape/rec"
)

var sinkRec rec.Rec
var sinkU64 uint64

func makeRecs(n int) []rec.Rec {
	xs := make([]rec.Rec, n)
	s := uint64(0x9E3779B97F4A7C15)
	for i := range xs {
		// xorshift64*: seeded, the same data in every run and variant.
		s ^= s >> 12
		s ^= s << 25
		s ^= s >> 27
		k := s * 2685821657736338717
		xs[i] = rec.Rec{Key: k, ID: uint32(i), Score: float32(i%997) / 997}
	}
	return xs
}

type byKey []rec.Rec

func (b byKey) Len() int           { return len(b) }
func (b byKey) Less(i, j int) bool { return b[i].Key < b[j].Key }
func (b byKey) Swap(i, j int)      { b[i], b[j] = b[j], b[i] }

func maxU64(xs []uint64) uint64 {
	best := xs[0]
	for _, x := range xs[1:] {
		if x > best {
			best = x
		}
	}
	return best
}

func runScan(variant string, n, passes int) (time.Duration, uint64) {
	base := makeRecs(n)
	ptrs := make([]*rec.Rec, n)
	ifs := make([]rec.LessI, n)
	keys := make([]uint64, n)
	for i := range base {
		ptrs[i] = &base[i]
		ifs[i] = base[i]
		keys[i] = base[i].Key
	}
	var sum uint64
	start := time.Now()
	switch variant {
	case "concrete":
		for p := 0; p < passes; p++ {
			r := rec.MaxConcrete(base)
			sum += r.Key ^ uint64(p)
		}
	case "gen-method":
		for p := 0; p < passes; p++ {
			r := rec.MaxBy(base)
			sum += r.Key ^ uint64(p)
		}
	case "gen-func":
		for p := 0; p < passes; p++ {
			r := rec.MaxFunc(base, func(a, b rec.Rec) bool { return a.Key < b.Key })
			sum += r.Key ^ uint64(p)
		}
	case "gen-func-noinl":
		for p := 0; p < passes; p++ {
			r := rec.MaxFuncNoInline(base, func(a, b rec.Rec) bool { return a.Key < b.Key })
			sum += r.Key ^ uint64(p)
		}
	case "gen-key":
		for p := 0; p < passes; p++ {
			r := rec.MaxKey(base, func(r rec.Rec) uint64 { return r.Key })
			sum += r.Key ^ uint64(p)
		}
	case "gen-lessof":
		for p := 0; p < passes; p++ {
			best := base[0]
			for _, x := range base[1:] {
				if rec.LessOf(best, x) {
					best = x
				}
			}
			sum += best.Key ^ uint64(p)
		}
	case "iface":
		for p := 0; p < passes; p++ {
			r := rec.MaxIface(ifs)
			sum += r.Key64() ^ uint64(p)
		}
	case "concrete-ptr":
		for p := 0; p < passes; p++ {
			r := rec.MaxConcreteP(ptrs)
			sum += r.Key ^ uint64(p)
		}
	case "gen-method-ptr":
		for p := 0; p < passes; p++ {
			r := rec.MaxByP(ptrs)
			sum += r.Key ^ uint64(p)
		}
	case "gen-func-ptr":
		for p := 0; p < passes; p++ {
			r := rec.MaxFunc(ptrs, func(a, b *rec.Rec) bool { return a.Key < b.Key })
			sum += r.Key ^ uint64(p)
		}
	case "ordered-u64":
		for p := 0; p < passes; p++ {
			sum += rec.MaxOrdered(keys) ^ uint64(p)
		}
	case "concrete-u64":
		for p := 0; p < passes; p++ {
			sum += maxU64(keys) ^ uint64(p)
		}
	case "none":
		for p := 0; p < passes; p++ {
			sum += base[n-1].Key ^ uint64(p)
		}
	default:
		fail("unknown scan variant " + variant)
	}
	el := time.Since(start)
	runtime.KeepAlive(ptrs)
	runtime.KeepAlive(ifs)
	return el, sum
}

func runSort(variant string, n, rounds int) (time.Duration, uint64) {
	src := makeRecs(n)
	work := make([]rec.Rec, n)
	ptrs := make([]*rec.Rec, n)
	keys := make([]uint64, n)
	var el time.Duration
	var sum uint64
	for r := 0; r < rounds; r++ {
		copy(work, src)
		for i := range work {
			ptrs[i] = &work[i]
			keys[i] = work[i].Key
		}
		start := time.Now()
		switch variant {
		case "sort-interface":
			sort.Sort(byKey(work))
		case "sort-slice":
			sort.Slice(work, func(i, j int) bool { return work[i].Key < work[j].Key })
		case "slices-func":
			slices.SortFunc(work, func(a, b rec.Rec) int { return cmp.Compare(a.Key, b.Key) })
		case "slices-func-ptr":
			slices.SortFunc(ptrs, func(a, b *rec.Rec) int { return cmp.Compare(a.Key, b.Key) })
		case "slices-u64":
			slices.Sort(keys)
		case "none":
		default:
			fail("unknown sort variant " + variant)
		}
		el += time.Since(start)
		// Checksum: position-weighted keys, so a wrong order changes it.
		for i := 0; i < n; i += n / 64 {
			var k uint64
			switch variant {
			case "slices-func-ptr":
				k = ptrs[i].Key
			case "slices-u64":
				k = keys[i]
			case "none":
				k = src[i].Key // unsorted: its checksum is the setup's own
			default:
				k = work[i].Key
			}
			sum += k * uint64(i+1)
		}
	}
	return el, sum
}

func fail(msg string) {
	fmt.Fprintln(os.Stderr, msg)
	os.Exit(2)
}

func main() {
	if len(os.Args) < 5 {
		fail("usage: gshape scan|sort <variant> <n> <passes|rounds> [cpuprofile]")
	}
	kind, variant := os.Args[1], os.Args[2]
	n, err1 := strconv.Atoi(os.Args[3])
	reps, err2 := strconv.Atoi(os.Args[4])
	if err1 != nil || err2 != nil || n < 64 || reps < 1 {
		fail("bad n or count")
	}
	if len(os.Args) > 5 {
		f, err := os.Create(os.Args[5])
		if err != nil {
			fail(err.Error())
		}
		if err := pprof.StartCPUProfile(f); err != nil {
			fail(err.Error())
		}
		defer f.Close()
		defer pprof.StopCPUProfile()
	}
	var el time.Duration
	var sum uint64
	var perOp float64
	switch kind {
	case "scan":
		el, sum = runScan(variant, n, reps)
		perOp = float64(el.Nanoseconds()) / float64(n*reps)
	case "sort":
		el, sum = runSort(variant, n, reps)
		perOp = float64(el.Nanoseconds()) / float64(reps)
	default:
		fail("unknown kind " + kind)
	}
	sinkU64 = sum
	fmt.Printf("kind=%s variant=%s n=%d reps=%d ns_per_op=%.4f elapsed_ns=%d checksum=%d\n",
		kind, variant, n, reps, perOp, el.Nanoseconds(), sum)
}
