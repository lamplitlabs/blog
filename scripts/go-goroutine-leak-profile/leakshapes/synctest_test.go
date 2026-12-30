package leakshapes

import (
	"os"
	"testing"
	"testing/synctest"
)

// TestShape runs the shape named in $SHAPE inside a synctest bubble. The shapes
// command starts it once per run, because a stuck bubble ends the process.
func TestShape(t *testing.T) {
	name := os.Getenv("SHAPE")
	if name == "" {
		t.Skip("set SHAPE")
	}
	for _, s := range All {
		if s.Name == name {
			synctest.Test(t, func(t *testing.T) { s.Run() })
			return
		}
	}
	t.Fatal("no such shape")
}
