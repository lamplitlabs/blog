// Command stub answers like a streaming model server: a pause before the first
// token, then one Server-Sent Event per token at a steady pace. Every event
// carries the wall-clock time at which it was written, so a client on the same
// machine can tell how long the event was on its way.
package main

import (
	"container/heap"
	"flag"
	"fmt"
	"io"
	"log"
	"net/http"
	"time"
)

type sleeper struct {
	due  time.Time
	wake chan struct{}
}

type byDue []sleeper

func (q byDue) Len() int           { return len(q) }
func (q byDue) Less(i, j int) bool { return q[i].due.Before(q[j].due) }
func (q byDue) Swap(i, j int)      { q[i], q[j] = q[j], q[i] }
func (q *byDue) Push(x any)        { *q = append(*q, x.(sleeper)) }
func (q *byDue) Pop() any {
	old := *q
	last := old[len(old)-1]
	*q = old[:len(old)-1]
	return last
}

var queue = make(chan sleeper, 1<<16)

// clock wakes sleepers by watching the time, at the price of one busy core.
// macOS groups timers to save power, so time.Sleep would be late.
func clock() {
	var q byDue
	for {
		for more := true; more; {
			select {
			case s := <-queue:
				heap.Push(&q, s)
			default:
				more = false
			}
		}
		for now := time.Now(); len(q) > 0 && !now.Before(q[0].due); {
			close(heap.Pop(&q).(sleeper).wake)
		}
	}
}

func until(t time.Time) {
	s := sleeper{t, make(chan struct{})}
	queue <- s
	<-s.wake
}

func main() {
	addr := flag.String("addr", "127.0.0.1:9100", "listen address")
	first := flag.Duration("first", 90*time.Millisecond, "wait before the first token")
	gap := flag.Duration("gap", 14*time.Millisecond, "wait between tokens")
	tokens := flag.Int("tokens", 128, "tokens per answer")
	flag.Parse()
	go clock()

	http.HandleFunc("/v1/chat/completions", func(w http.ResponseWriter, r *http.Request) {
		due := time.Now().Add(*first)
		io.Copy(io.Discard, r.Body)
		w.Header().Set("Content-Type", "text/event-stream")
		out := http.NewResponseController(w)
		for i := range *tokens {
			until(due)
			fmt.Fprintf(w, "data: {\"t\":%d,\"choices\":[{\"index\":0,\"delta\":{\"content\":\" token%d\"}}]}\n\n", time.Now().UnixNano(), i)
			if out.Flush() != nil {
				return
			}
			due = due.Add(*gap)
		}
		io.WriteString(w, "data: [DONE]\n\n")
	})
	log.Fatal(http.ListenAndServe(*addr, nil))
}
