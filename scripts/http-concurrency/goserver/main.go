// Command goserver is the Go side of both posts, and with -stub the downstream
// service that every /wait handler calls.
package main

import (
	"bytes"
	"encoding/json"
	"flag"
	"io"
	"log"
	"net/http"
	"strings"
	"time"
)

type req struct {
	ID   int    `json:"id"`
	Name string `json:"name"`
}

// echo decodes the body, runs work, and encodes the same value again.
func echo(work func() error) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		var in req
		if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
			http.Error(w, err.Error(), http.StatusBadRequest)
			return
		}
		if err := work(); err != nil {
			http.Error(w, err.Error(), http.StatusBadGateway)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(in)
	}
}

// clock returns a function that blocks its caller for d. One goroutine watches
// the clock and wakes the callers in order, at the price of one busy core.
// time.Sleep is not used: macOS groups timers to save power, and a sleep of
// 20 ms took up to 94 ms in a process of the job that ran this.
func clock(d time.Duration) func() {
	type sleeper struct {
		due  time.Time
		wake chan struct{}
	}
	queue := make(chan sleeper, 1<<16)
	go func() {
		for s := range queue {
			for time.Now().Before(s.due) {
			}
			close(s.wake)
		}
	}()
	return func() {
		s := sleeper{time.Now().Add(d), make(chan struct{})}
		queue <- s
		<-s.wake
	}
}

func main() {
	addr := flag.String("addr", "127.0.0.1:8080", "listen address")
	downstream := flag.String("downstream", "http://127.0.0.1:9000/", "service that /wait calls")
	stub := flag.Duration("stub", 0, "be the downstream: wait this long, answer 140 bytes")
	flag.Parse()

	if *stub > 0 {
		wait := clock(*stub)
		answer := []byte(`{"status":"ok","pad":"` + strings.Repeat("x", 116) + `"}`)
		http.HandleFunc("/", func(w http.ResponseWriter, r *http.Request) {
			wait()
			w.Header().Set("Content-Type", "application/json")
			w.Write(answer)
		})
		log.Fatal(http.ListenAndServe(*addr, nil))
	}

	// The default transport keeps 2 idle connections per host. With 1,000
	// callers it would open a new connection for almost every request.
	client := &http.Client{Transport: &http.Transport{MaxIdleConns: 4096, MaxIdleConnsPerHost: 4096}}
	call := func(w io.Writer) error {
		res, err := client.Get(*downstream)
		if err != nil {
			return err
		}
		defer res.Body.Close()
		_, err = io.Copy(w, res.Body)
		return err
	}
	http.HandleFunc("/echo", echo(func() error { return nil }))
	http.HandleFunc("/echo-wait", echo(func() error { return call(io.Discard) }))
	http.HandleFunc("/wait", func(w http.ResponseWriter, r *http.Request) {
		var body bytes.Buffer
		if err := call(&body); err != nil {
			http.Error(w, err.Error(), http.StatusBadGateway)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		w.Write(body.Bytes())
	})
	log.Fatal(http.ListenAndServe(*addr, nil))
}
