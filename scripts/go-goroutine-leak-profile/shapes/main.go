// Command shapes runs every shape of package leakshapes in its own process and
// asks four checks about it:
//
//	leak_profile  Go 1.27's goroutineleak profile names at least one goroutine
//	after_gc      the same, with a runtime.GC() before the profile
//	synctest      testing/synctest ends the test with its deadlock message
//	count         more goroutines exist after the shape than before it
//
//	go run ./shapes [-runs 20]
package main

import (
	"bytes"
	"flag"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"runtime/pprof"
	"strings"
	"time"

	"leakprofile/leakshapes"
)

func check(err error) {
	if err != nil {
		panic(err)
	}
}

func one(s leakshapes.Shape, gcFirst bool) {
	before := runtime.NumGoroutine()
	s.Run()
	time.Sleep(50 * time.Millisecond)
	after := runtime.NumGoroutine()
	if gcFirst {
		runtime.GC()
	}
	var buf bytes.Buffer
	check(pprof.Lookup("goroutineleak").WriteTo(&buf, 1))
	var leaked int
	_, err := fmt.Sscanf(buf.String(), "goroutineleak profile: total %d", &leaked)
	check(err)
	fmt.Println(leaked, after-before)
}

// bubble reports what synctest said: "deadlock", "pass" or "timeout". go test
// always passes a timeout (10 minutes by default); 3 s keeps this short.
func bubble(testBin, name string) string {
	cmd := exec.Command(testBin, "-test.run", "^TestShape$", "-test.timeout", "3s")
	cmd.Env = append(os.Environ(), "SHAPE="+name)
	out, err := cmd.CombinedOutput()
	switch {
	case strings.Contains(string(out), "test timed out"):
		return "timeout"
	case err == nil:
		return "pass"
	case strings.Contains(string(out), "blocked goroutines remain"):
		return "deadlock"
	}
	return "other: " + strings.SplitN(string(out), "\n", 2)[0]
}

func main() {
	name := flag.String("shape", "", "run one shape in this process")
	gcFirst := flag.Bool("gc", false, "with -shape: call runtime.GC before the profile")
	runs := flag.Int("runs", 20, "processes per shape")
	flag.Parse()
	if *name != "" {
		for _, s := range leakshapes.All {
			if s.Name == *name {
				one(s, *gcFirst)
				return
			}
		}
		fmt.Fprintln(os.Stderr, "no such shape")
		os.Exit(2)
	}
	dir, err := os.MkdirTemp("", "shapes")
	check(err)
	defer os.RemoveAll(dir)
	testBin := filepath.Join(dir, "leakshapes.test")
	build := exec.Command("go", "test", "-c", "-o", testBin, "./leakshapes")
	build.Stderr = os.Stderr
	check(build.Run())

	fmt.Println("shape\tstuck\truns\tleak_profile\tafter_gc\tsynctest\tcount\twhat")
	for _, s := range leakshapes.All {
		count := 0
		var prof [2]int
		said := map[string]int{}
		for range *runs {
			for k, gc := range []string{"-gc=false", "-gc=true"} {
				out, err := exec.Command(os.Args[0], "-shape", s.Name, gc).Output()
				check(err)
				var l, d int
				_, err = fmt.Sscan(string(out), &l, &d)
				check(err)
				if l > 0 {
					prof[k]++
				}
				if k == 0 && d > 0 {
					count++
				}
			}
			said[bubble(testBin, s.Name)]++
		}
		fmt.Printf("%s\t%t\t%d\t%d\t%d\t%s\t%d\t%s\n", s.Name, s.Stuck, *runs, prof[0], prof[1],
			strings.TrimSuffix(strings.TrimPrefix(fmt.Sprint(said), "map["), "]"), count, s.What)
	}
}
