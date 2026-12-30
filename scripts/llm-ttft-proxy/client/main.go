// Command client keeps N answers streaming at once and reports the added time
// to first token: when the client had the first event minus when the stub wrote
// it. Both sides read the same clock because they run on the same machine.
package main

import (
	"bufio"
	"bytes"
	"encoding/json"
	"flag"
	"fmt"
	"net"
	"net/http"
	"os"
	"slices"
	"strconv"
	"strings"
	"sync"
	"time"
)

type user struct {
	added   []float64 // ms, first events that arrived in the measured window
	streams int       // whole answers that ended in the window
	errors  int
	firstEr string
}

func main() {
	addr := flag.String("addr", "127.0.0.1:18580", "host:port of the proxy")
	token := flag.String("token", "", "bearer token")
	n := flag.Int("n", 100, "streams open at once")
	tokens := flag.Int("tokens", 128, "events a whole answer must have")
	spread := flag.Duration("spread", 1900*time.Millisecond, "start the streams evenly over this time")
	warm := flag.Duration("warm", 6*time.Second, "warm-up that is not measured")
	d := flag.Duration("d", 12*time.Second, "measured window")
	flag.Parse()

	body, _ := json.Marshal(map[string]any{"model": "stub", "stream": true, "max_tokens": *tokens,
		"messages": []map[string]string{{"role": "user", "content": strings.Repeat("word ", 400)}}})
	request := fmt.Appendf(nil, "POST /v1/chat/completions HTTP/1.1\r\nHost: %s\r\nAuthorization: Bearer %s\r\n"+
		"Content-Type: application/json\r\nContent-Length: %d\r\n\r\n%s", *addr, *token, len(body), body)

	// Connect first, one at a time: the listen queue of macOS holds 128 entries,
	// and a server under load would refuse part of a burst.
	users := make([]user, *n)
	open := make([]net.Conn, *n)
	for i := range open {
		open[i] = dial(*addr)
	}
	fmt.Println("connected")

	start := time.Now()
	from, to := start.Add(*warm), start.Add(*warm+*d)
	var wg sync.WaitGroup
	for i := range users {
		wg.Add(1)
		go func() {
			defer wg.Done()
			time.Sleep(*spread * time.Duration(i) / time.Duration(*n))
			users[i].run(open[i], *addr, request, *tokens, from, to)
		}()
	}
	wg.Wait()

	var all []float64
	streams, errors, firstEr := 0, 0, ""
	for _, u := range users {
		all = append(all, u.added...)
		streams += u.streams
		errors += u.errors
		if firstEr == "" {
			firstEr = u.firstEr
		}
	}
	slices.Sort(all)
	at := func(q float64) float64 {
		if len(all) == 0 {
			return 0
		}
		return all[min(len(all)-1, int(q*float64(len(all))))]
	}
	json.NewEncoder(os.Stdout).Encode(map[string]any{
		"streams": *n, "firsts": len(all), "answers": streams, "errors": errors, "first_error": firstEr,
		"p50_ms": at(.50), "p90_ms": at(.90), "p99_ms": at(.99), "max_ms": at(1),
	})
}

func (u *user) run(nc net.Conn, addr string, request []byte, tokens int, from, to time.Time) {
	deadline := to.Add(100 * time.Millisecond)
	nc.SetDeadline(deadline)
	defer func() { nc.Close() }()
	r := bufio.NewReader(nc)
	for time.Now().Before(to) {
		err := u.stream(nc, r, request, tokens, from, to)
		if err != nil && time.Now().Before(to) {
			u.errors++
			if u.firstEr == "" {
				u.firstEr = err.Error()
			}
			time.Sleep(20 * time.Millisecond)
			nc.Close()
			nc = dial(addr)
			nc.SetDeadline(deadline)
			r.Reset(nc)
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

func (u *user) stream(nc net.Conn, r *bufio.Reader, request []byte, tokens int, from, to time.Time) error {
	if _, err := nc.Write(request); err != nil {
		return err
	}
	res, err := http.ReadResponse(r, nil)
	if err != nil {
		return err
	}
	defer res.Body.Close()
	if res.StatusCode != 200 {
		return fmt.Errorf("status %d", res.StatusCode)
	}
	events, done := 0, false
	lines := bufio.NewScanner(res.Body)
	for lines.Scan() {
		line := lines.Bytes()
		if len(line) == 0 {
			continue
		}
		if bytes.Equal(line, []byte("data: [DONE]")) {
			done = true
			continue
		}
		if events == 0 {
			now := time.Now()
			rest, ok := bytes.CutPrefix(line, []byte(`data: {"t":`))
			if !ok {
				return fmt.Errorf("unexpected line %.60q", line)
			}
			written, err := strconv.ParseInt(string(rest[:bytes.IndexByte(rest, ',')]), 10, 64)
			if err != nil {
				return err
			}
			if now.After(from) && now.Before(to) {
				u.added = append(u.added, float64(now.UnixNano()-written)/1e6)
			}
		}
		events++
	}
	if err := lines.Err(); err != nil {
		return err
	}
	if !done || events != tokens {
		return fmt.Errorf("answer ended after %d events", events)
	}
	if now := time.Now(); now.After(from) && now.Before(to) {
		u.streams++
	}
	return nil
}
