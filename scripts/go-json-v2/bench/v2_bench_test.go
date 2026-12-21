//go:build goexperiment.jsonv2

package bench

import (
	"bytes"
	jsonv2 "encoding/json/v2"
	"testing"
)

func BenchmarkV2Unmarshal(b *testing.B) {
	for _, e := range load(b) {
		b.Run(e.name+"/concrete", func(b *testing.B) {
			b.SetBytes(int64(len(e.data)))
			b.ReportAllocs()
			for b.Loop() {
				if err := jsonv2.Unmarshal(e.data, e.new()); err != nil {
					b.Fatal(err)
				}
			}
		})
		b.Run(e.name+"/any", func(b *testing.B) {
			b.SetBytes(int64(len(e.data)))
			b.ReportAllocs()
			for b.Loop() {
				var v any
				if err := jsonv2.Unmarshal(e.data, &v); err != nil {
					b.Fatal(err)
				}
			}
		})
	}
}

func BenchmarkV2Marshal(b *testing.B) {
	for _, e := range load(b) {
		v := e.new()
		if err := jsonv2.Unmarshal(e.data, v); err != nil {
			b.Fatal(err)
		}
		b.Run(e.name+"/concrete", func(b *testing.B) {
			b.SetBytes(int64(len(e.data)))
			b.ReportAllocs()
			for b.Loop() {
				if _, err := jsonv2.Marshal(v); err != nil {
					b.Fatal(err)
				}
			}
		})
	}
}

func BenchmarkV2Decoder(b *testing.B) {
	for _, e := range load(b) {
		b.Run(e.name+"/concrete", func(b *testing.B) {
			b.SetBytes(int64(len(e.data)))
			b.ReportAllocs()
			for b.Loop() {
				if err := jsonv2.UnmarshalRead(bytes.NewReader(e.data), e.new()); err != nil {
					b.Fatal(err)
				}
			}
		})
	}
}
