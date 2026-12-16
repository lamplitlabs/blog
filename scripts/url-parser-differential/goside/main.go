// Go side of the URL parser differential bench (run by bench.py).
//
//	goside parse < urls.json              host/port as net/url sees it
//	goside fetch lab.json < urls.json     GET each URL with net/http
//	goside versions
//
// The lab resolver: the Transport's DialContext maps the names in lab.json
// (docs.example.test -> ::1, localhost -> 127.0.0.1) and fails any other .test
// name, so nothing leaves the machine. Redirects are not followed.
package main

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"net/http"
	"net/url"
	"os"
	"runtime"
	"strings"
	"time"
)

type view struct {
	Host  *string `json:"host,omitempty"`
	Port  *int    `json:"port"`
	Error string  `json:"error,omitempty"`
}

func short(err error) string {
	s := fmt.Sprintf("%T: %v", err, err)
	if len(s) > 200 {
		s = s[:200]
	}
	return s
}

func parseView(raw string) view {
	u, err := url.Parse(raw)
	if err != nil {
		return view{Error: short(err)}
	}
	h := u.Hostname()
	v := view{Host: &h}
	if p := u.Port(); p != "" {
		var n int
		fmt.Sscanf(p, "%d", &n)
		v.Port = &n
	}
	return v
}

func main() {
	if len(os.Args) < 2 {
		fmt.Fprintln(os.Stderr, "usage: goside parse|fetch lab.json|versions")
		os.Exit(2)
	}
	enc := json.NewEncoder(os.Stdout)
	enc.SetEscapeHTML(false)
	if os.Args[1] == "versions" {
		enc.Encode(map[string]string{"go": runtime.Version()})
		return
	}
	var urls []string
	if err := json.NewDecoder(os.Stdin).Decode(&urls); err != nil {
		panic(err)
	}
	switch os.Args[1] {
	case "parse":
		for _, u := range urls {
			enc.Encode(map[string]any{"url": u, "views": map[string]view{"go-net/url": parseView(u)}})
		}
	case "fetch":
		var lab struct {
			DNS map[string]string `json:"dns"`
		}
		b, err := os.ReadFile(os.Args[2])
		if err != nil {
			panic(err)
		}
		if err := json.Unmarshal(b, &lab); err != nil {
			panic(err)
		}
		d := &net.Dialer{Timeout: 2 * time.Second}
		tr := &http.Transport{
			Proxy: nil,
			DialContext: func(ctx context.Context, network, addr string) (net.Conn, error) {
				host, port, err := net.SplitHostPort(addr)
				if err != nil {
					return nil, err
				}
				key := strings.TrimSuffix(strings.ToLower(host), ".")
				if a, ok := lab.DNS[key]; ok {
					return d.DialContext(ctx, network, net.JoinHostPort(a, port))
				}
				if strings.HasSuffix(key, ".test") {
					return nil, fmt.Errorf("lab: no such .test name %q", host)
				}
				return d.DialContext(ctx, network, addr)
			},
		}
		c := &http.Client{Transport: tr, Timeout: 2 * time.Second,
			CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
		for _, u := range urls {
			r, err := c.Get(u)
			if err != nil {
				enc.Encode(map[string]any{"url": u, "error": short(err)})
				continue
			}
			body, _ := io.ReadAll(io.LimitReader(r.Body, 2000))
			r.Body.Close()
			enc.Encode(map[string]any{"url": u, "status": r.StatusCode, "body": string(body)})
		}
	}
}
