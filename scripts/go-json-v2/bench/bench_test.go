// Package bench times encoding/json on the seven corpora Go's own JSON
// benchmarks use ($GOROOT/src/encoding/json/internal/jsontest/_embed).
//
// The v1 API benchmarks (BenchmarkV1*) compile in both builds, so the same
// source measures the legacy v1 code (GOEXPERIMENT=nojsonv2) and the v1 API
// on the v2 engine (Go 1.27 default). BenchmarkV2* exist only in the default
// build. run.sh decompresses the corpora into $JSONV2_CORPUS first.
package bench

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"testing"

	"gojsonv2/corpus"
)

type entry struct {
	name string
	data []byte
	new  func() any
}

func load(tb testing.TB) []entry {
	dir := os.Getenv("JSONV2_CORPUS")
	if dir == "" {
		tb.Skip("JSONV2_CORPUS not set; run run.sh")
	}
	files, err := filepath.Glob(filepath.Join(dir, "*.json"))
	if err != nil || len(files) == 0 {
		tb.Fatalf("no corpus in %s: %v", dir, err)
	}
	sort.Strings(files)
	var out []entry
	for _, f := range files {
		b, err := os.ReadFile(f)
		if err != nil {
			tb.Fatal(err)
		}
		name := strings.TrimSuffix(filepath.Base(f), ".json")
		out = append(out, entry{name, b, corpus.Roots[name]})
	}
	return out
}

func BenchmarkV1Unmarshal(b *testing.B) {
	for _, e := range load(b) {
		b.Run(e.name+"/concrete", func(b *testing.B) {
			b.SetBytes(int64(len(e.data)))
			b.ReportAllocs()
			for b.Loop() {
				if err := json.Unmarshal(e.data, e.new()); err != nil {
					b.Fatal(err)
				}
			}
		})
		b.Run(e.name+"/any", func(b *testing.B) {
			b.SetBytes(int64(len(e.data)))
			b.ReportAllocs()
			for b.Loop() {
				var v any
				if err := json.Unmarshal(e.data, &v); err != nil {
					b.Fatal(err)
				}
			}
		})
	}
}

func BenchmarkV1Marshal(b *testing.B) {
	for _, e := range load(b) {
		v := e.new()
		if err := json.Unmarshal(e.data, v); err != nil {
			b.Fatal(err)
		}
		b.Run(e.name+"/concrete", func(b *testing.B) {
			b.SetBytes(int64(len(e.data)))
			b.ReportAllocs()
			for b.Loop() {
				if _, err := json.Marshal(v); err != nil {
					b.Fatal(err)
				}
			}
		})
	}
}

// BenchmarkV1Decoder reads the corpus through json.NewDecoder, the shape most
// HTTP handlers use.
func BenchmarkV1Decoder(b *testing.B) {
	for _, e := range load(b) {
		b.Run(e.name+"/concrete", func(b *testing.B) {
			b.SetBytes(int64(len(e.data)))
			b.ReportAllocs()
			for b.Loop() {
				if err := json.NewDecoder(bytes.NewReader(e.data)).Decode(e.new()); err != nil {
					b.Fatal(err)
				}
			}
		})
	}
}
