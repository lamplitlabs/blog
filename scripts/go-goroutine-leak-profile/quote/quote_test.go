package quote

import (
	"context"
	"errors"
	"testing"
	"time"

	"leakprofile/leakgate"
)

func TestMain(m *testing.M) { leakgate.Main(m) }

func TestPrice(t *testing.T) {
	got, err := Price(t.Context(), func(string) (int, error) { return 1299, nil }, "lamp")
	if err != nil || got != 1299 {
		t.Fatalf("got %d, %v", got, err)
	}
}

func TestPriceGivesUp(t *testing.T) {
	ctx, cancel := context.WithTimeout(t.Context(), 10*time.Millisecond)
	defer cancel()
	slow := func(string) (int, error) { time.Sleep(50 * time.Millisecond); return 1299, nil }
	if _, err := Price(ctx, slow, "lamp"); !errors.Is(err, context.DeadlineExceeded) {
		t.Fatalf("got %v, want a deadline error", err)
	}
}
