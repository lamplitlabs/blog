//go:build goexperiment.jsonv2

package bench

import (
	"encoding/json"
	"encoding/json/jsontext"
	jsonv2 "encoding/json/v2"
	"os"
	"testing"
)

// BenchmarkOptionCost answers "which v1 option makes the v1 API slower than
// v2?" on the two cases where it was: Unmarshal into `any` and Marshal of a
// concrete type. Each sub-benchmark is v2 with DefaultOptionsV1 minus one
// option. Run with: -test.bench OptionCost (not part of run.sh's main loop).
func BenchmarkOptionCost(b *testing.B) {
	if os.Getenv("JSONV2_OPTCOST") == "" {
		b.Skip("set JSONV2_OPTCOST=1")
	}
	drops := []struct {
		name string
		opt  jsonv2.Options
	}{
		{"none", nil},
		{"AllowDuplicateNames", jsontext.AllowDuplicateNames(false)},
		{"AllowInvalidUTF8", jsontext.AllowInvalidUTF8(false)},
		{"PreserveRawStrings", jsontext.PreserveRawStrings(false)},
		{"EscapeForHTML+JS", jsonv2.JoinOptions(jsontext.EscapeForHTML(false), jsontext.EscapeForJS(false))},
		{"Deterministic", jsonv2.Deterministic(false)},
		{"MatchCaseInsensitiveNames", jsonv2.MatchCaseInsensitiveNames(false)},
		{"MergeWithLegacySemantics", json.MergeWithLegacySemantics(false)},
		{"all (plain v2)", json.DefaultOptionsV1()}, // replaced below
		{"none-again", nil}, // control for drift within a run
	}
	for _, e := range load(b) {
		if e.name != "golang_source" && e.name != "citm_catalog" && e.name != "twitter_status" {
			continue
		}
		v := e.new()
		if err := json.Unmarshal(e.data, v); err != nil {
			b.Fatal(err)
		}
		for _, d := range drops {
			opts := []jsonv2.Options{json.DefaultOptionsV1()}
			if d.name == "all (plain v2)" {
				opts = nil
			} else if d.opt != nil {
				opts = append(opts, d.opt)
			}
			b.Run(e.name+"/UnmarshalAny/drop="+d.name, func(b *testing.B) {
				b.SetBytes(int64(len(e.data)))
				b.ReportAllocs()
				for b.Loop() {
					var x any
					if err := jsonv2.Unmarshal(e.data, &x, opts...); err != nil {
						b.Fatal(err)
					}
				}
			})
			b.Run(e.name+"/Marshal/drop="+d.name, func(b *testing.B) {
				b.SetBytes(int64(len(e.data)))
				b.ReportAllocs()
				for b.Loop() {
					if _, err := jsonv2.Marshal(v, opts...); err != nil {
						b.Fatal(err)
					}
				}
			})
		}
	}
}
