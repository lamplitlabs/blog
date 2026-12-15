package core

import (
	"errors"
	"testing"
)

const sample = "2026-12-01T10:00:00Z granite-1 done 1000\n" +
	"2026-12-01T10:05:00Z willow-2 nothing-to-do 500\n" +
	"2026-12-01T10:09:00Z fjord-3 failed 250\n"

func TestParse(t *testing.T) {
	runs, err := Parse(sample)
	if err != nil || len(runs) != 3 || runs[1].Outcome != NothingToDo || len(runs[0].Digest) != 64 {
		t.Fatalf("Parse = %v, %v", runs, err)
	}
	if _, err := Parse("nope"); !errors.Is(err, ErrShape) {
		t.Fatalf("want ErrShape, got %v", err)
	}
}

func TestScore(t *testing.T) {
	runs, _ := Parse(sample)
	want := 1750.0
	if got := TokensPerDone(runs); got != want {
		t.Fatalf("TokensPerDone = %v, want %v", got, want)
	}
}
