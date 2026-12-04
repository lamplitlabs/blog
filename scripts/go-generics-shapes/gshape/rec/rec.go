// Package rec holds the record type and the generic "library" functions of
// the "Go generics and GC shapes" post. They live in their own package, the
// way a generic helper usually comes from a library, so every call from main
// is a cross-package call the compiler may or may not inline.
package rec

import "cmp"

// Rec is a 16-byte record: a sort key, an id and a score.
type Rec struct {
	Key   uint64
	ID    uint32
	Score float32
}

// Less orders records by key. Value receiver, so both Rec and *Rec have it.
func (r Rec) Less(o Rec) bool { return r.Key < o.Key }

// PLess is the same order for pointers (what a *Rec instantiation calls).
func (r *Rec) PLess(o *Rec) bool { return r.Key < o.Key }

// Lesser is the constraint of the method-based generic functions.
type Lesser[T any] interface {
	Less(T) bool
}

// PLesser is Lesser for pointer element types.
type PLesser[T any] interface {
	PLess(T) bool
}

// LessI is the plain (non-generic) interface for the []interface variant.
type LessI interface {
	Key64() uint64
}

// Key64 makes Rec and *Rec satisfy LessI.
func (r Rec) Key64() uint64 { return r.Key }

// MaxBy returns the largest element by T's Less method. Instantiated with a
// value type, the method set is known per shape; with a pointer type, every
// pointer shares one GC shape (go.shape.*uint8) and Less is called through
// the dictionary.
func MaxBy[T Lesser[T]](xs []T) T {
	best := xs[0]
	for _, x := range xs[1:] {
		if best.Less(x) {
			best = x
		}
	}
	return best
}

// MaxByP is MaxBy for pointer element types with a pointer-receiver method.
func MaxByP[T PLesser[T]](xs []T) T {
	best := xs[0]
	for _, x := range xs[1:] {
		if best.PLess(x) {
			best = x
		}
	}
	return best
}

// MaxFunc takes the comparison as a func value instead of a method, the
// shape of slices.MaxFunc and slices.SortFunc.
func MaxFunc[T any](xs []T, less func(a, b T) bool) T {
	best := xs[0]
	for _, x := range xs[1:] {
		if less(best, x) {
			best = x
		}
	}
	return best
}

// MaxFuncNoInline is MaxFunc with inlining switched off, which is what a
// caller gets once the generic function is too big for the inline budget
// (80 nodes): the func value is then called indirectly per element.
//
//go:noinline
func MaxFuncNoInline[T any](xs []T, less func(a, b T) bool) T {
	best := xs[0]
	for _, x := range xs[1:] {
		if less(best, x) {
			best = x
		}
	}
	return best
}

// MaxKey compares keys obtained through a type parameter constrained by
// cmp.Ordered, with the key function passed in.
func MaxKey[T any, K cmp.Ordered](xs []T, key func(T) K) T {
	best := xs[0]
	bk := key(best)
	for _, x := range xs[1:] {
		if k := key(x); k > bk {
			best, bk = x, k
		}
	}
	return best
}

// MaxOrdered is the cmp.Ordered max over plain keys: one shape per basic
// type, so the comparison is a machine instruction.
func MaxOrdered[T cmp.Ordered](xs []T) T {
	best := xs[0]
	for _, x := range xs[1:] {
		if x > best {
			best = x
		}
	}
	return best
}

// MaxConcrete is the hand-written version for []Rec.
func MaxConcrete(xs []Rec) Rec {
	best := xs[0]
	for _, x := range xs[1:] {
		if best.Key < x.Key {
			best = x
		}
	}
	return best
}

// MaxConcreteP is the hand-written version for []*Rec.
func MaxConcreteP(xs []*Rec) *Rec {
	best := xs[0]
	for _, x := range xs[1:] {
		if best.Key < x.Key {
			best = x
		}
	}
	return best
}

// MaxIface is the pre-generics version: a slice of interface values.
func MaxIface(xs []LessI) LessI {
	best := xs[0]
	bk := best.Key64()
	for _, x := range xs[1:] {
		if k := x.Key64(); k > bk {
			best, bk = x, k
		}
	}
	return best
}

// LessOf is the smallest possible method-constrained generic. It always
// inlines, yet the inlined body still calls Less through the dictionary.
func LessOf[T Lesser[T]](a, b T) bool { return a.Less(b) }
