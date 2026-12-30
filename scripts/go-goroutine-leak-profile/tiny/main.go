// Command tiny shows when a leaked sync.Mutex is missing from the profile.
//
// A sync.Mutex is 8 bytes without pointers, so on its own it goes to the tiny
// allocator, which packs small values into shared 16-byte blocks. The garbage
// collector works on whole blocks: the block a P is still filling counts as
// live, and so does a block with any other live value in it.
//
// Each process takes the profile once: half of them at once, half after runtime.GC().
//
//	go run ./tiny [-runs 100]
package main

import (
	"bytes"
	"flag"
	"fmt"
	"os"
	"os/exec"
	"runtime"
	"runtime/pprof"
	"sync"
	"time"
	"unsafe"
)

type withPointer struct {
	mu   sync.Mutex
	name *string
}

type padded struct {
	mu sync.Mutex
	_  [8]byte
}

var neighbour *int32

func lockTwice(mu *sync.Mutex) {
	mu.Lock()
	mu.Lock()
}

var variants = []struct {
	name  string
	size  uintptr
	leaks int
	run   func()
}{
	{"bare mutex", unsafe.Sizeof(sync.Mutex{}), 1, func() { go lockTwice(new(sync.Mutex)) }},
	{"bare mutex next to a live int32", unsafe.Sizeof(sync.Mutex{}), 1, func() {
		// Allocate pairs until both values land in the same 16-byte block.
		for {
			n, mu := new(int32), new(sync.Mutex)
			if uintptr(unsafe.Pointer(n))/16 == uintptr(unsafe.Pointer(mu))/16 {
				neighbour = n
				go lockTwice(mu)
				return
			}
		}
	}},
	{"mutex padded to 16 bytes", unsafe.Sizeof(padded{}), 1, func() { go lockTwice(&new(padded).mu) }},
	{"mutex in a struct with a pointer", unsafe.Sizeof(withPointer{}), 1, func() { go lockTwice(&new(withPointer).mu) }},
	{"1,000 bare mutexes", unsafe.Sizeof(sync.Mutex{}), 1000, func() {
		for range 1000 {
			go lockTwice(new(sync.Mutex))
		}
	}},
}

func check(err error) {
	if err != nil {
		panic(err)
	}
}

func leaked() (n int) {
	var buf bytes.Buffer
	check(pprof.Lookup("goroutineleak").WriteTo(&buf, 1))
	_, err := fmt.Sscanf(buf.String(), "goroutineleak profile: total %d", &n)
	check(err)
	return n
}

func main() {
	one := flag.Int("variant", -1, "run one variant in this process")
	gcFirst := flag.Bool("gc", false, "with -variant: call runtime.GC before the profile")
	runs := flag.Int("runs", 100, "processes per variant")
	flag.Parse()
	if *one >= 0 {
		variants[*one].run()
		time.Sleep(50 * time.Millisecond)
		if *gcFirst {
			runtime.GC()
		}
		fmt.Println(leaked())
		runtime.KeepAlive(neighbour)
		return
	}
	fmt.Printf("# %s %s/%s GOMAXPROCS=%d\n", runtime.Version(), runtime.GOOS, runtime.GOARCH, runtime.GOMAXPROCS(0))
	fmt.Println("variant\tbytes\tprocesses\tgoroutines_leaked\treported_at_once\treported_after_gc")
	for i, v := range variants {
		var total [2]int
		for range *runs {
			for k, gc := range []string{"-gc=false", "-gc=true"} {
				out, err := exec.Command(os.Args[0], "-variant", fmt.Sprint(i), gc).Output()
				check(err)
				var n int
				_, err = fmt.Sscan(string(out), &n)
				check(err)
				total[k] += n
			}
		}
		fmt.Printf("%s\t%d\t%d\t%d\t%d\t%d\n", v.name, v.size, *runs, v.leaks**runs, total[0], total[1])
	}
}
