// Command load is a closed-loop HTTP/1.1 load generator that needs nothing but
// the Go standard library. Every connection is one goroutine: it writes a fixed
// request, reads the whole answer, checks it and starts again.
//
// It prints one JSON object: requests per second and exact percentiles for the
// answers that finished inside the measured window, and the number of answers in
// every second from the first connection on, warm-up included.
package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"slices"
	"sync"
	"time"
)

type conn struct {
	lat     []uint32 // microseconds, measured window only
	seconds []int
	errors  int // inside the measured window
	early   int // before it
	firstEr string
}

func main() {
	addr := flag.String("addr", "127.0.0.1:8080", "host:port of the server")
	path := flag.String("path", "/", "request path")
	body := flag.String("body", "", "request body; when set the request is a POST")
	expect := flag.String("expect", "", "text every answer must hold")
	c := flag.Int("c", 256, "connections")
	warm := flag.Duration("warm", 5*time.Second, "warm-up that is not measured")
	d := flag.Duration("d", 10*time.Second, "measured window")
	flag.Parse()

	method := "GET"
	if *body != "" {
		method = "POST"
	}
	request := fmt.Appendf(nil, "%s %s HTTP/1.1\r\nHost: %s\r\n", method, *path, *addr)
	if *body != "" {
		request = fmt.Appendf(request, "Content-Type: application/json\r\nContent-Length: %d\r\n", len(*body))
	}
	request = append(append(request, "\r\n"...), *body...)

	// Connect first, one at a time: the listen queue of macOS holds 128 entries,
	// and a server under load would refuse part of a burst.
	conns := make([]conn, *c)
	open := make([]net.Conn, *c)
	for i := range open {
		open[i] = dial(*addr)
	}
	fmt.Println("connected")

	start := time.Now()
	from, to := start.Add(*warm), start.Add(*warm+*d)
	var wg sync.WaitGroup
	for i := range conns {
		wg.Add(1)
		go func() {
			defer wg.Done()
			conns[i].run(open[i], *addr, request, []byte(*expect), start, from, to)
		}()
	}
	wg.Wait()

	var all []uint32
	errors, early, firstEr := 0, 0, ""
	seconds := make([]int, int((*warm+*d)/time.Second))
	for i := range conns {
		all = append(all, conns[i].lat...)
		errors += conns[i].errors
		early += conns[i].early
		if firstEr == "" {
			firstEr = conns[i].firstEr
		}
		for s, n := range conns[i].seconds {
			if s < len(seconds) {
				seconds[s] += n
			}
		}
	}
	slices.Sort(all)
	at := func(q float64) float64 {
		if len(all) == 0 {
			return 0
		}
		return float64(all[min(len(all)-1, int(q*float64(len(all))))]) / 1000
	}
	json.NewEncoder(os.Stdout).Encode(map[string]any{
		"connections": *c, "answers": len(all), "errors": errors, "warmup_errors": early, "first_error": firstEr,
		"req_s":  float64(len(all)) / d.Seconds(),
		"p50_ms": at(.50), "p90_ms": at(.90), "p99_ms": at(.99), "p999_ms": at(.999), "max_ms": at(1),
		"per_second": seconds,
	})
}

func (c *conn) run(nc net.Conn, addr string, request, expect []byte, start, from, to time.Time) {
	fail := func(err error) {
		if time.Now().Before(from) {
			c.early++
			time.Sleep(20 * time.Millisecond)
			return
		}
		c.errors++
		if c.firstEr == "" {
			c.firstEr = err.Error()
		}
		time.Sleep(20 * time.Millisecond)
	}
	// An answer still open when the window closes is dropped.
	deadline := to.Add(100 * time.Millisecond)
	nc.SetDeadline(deadline)
	r := bufio.NewReaderSize(nc, 4096)
	reconnect := func() {
		nc.Close()
		nc = dial(addr)
		nc.SetDeadline(deadline)
		r.Reset(nc)
	}
	defer func() { nc.Close() }()
	var got bytes.Buffer
	for time.Now().Before(to) {
		t := time.Now()
		if _, err := nc.Write(request); err != nil {
			fail(err)
			reconnect()
			continue
		}
		res, err := http.ReadResponse(r, nil)
		if err == nil {
			got.Reset()
			_, err = io.Copy(&got, res.Body)
			res.Body.Close()
		}
		now := time.Now()
		if now.After(to) {
			return
		}
		if err == nil && (res.StatusCode != 200 || !bytes.Contains(got.Bytes(), expect)) {
			err = fmt.Errorf("status %d, body %.60q", res.StatusCode, got.Bytes())
		}
		if err != nil {
			fail(err)
			reconnect()
			continue
		}
		s := int(now.Sub(start) / time.Second)
		for len(c.seconds) <= s {
			c.seconds = append(c.seconds, 0)
		}
		c.seconds[s]++
		if !now.Before(from) {
			c.lat = append(c.lat, uint32(now.Sub(t).Microseconds()))
		}
		if res.Close {
			reconnect()
		}
	}
}

func dial(addr string) net.Conn {
	for {
		nc, err := net.DialTimeout("tcp", addr, 5*time.Second)
		if err == nil {
			return nc
		}
		time.Sleep(20 * time.Millisecond)
	}
}
