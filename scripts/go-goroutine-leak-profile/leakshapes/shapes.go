// Package leakshapes holds small functions that each start one goroutine that
// gets stuck, plus two healthy ones to compare against.
package leakshapes

import (
	"context"
	"net"
	"runtime"
	"sync"
	"time"
)

// Shape is one way for a goroutine to get stuck, or a healthy one to compare.
type Shape struct {
	Name  string
	Stuck bool // true: this goroutine can never finish its work
	What  string
	Run   func()
}

var (
	globalCh  = make(chan int)
	registry  = map[string]chan int{}
	keepAlive any
)

// All is every shape, in the order of the post's table.
var All = []Shape{
	{"timeout-sender", true, "caller timed out, result sent on an unbuffered channel", func() {
		ch := make(chan int)
		go func() { time.Sleep(5 * time.Millisecond); ch <- 1 }()
		select {
		case <-ch:
		case <-time.After(time.Millisecond):
		}
	}},
	{"range-no-close", true, "worker ranges over a jobs channel nobody closes", func() {
		jobs := make(chan int)
		go func() {
			for range jobs {
			}
		}()
		jobs <- 1
	}},
	{"waitgroup-missing-done", true, "WaitGroup.Wait after an early return skipped Done", func() {
		wg := new(sync.WaitGroup)
		wg.Add(2)
		go func() { wg.Done() }()
		go func() { wg.Wait() }()
	}},
	{"mutex-never-unlocked", true, "Lock on a mutex an error path left locked", func() {
		mu := new(sync.Mutex)
		mu.Lock()
		go func() { mu.Lock() }()
	}},
	{"ctx-no-cancel", true, "waits on a cancellable context whose cancel was dropped", func() {
		ctx, cancel := context.WithCancel(context.Background())
		_ = cancel
		go func() { <-ctx.Done() }()
	}},
	{"nil-channel", true, "receives from a nil channel", func() {
		var ch chan int
		go func() { <-ch }()
	}},
	{"global-channel", true, "sends on a package-level channel nobody reads", func() {
		go func() { globalCh <- 1 }()
	}},
	{"registry-map", true, "waits on a channel still listed in a global map", func() {
		ch := make(chan int)
		registry["job-1"] = ch
		go func() { <-ch }()
	}},
	{"live-struct-field", true, "waits on a channel in a struct a running goroutine holds", func() {
		s := &struct{ done chan int }{make(chan int)}
		go func() { <-s.done }()
		go func() {
			for {
				time.Sleep(time.Hour)
				runtime.KeepAlive(s)
			}
		}()
	}},
	{"ticker-loop", true, "ticker loop whose stop channel is never closed", func() {
		stop := make(chan int)
		go func() {
			t := time.NewTicker(time.Hour)
			defer t.Stop()
			for {
				select {
				case <-t.C:
				case <-stop:
					return
				}
			}
		}()
	}},
	{"sleep-loop", true, "polls in a time.Sleep loop with no exit", func() {
		go func() {
			for {
				time.Sleep(time.Hour)
			}
		}()
	}},
	{"network-read", true, "reads from a connection with no deadline", func() {
		l, err := net.Listen("tcp", "127.0.0.1:0")
		check(err)
		c, err := net.Dial("tcp", l.Addr().String())
		check(err)
		keepAlive = []any{l, c}
		go func() { c.Read(make([]byte, 1)) }()
	}},
	{"healthy-worker", false, "a background worker the program still holds and uses", func() {
		jobs := make(chan int)
		keepAlive = jobs
		go func() {
			for range jobs {
			}
		}()
	}},
	{"finishes-late", false, "a goroutine that is slow but will finish", func() {
		go func() { time.Sleep(400 * time.Millisecond) }()
	}},
}

func check(err error) {
	if err != nil {
		panic(err)
	}
}
