// Package quote asks a slow supplier for a price and gives up after a deadline.
package quote

import (
	"context"
	"fmt"
)

// Supplier returns the price of an item in cents.
type Supplier func(item string) (int, error)

type answer struct {
	cents int
	err   error
}

// Price returns the supplier's price, or an error when ctx ends first.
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
