// Package leakgate fails a test binary that leaves leaked goroutines behind.
// It needs Go 1.27 or later and nothing outside the standard library.
//
//	func TestMain(m *testing.M) { leakgate.Main(m) }
package leakgate

import (
	"fmt"
	"os"
	"runtime"
	"runtime/pprof"
	"strings"
	"testing"
	"time"
)

// Settle is how long goroutines get to reach the point where they are stuck.
const Settle = 300 * time.Millisecond

// Main runs the tests, then exits with 1 if the runtime can prove that a
// goroutine they started can never continue.
func Main(m *testing.M) {
	code := m.Run()
	if code == 0 {
		if leaks := Leaks(); len(leaks) > 0 {
			fmt.Printf("leakgate: %d leaked goroutine(s)\n\n%s\n", len(leaks), strings.Join(leaks, "\n\n"))
			code = 1
		}
	}
	os.Exit(code)
}

// Leaks returns the stack of every goroutine the runtime reports as leaked.
func Leaks() []string {
	time.Sleep(Settle)
	runtime.GC() // retires the shared blocks a small sync.Mutex can hide in
	var b strings.Builder
	if err := pprof.Lookup("goroutineleak").WriteTo(&b, 2); err != nil {
		return []string{"goroutineleak profile: " + err.Error()}
	}
	var leaks []string
	for _, g := range strings.Split(strings.TrimSpace(b.String()), "\n\n") {
		// The text form lists every goroutine; the leaked ones say so.
		if head, _, _ := strings.Cut(g, "\n"); strings.Contains(head, "(leaked)") {
			leaks = append(leaks, g)
		}
	}
	return leaks
}
