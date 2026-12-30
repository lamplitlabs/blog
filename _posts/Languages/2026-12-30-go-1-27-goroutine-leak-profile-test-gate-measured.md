---
layout: post
title: "Go 1.27's Goroutine Leak Profile as a Test Gate: What It Catches and Misses"
date: 2026-12-30 06:00:00 +0100
categories: languages go
tags: [go, golang, goroutines, concurrency, testing, ci, pprof, automation, ai-sdlc]
author: manishtiwari25
description: "Go 1.27 can name goroutines that will never wake up. We turn that into a 50-line test gate, try it on 63 real bugs, and show the six leaks it cannot see."
image:
  path: /assets/img/headers/languages/go-goroutine-leak-profile-test-gate.webp
  alt: "Header graphic titled Make go test fail on a leaked goroutine. A test output panel says leakgate: 1 leaked goroutine, blocked on a channel send in quote.Price. Below it, 12 kinds of stuck goroutine are drawn as blocks: 6 green ones were reported by the Go 1.27 leak profile and 6 red ones were never reported."
---

This function asks a supplier for a price and gives up after a deadline. It has
a test for the answer and a test for the deadline, and both pass:

```go
func Price(ctx context.Context, ask Supplier, item string) (int, error) {
	ch := make(chan answer)
	go func() {
		cents, err := ask(item)
		ch <- answer{cents, err}
	}()
	select {
	case a := <-ch:
		return a.cents, a.err
	case <-ctx.Done():
		return 0, fmt.Errorf("price of %s: %w", item, ctx.Err())
	}
}
```

It also leaks. When the deadline wins, nobody reads from `ch` any more, so the
goroutine waits on its send until the process ends. Every slow supplier call
leaves one more behind.

Go 1.27 can find this one by itself. Its
[release notes](https://go.dev/doc/go1.27) make the `goroutineleak` profile
generally available, after a trial in Go 1.26. We turned it into a check that
fails `go test`, then looked for the leaks it does not see.

## The gate

The whole gate is one 49-line file. It needs Go 1.27 and nothing outside the
standard library. Here it is without its imports
([full file](https://github.com/lamplitlabs/blog/blob/main/scripts/go-goroutine-leak-profile/leakgate/leakgate.go)):

```go
package leakgate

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
```

`go test` builds one binary per package, so each package you want to guard needs
this line in a test file:

```go
func TestMain(m *testing.M) { leakgate.Main(m) }
```

To try it on the function above:

```bash
git clone --depth 1 https://github.com/lamplitlabs/blog
cd blog/scripts/go-goroutine-leak-profile
go test -trimpath ./quote
```

![Terminal output of two test runs. The first go test of the quote package prints PASS, then leakgate reports 1 leaked goroutine, blocked on a channel send in quote.Price.func1 at quote.go line 22 and created at line 20, and the run ends with FAIL. After sed changes the channel to make(chan answer, 1), the same command prints ok.](/assets/img/posts/languages/go-goroutine-leak-profile-test-gate-demo.webp){: width="1500" height="616" }

The report names the line that is stuck and the line that started the goroutine.
The fix is room for one value in the channel, `make(chan answer, 1)`, so the late
send succeeds and the goroutine ends. We ran the test binary 100 times with the
bug and 100 times with the fix. The gate failed all of the first and none of the
second.

## How the runtime knows

The detector is the garbage collector. The release notes put the rule this way:
if a goroutine is blocked on a channel or lock, and nothing that can still run is
able to reach that channel or lock, the goroutine can never wake up.

So a report comes with a reason, unlike a goroutine count, which only says that
something is still there. The rule also tells you what will be missed. If
running code or a global variable can still reach the channel, the runtime has
to assume that somebody might use it.

## What it catches and what it misses

We wrote 12 goroutines that never finish and two healthy ones, and ran each in
its own process, 20 times per check. The other two checks are common
alternatives:

- **[`testing/synctest`](https://pkg.go.dev/testing/synctest)** runs a test in a
  "bubble" and expects every goroutine in it to exit.
- **A goroutine count** compares the number before and after. Uber's
  [goleak](https://github.com/uber-go/goleak) builds on the same idea and adds
  retries and ignore lists. We ran the plain count, not goleak.

![Table of 14 goroutines against three checks, 20 processes per cell. The leak profile reports six stuck kinds: a late send, a range over an unclosed channel, a WaitGroup with a missing Done, a locked mutex, a context whose cancel was dropped and a nil channel. It is quiet for a package-level channel, a channel in a global map, a channel a live goroutine holds, a ticker loop, a sleep loop and a network read. synctest and the goroutine count notice all twelve, synctest three times only through the test timeout, but both also report the two healthy goroutines.](/assets/img/posts/languages/go-goroutine-leak-profile-test-gate-matrix.webp){: width="1500" height="1010" }

The leak profile found six of the twelve, and it was quiet on both healthy
goroutines. The six it missed fall into two groups:

- **Something can still reach the channel.** It is a package variable, sits in a
  global map, or belongs to a goroutine that is still running.
- **The goroutine is not blocked on a channel or lock for good.** A ticker loop
  and a sleep loop keep waking up, and a network read waits for the outside world.

The other two checks noticed all twelve, but they also flagged both healthy
goroutines. That is by design: they ask "is anything left?", which is the right
question for a test that should clean up fully. In three cases `synctest` had no
verdict of its own and the test ran into its timeout. Its documentation says that
locking a mutex and network I/O do not count as durably blocked, and neither does
a channel made outside the bubble.

This suggests a split:

- Put the leak profile on every package. In our runs it raised no false alarm, so
  a failure is worth reading.
- Use `synctest` or goleak in packages that promise to stop everything they start.

## On 63 real bugs

Our twelve cases are small and made up. The Go source tree has better ones: 63
programs that reproduce concurrency bugs from CockroachDB, Kubernetes, Docker,
etcd, gRPC and others. They come from the
[GoBench](https://doi.org/10.1109/CGO51591.2021.9370317) study, and Go's own tests
use them for this profile. We ran each one 50 times and took a profile 300 ms
after the program's own.

| Result | Programs |
| --- | ---: |
| Leak reported in all 50 runs | 55 |
| Leak reported in some runs | 7 |
| Never reported | 1 |

Most of the gap is not the detector's fault. In 129 of the 3,150 runs no
goroutine was left at all, because the bug depends on timing and did not happen.
The one program that was never reported, from Docker, is in that group.

That leaves 49 runs in which a goroutine was stuck and nothing was reported. All
49 belong to one program, `Cockroach584`.

Two cautions. The Go team tested the feature against these programs, so expect
your own code to do worse. And "reported" means at least one goroutine: in ten
other programs, some runs also had goroutines that the profile did not list. We
did not check which of those were really stuck.

## A small mutex can hide

`Cockroach584` locks a mutex twice. That should be an easy case, yet it was
reported in 1 of 50 runs. We think the reason is where Go stores the mutex.

A `sync.Mutex` is 8 bytes and holds no pointers. Go packs such small values
together into shared 16-byte blocks, and the garbage collector keeps or frees
a whole block. If a neighbour in the block is in use, the mutex looks reachable
too, and so the goroutine waiting for it does not count as leaked.

![Diagram of two 16-byte memory blocks. In the first, a live int32 sits beside an 8-byte leaked mutex; the live value keeps the block, and the leak was reported in 0 of 100 runs. In the second, the mutex has 8 bytes of padding and the block to itself, and the leak was reported in 100 of 100 runs.](/assets/img/posts/languages/go-goroutine-leak-profile-test-gate-mutex.webp){: width="1500" height="700" }

We tested that explanation in three ways:

| Leaked mutex | Reported at once | Reported after `runtime.GC()` |
| --- | ---: | ---: |
| On its own, 8 bytes | 0 of 100 | 100 of 100 |
| Next to a value in use | 0 of 100 | 0 of 100 |
| Padded to 16 bytes | 100 of 100 | 100 of 100 |

- **On its own**, the mutex is hidden by the block Go is still filling. One
  garbage collection retires that block, which is why the gate calls
  `runtime.GC()` first.
- **Next to a value in use**, it stays hidden.
- **`Cockroach584` with 8 bytes of padding** added to its struct was reported in
  50 of 50 runs.

Don't pad your structs for this. A mutex in a struct that also holds a pointer,
a map, a slice or a string is not packed this way. Just don't read a quiet profile as proof that no lock is stuck.

## What it costs

Taking the profile runs a special garbage collection. We timed it against a plain
`runtime.GC()`, in pairs, with healthy waiting goroutines. The machine was busy,
so here are both recorded runs, each the median of 21 pairs:

| Live heap | Waiting goroutines | `runtime.GC()` | Leak profile |
| --- | --- | ---: | ---: |
| 10 MB | 10,000 | 12 and 31 ms | 17 and 46 ms |
| 500 MB | 10,000 | 127 and 187 ms | 128 and 196 ms |
| 500 MB | 100,000 | 184 and 253 ms | 215 and 377 ms |
| 10 MB | 1,000 in a chain | 4 and 5 ms | 379 and 1,023 ms |
| 10 MB | 10,000 in a chain | 9 and 6 ms | 8,580 and 2,402 ms |

Most test binaries have far fewer goroutines than this, so there the gate's 300 ms
wait costs more than the profile.

The last two rows are the case to know before you use it in production. In a
chain, each goroutine holds the channel that the next one waits for, as in a long
pipeline. The runtime then finds them alive one after another, and has to look
again after each step. A chain of 1,000 is unusual, but it took about 90 to 200
times as long as a normal collection. The runtime counted 179 and 420 ms of
stopped time per profile, spread over many shorter pauses.

For a running service, `net/http/pprof` serves the profile at
`/debug/pprof/goroutineleak`. Add `?debug=1` to get only the leaked goroutines,
grouped by stack. With `?debug=2` you get every goroutine, and the leaked ones are
marked `(leaked)`. Keep that endpoint private, like the rest of `pprof`. Our
[pprof guide]({% post_url Languages/2026-10-31-go-pprof-profiling-guide-cpu-goroutine-mutex %})
covers the other profiles.

## Why this suits coding agents

A leak like the one in `Price` is easy to miss in review, whoever wrote the code.
The function reads well and its tests are green. A gate turns the leak into a
failed command with a file and a line number, which an agent can act on without a
person explaining it.

We also added the gate to 24 patches that coding agents wrote for
[an earlier post]({% post_url AI/2026-11-23-ai-sdlc-parallel-agent-prs-merge-queue-measured %}).
It found nothing. Only six of them start a goroutine, all in tests, so this shows
that the gate stays quiet on ordinary changes, not that agents write no leaks.

Because it lives in `go test`, it needs no new CI step. Any tool that runs your
tests before a merge picks it up. That includes [Hive](https://hivefleet.dev), our
tool for running a fleet of coding agents, where
[each job is proved with the project's own check](https://hivefleet.dev/docs/sdlc/).

## Limits

- **A leak has to happen in a test.** Without the deadline test, the gate would
  have passed `Price`. Test the timeout and error paths.
- **300 ms is a guess.** A goroutine that gets stuck later than that is missed.
  Raise `Settle` if your code waits longer.
- **One machine.** All of this ran on Go 1.27.5 on an Apple silicon Mac with 12
  threads. The hiding mutex depends on how the runtime stores small values, which
  can change between releases.
- **The timings are rough.** The two runs differ by more than three times in one
  row of the table. Trust the pattern, not the digits.

The code and raw results are in
[`scripts/go-goroutine-leak-profile`](https://github.com/lamplitlabs/blog/tree/main/scripts/go-goroutine-leak-profile)
and
[`scripts/data/go-goroutine-leak-profile`](https://github.com/lamplitlabs/blog/tree/main/scripts/data/go-goroutine-leak-profile).

## Sources

- Go 1.27 release notes: [Goroutine leak profile](https://go.dev/doc/go1.27), and
  the [Go 1.26 notes](https://go.dev/doc/go1.26) with a worked example.
- The proposal: [golang/go#74609](https://github.com/golang/go/issues/74609).
- Saioc, Lee, Møller and Chabbi, 2025:
  [Dynamic Partial Deadlock Detection and Recovery via Garbage Collection](https://doi.org/10.1145/3676641.3715990).
- Yuan and others, 2021:
  [GoBench: A Benchmark Suite of Real-World Go Concurrency Bugs](https://doi.org/10.1109/CGO51591.2021.9370317).
- Go documentation: [`testing/synctest`](https://pkg.go.dev/testing/synctest).
