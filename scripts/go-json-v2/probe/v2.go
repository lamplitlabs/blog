//go:build goexperiment.jsonv2

package main

import (
	"encoding/json"
	"encoding/json/jsontext"
	jsonv2 "encoding/json/v2"
	"strings"
)

const legacyBuild = false

// v1Options names every option in json.DefaultOptionsV1, in the order the
// documentation lists them, with a setter.
var v1Options = []struct {
	Name string
	Set  func(bool) jsonv2.Options
}{
	{"CallMethodsWithLegacySemantics", json.CallMethodsWithLegacySemantics},
	{"FormatByteArrayAsArray", json.FormatByteArrayAsArray},
	{"FormatBytesWithLegacySemantics", json.FormatBytesWithLegacySemantics},
	{"FormatDurationAsNano", json.FormatDurationAsNano},
	{"MatchCaseSensitiveDelimiter", json.MatchCaseSensitiveDelimiter},
	{"MergeWithLegacySemantics", json.MergeWithLegacySemantics},
	{"OmitEmptyWithLegacySemantics", json.OmitEmptyWithLegacySemantics},
	{"ParseBytesWithLooseRFC4648", json.ParseBytesWithLooseRFC4648},
	{"ParseTimeWithLooseRFC3339", json.ParseTimeWithLooseRFC3339},
	{"ReportErrorsWithLegacySemantics", json.ReportErrorsWithLegacySemantics},
	{"StringifyWithLegacySemantics", json.StringifyWithLegacySemantics},
	{"UnmarshalArrayFromAnyLength", json.UnmarshalArrayFromAnyLength},
	{"Deterministic", jsonv2.Deterministic},
	{"FormatNilMapAsNull", jsonv2.FormatNilMapAsNull},
	{"FormatNilSliceAsNull", jsonv2.FormatNilSliceAsNull},
	{"MatchCaseInsensitiveNames", jsonv2.MatchCaseInsensitiveNames},
	{"jsontext.AllowDuplicateNames", jsontext.AllowDuplicateNames},
	{"jsontext.AllowInvalidUTF8", jsontext.AllowInvalidUTF8},
	{"jsontext.EscapeForHTML", jsontext.EscapeForHTML},
	{"jsontext.EscapeForJS", jsontext.EscapeForJS},
	{"jsontext.PreserveRawStrings", jsontext.PreserveRawStrings},
}

func setterFor(name string) func(bool) jsonv2.Options {
	for _, o := range v1Options {
		if o.Name == name || strings.TrimPrefix(o.Name, "jsontext.") == name {
			return o.Set
		}
	}
	panic("unknown option " + name)
}

func with(opts ...jsonv2.Options) (marshalFn, unmarshalFn) {
	return func(v any) ([]byte, error) { return jsonv2.Marshal(v, opts...) },
		func(b []byte, v any) error { return jsonv2.Unmarshal(b, v, opts...) }
}

func runV2() {
	m, u := with()
	for _, c := range cases {
		emit(row{"v2", c.Name, c.Diff, c.Option, c.run(m, u)})
	}
	// v2 plus only the option(s) the documentation names for this difference.
	for _, c := range cases {
		var opts []jsonv2.Options
		for _, name := range strings.Split(c.Option, "+") {
			opts = append(opts, setterFor(name)(true))
		}
		m, u := with(opts...)
		emit(row{"v2+opt", c.Name, c.Diff, c.Option, c.run(m, u)})
	}
	// The usual migration step for v1's case-insensitive names: v2 plus
	// MatchCaseInsensitiveNames alone, without MatchCaseSensitiveDelimiter.
	m, u = with(jsonv2.MatchCaseInsensitiveNames(true))
	for _, c := range cases {
		emit(row{"v2+MatchCaseInsensitiveNames", c.Name, c.Diff, c.Option, c.run(m, u)})
	}
	// v2 with the whole v1 set: should equal mode v1.
	m, u = with(json.DefaultOptionsV1())
	for _, c := range cases {
		emit(row{"v2+DefaultOptionsV1", c.Name, c.Diff, c.Option, c.run(m, u)})
	}
	// Drop one v1 option at a time: which payloads change?
	for _, o := range v1Options {
		m, u := with(json.DefaultOptionsV1(), o.Set(false))
		for _, c := range cases {
			emit(row{"drop:" + o.Name, c.Name, c.Diff, c.Option, c.run(m, u)})
		}
	}
}
