package store

import (
	"testing"

	"example.com/ledger/internal/core"
)

func TestRoundTrip(t *testing.T) {
	runs, _ := core.Parse("2026-12-01T10:00:00Z granite-1 done 1000\n")
	s, err := Open()
	if err != nil {
		t.Fatal(err)
	}
	if err := s.Insert(runs); err != nil {
		t.Fatal(err)
	}
	if n, _ := s.TokensByOutcome(core.Done); n != 1000 {
		t.Fatalf("got %d", n)
	}
}
