// Command cost times the goroutineleak profile against a plain runtime.GC() in
// the same process, in pairs, over a live heap and a number of parked goroutines.
//
//	go run ./cost [-pairs 21]
package main

import (
	"flag"
	"fmt"
	"io"
	"os"
	"os/exec"
	"runtime"
	"runtime/pprof"
	"slices"
	"sync/atomic"
	"time"
)

type node struct {
	next *node
	_    [7]uint64
}

func check(err error) {
	if err != nil {
		panic(err)
	}
}

func ms(d time.Duration) float64 { return float64(d.Microseconds()) / 1000 }

func median(d []time.Duration) time.Duration {
	slices.Sort(d)
	return d[len(d)/2]
}

// pause returns the stop-the-world time of the worst collection since number n.
// The runtime adds up all the stops of one collection.
func pause(before uint32) time.Duration {
	var m runtime.MemStats
	runtime.ReadMemStats(&m)
	var worst uint64
	for i := before; i < m.NumGC; i++ {
		worst = max(worst, m.PauseNs[i%256])
	}
	return time.Duration(worst)
}

// watch spins on the clock and keeps the longest gap it sees: what a busy
// goroutine of the same program feels, measured without the runtime's own count.
func watch(stop *atomic.Bool, worst *atomic.Int64) {
	last := time.Now()
	for !stop.Load() {
		now := time.Now()
		if gap := int64(now.Sub(last)); gap > worst.Load() {
			worst.Store(gap)
		}
		last = now
	}
}

func numGC() uint32 {
	var m runtime.MemStats
	runtime.ReadMemStats(&m)
	return m.NumGC
}

func child(heapMB, goroutines int, chain bool, pairs int) {
	nodes := make([]*node, heapMB<<20/64)
	for i := range nodes {
		nodes[i] = &node{}
		if i > 0 {
			nodes[i].next = nodes[i-1]
		}
	}
	// Healthy waiters: main holds every channel, so none of them is a leak. In a
	// chain, goroutine i holds the only other reference to the channel of i+1,
	// so the detector finds them one after another.
	var held []chan int
	if chain {
		first := make(chan int)
		held = append(held, first)
		cur := first
		for range goroutines {
			next := make(chan int)
			go func(in, out chan int) { out <- <-in }(cur, next)
			cur = next
		}
	} else {
		for range goroutines {
			c := make(chan int)
			held = append(held, c)
			go func() { <-c }()
		}
	}
	time.Sleep(200 * time.Millisecond)
	prof := pprof.Lookup("goroutineleak")
	runtime.GC()
	check(prof.WriteTo(io.Discard, 0))
	var gc, leak, gcPause, leakPause, gcGap, leakGap []time.Duration
	var stop atomic.Bool
	var worst atomic.Int64
	go watch(&stop, &worst)
	for range pairs {
		n := numGC()
		worst.Store(0)
		t := time.Now()
		runtime.GC()
		gc = append(gc, time.Since(t))
		gcGap = append(gcGap, time.Duration(worst.Load()))
		gcPause = append(gcPause, pause(n))
		n = numGC()
		worst.Store(0)
		t = time.Now()
		check(prof.WriteTo(io.Discard, 0))
		leak = append(leak, time.Since(t))
		leakGap = append(leakGap, time.Duration(worst.Load()))
		leakPause = append(leakPause, pause(n))
	}
	stop.Store(true)
	fmt.Printf("%.2f\t%.2f\t%.2f\t%.2f\t%.2f\t%.2f\t%d\n", ms(median(gc)), ms(median(leak)), ms(median(gcPause)), ms(median(leakPause)), ms(median(gcGap)), ms(median(leakGap)), prof.Count())
	runtime.KeepAlive(nodes)
	runtime.KeepAlive(held)
}

func main() {
	heap := flag.Int("heap", -1, "live heap in MB (runs one case in this process)")
	gs := flag.Int("goroutines", 0, "parked goroutines")
	chain := flag.Bool("chain", false, "each goroutine holds the next one's channel")
	pairs := flag.Int("pairs", 21, "pairs per case")
	flag.Parse()
	if *heap >= 0 {
		child(*heap, *gs, *chain, *pairs)
		return
	}
	fmt.Printf("# %s %s/%s GOMAXPROCS=%d, medians of %d pairs, milliseconds\n", runtime.Version(), runtime.GOOS, runtime.GOARCH, runtime.GOMAXPROCS(0), *pairs)
	fmt.Println("heap_mb\tgoroutines\tshape\tgc_ms\tleak_profile_ms\tgc_pause_ms\tleak_pause_ms\tgc_gap_ms\tleak_gap_ms\treported")
	for _, c := range []struct {
		heap, gs int
		chain    bool
	}{{10, 100, false}, {10, 10000, false}, {10, 100000, false}, {500, 100, false}, {500, 10000, false}, {500, 100000, false}, {10, 100, true}, {10, 1000, true}, {10, 10000, true}} {
		out, err := exec.Command(os.Args[0], "-heap", fmt.Sprint(c.heap), "-goroutines", fmt.Sprint(c.gs), fmt.Sprintf("-chain=%t", c.chain), "-pairs", fmt.Sprint(*pairs)).Output()
		check(err)
		shape := "flat"
		if c.chain {
			shape = "chain"
		}
		fmt.Printf("%d\t%d\t%s\t%s", c.heap, c.gs, shape, out)
	}
}
