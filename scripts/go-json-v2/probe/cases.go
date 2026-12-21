// Command probe runs one JSON payload per documented v1/v2 difference and
// prints what each encoding/json mode produced, as JSON lines on stdout.
//
// Built twice by run.sh:
//
//	GOEXPERIMENT=nojsonv2 go run ./probe   -> mode "legacy" (the pre-1.27 v1 code)
//	go run ./probe                         -> modes "v1" (v1 API on the v2 engine),
//	                                          "v2", "v2+opt" and the option-drop rows
package main

import (
	"encoding/json"
	"fmt"
	"os"
	"strings"
	"time"
)

type marshalFn func(any) ([]byte, error)
type unmarshalFn func([]byte, any) error

// tcase is one payload. run returns a short, stable description of the
// outcome: the bytes written (marshal) or the Go value read (unmarshal),
// plus the error text when there is one.
type tcase struct {
	Name   string `json:"name"`
	Diff   string `json:"diff"`   // the difference in the "Migrating to v2" list
	Option string `json:"option"` // the v1 option that controls it
	run    func(marshalFn, unmarshalFn) string
}

func out(b []byte, err error) string {
	if err != nil {
		return "ERR " + err.Error()
	}
	return string(b)
}

func val(v any, err error) string {
	s := fmt.Sprintf("%+v", v)
	if err != nil {
		return s + " ERR " + err.Error()
	}
	return s
}

type pathArgs struct {
	Path string `json:"path"`
}

type flags struct {
	Retries int   `json:"retries,omitempty"`
	DryRun  bool  `json:"dry_run,omitempty"`
	Owner   *int  `json:"owner,omitempty"`
	Tags    []int `json:"tags,omitempty"`
}

type quoted struct {
	Name string `json:"name,string"`
	ID   int64  `json:"id,string"`
}

type lists struct {
	Items []string       `json:"items"`
	Meta  map[string]int `json:"meta"`
}

type rgb struct {
	C [3]int `json:"c"`
}

type digest struct {
	Sum [4]byte `json:"sum"`
}

type money struct{ cents int64 }

func (m *money) MarshalJSON() ([]byte, error) {
	return []byte(fmt.Sprintf(`"%d.%02d EUR"`, m.cents/100, m.cents%100)), nil
}

type invoice struct {
	Total money `json:"total"`
}

type region string

func (r region) MarshalJSON() ([]byte, error) {
	return []byte(`"` + strings.ToUpper(string(r)) + `"`), nil
}

type msg struct {
	Text string `json:"text"`
}

type withInt struct {
	N int `json:"n"`
}

type kv struct {
	A int `json:"a"`
	B int `json:"b"`
}

type merged struct {
	List []kv          `json:"list"`
	Map  map[string]kv `json:"map"`
}

type timeout struct {
	After time.Duration `json:"after"`
}

type secretOnly struct {
	token string
}

type myByte byte

type octets struct {
	Raw []myByte `json:"raw"`
}

type wrapped struct {
	Raw json.RawMessage `json:"raw"`
}

type stamp struct {
	At time.Time `json:"at"`
}

type blob struct {
	Data []byte `json:"data"`
}

var cases = []tcase{
	{"case-insensitive name", "struct fields match JSON names case-insensitively", "MatchCaseInsensitiveNames",
		func(_ marshalFn, u unmarshalFn) string {
			var v pathArgs
			return val(v, u([]byte(`{"PATH":"/etc/passwd"}`), &v))
		}},
	{"name without the underscore", "only case is folded, not _ or -", "MatchCaseSensitiveDelimiter",
		func(_ marshalFn, u unmarshalFn) string {
			var v flags
			return val(v, u([]byte(`{"DRYRUN":true}`), &v))
		}},
	{"duplicate names", "duplicate object names are allowed", "jsontext.AllowDuplicateNames",
		func(_ marshalFn, u unmarshalFn) string {
			var v pathArgs
			err := u([]byte(`{"path":"docs/a.md","path":"/etc/passwd"}`), &v)
			return val(v, err)
		}},
	{"invalid UTF-8", "invalid UTF-8 is replaced with U+FFFD", "jsontext.AllowInvalidUTF8",
		func(_ marshalFn, u unmarshalFn) string {
			var v msg
			err := u([]byte("{\"text\":\"caf\xe9\"}"), &v)
			return fmt.Sprintf("%q", v.Text) + errSuffix(err)
		}},
	{"omitempty on bool/int/pointer", "omitempty omits false, 0 and nil pointers", "OmitEmptyWithLegacySemantics",
		func(m marshalFn, _ unmarshalFn) string { return out(m(flags{})) }},
	{"string tag on a string", "`string` quotes strings and bools too", "StringifyWithLegacySemantics",
		func(m marshalFn, _ unmarshalFn) string { return out(m(quoted{Name: "x", ID: 42})) }},
	{"nil slice and map", "nil slice/map marshal as null", "FormatNilSliceAsNull+FormatNilMapAsNull",
		func(m marshalFn, _ unmarshalFn) string { return out(m(lists{})) }},
	{"array of wrong length", "arrays unmarshal from any length", "UnmarshalArrayFromAnyLength",
		func(_ marshalFn, u unmarshalFn) string {
			var v rgb
			return val(v, u([]byte(`{"c":[255,128,0,1]}`), &v))
		}},
	{"byte array", "[N]byte marshals as an array of numbers", "FormatByteArrayAsArray",
		func(m marshalFn, _ unmarshalFn) string { return out(m(digest{Sum: [4]byte{0xde, 0xad, 0xbe, 0xef}})) }},
	{"slice of a named byte type", "[]myByte is base64 like []byte", "FormatBytesWithLegacySemantics",
		func(m marshalFn, _ unmarshalFn) string { return out(m(octets{Raw: []myByte("hi")})) }},
	{"RawMessage with escapes", "raw strings are written as given", "jsontext.PreserveRawStrings",
		func(m marshalFn, _ unmarshalFn) string { return out(m(wrapped{Raw: json.RawMessage(`"\u0041\/b"`)})) }},
	{"pointer-receiver MarshalJSON", "pointer methods run only on addressable values", "CallMethodsWithLegacySemantics",
		func(m marshalFn, _ unmarshalFn) string { return out(m(invoice{Total: money{1999}})) }},
	{"MarshalJSON on a map key", "map keys never call MarshalJSON", "CallMethodsWithLegacySemantics",
		func(m marshalFn, _ unmarshalFn) string { return out(m(map[region]int{"eu": 1})) }},
	{"map key order", "maps marshal in sorted key order", "Deterministic",
		func(m marshalFn, _ unmarshalFn) string {
			mm := map[string]int{}
			for i := 0; i < 12; i++ {
				mm[fmt.Sprintf("k%02d", i)] = i
			}
			// Marshal 20 times; report whether every run was sorted.
			sorted := 0
			var last []byte
			for i := 0; i < 20; i++ {
				b, err := m(mm)
				if err != nil {
					return "ERR " + err.Error()
				}
				if strings.HasPrefix(string(b), `{"k00":0,"k01":1,"k02":2`) && strings.HasSuffix(string(b), `"k11":11}`) {
					sorted++
				}
				last = b
			}
			_ = last
			return fmt.Sprintf("%d/20 runs sorted", sorted)
		}},
	{"HTML characters", "<, >, & and U+2028 are escaped", "jsontext.EscapeForHTML+EscapeForJS",
		func(m marshalFn, _ unmarshalFn) string { return out(m(msg{Text: "<b>a&b</b>\u2028"})) }},
	{"null into a set field", "null into a non-empty value is inconsistent", "MergeWithLegacySemantics",
		func(_ marshalFn, u unmarshalFn) string {
			v := withInt{N: 7}
			return val(v, u([]byte(`{"n":null}`), &v))
		}},
	{"merge into slice and map", "slice elements merge, map values replace", "MergeWithLegacySemantics",
		func(_ marshalFn, u unmarshalFn) string {
			v := merged{List: []kv{{A: 1}}, Map: map[string]kv{"x": {A: 1}}}
			return val(v, u([]byte(`{"list":[{"b":2}],"map":{"x":{"b":2}}}`), &v))
		}},
	{"time.Duration", "Duration is a number of nanoseconds", "FormatDurationAsNano",
		func(m marshalFn, _ unmarshalFn) string { return out(m(timeout{After: 1500 * time.Millisecond})) }},
	{"struct with only unexported fields", "malformed types never error", "ReportErrorsWithLegacySemantics",
		func(m marshalFn, _ unmarshalFn) string { return out(m(secretOnly{token: "t"})) }},
	{"RFC 3339 comma fraction", "time.Time parses loose RFC 3339", "ParseTimeWithLooseRFC3339",
		func(_ marshalFn, u unmarshalFn) string {
			var v stamp
			err := u([]byte(`{"at":"2026-12-21T10:00:00,5Z"}`), &v)
			return v.At.Format(time.RFC3339Nano) + errSuffix(err)
		}},
	{"base64 with a newline", "base64 ignores \\r and \\n", "ParseBytesWithLooseRFC4648",
		func(_ marshalFn, u unmarshalFn) string {
			var v blob
			err := u([]byte(`{"data":"aGVs\nbG8="}`), &v)
			return fmt.Sprintf("%q", v.Data) + errSuffix(err)
		}},
}

func errSuffix(err error) string {
	if err != nil {
		return " ERR " + err.Error()
	}
	return ""
}

// errorInputs are malformed or mistyped payloads whose error text we compare
// between the legacy v1 code and the v1 API on the v2 engine.
var errorInputs = []struct {
	Name, In string
	New      func() any
}{
	{"syntax: trailing comma", `{"path":"a",}`, func() any { return new(pathArgs) }},
	{"syntax: truncated", `{"path":"a"`, func() any { return new(pathArgs) }},
	{"syntax: bare word", `{"path":nope}`, func() any { return new(pathArgs) }},
	{"syntax: single quotes", `{'path':'a'}`, func() any { return new(pathArgs) }},
	{"syntax: trailing data", `{"path":"a"} x`, func() any { return new(pathArgs) }},
	{"type: string into int", `{"n":"7"}`, func() any { return new(withInt) }},
	{"type: float into int", `{"n":7.5}`, func() any { return new(withInt) }},
	{"type: overflow int", `{"n":99999999999999999999}`, func() any { return new(withInt) }},
	{"type: object into string", `{"path":{"x":1}}`, func() any { return new(pathArgs) }},
	{"type: array into struct", `[1,2]`, func() any { return new(pathArgs) }},
	{"type: number into bool field", `{"dry_run":1}`, func() any { return new(flags) }},
	{"type: string tag not a number", `{"name":"\"x\"","id":"abc"}`, func() any { return new(quoted) }},
	{"time: not RFC 3339", `{"at":"21/12/2026"}`, func() any { return new(stamp) }},
	{"base64: bad alphabet", `{"data":"***"}`, func() any { return new(blob) }},
	{"nil pointer target", `{"path":"a"}`, func() any { return nil }},
}

type row struct {
	Mode   string `json:"mode"`
	Case   string `json:"case"`
	Diff   string `json:"diff,omitempty"`
	Option string `json:"option,omitempty"`
	Result string `json:"result"`
}

var enc = json.NewEncoder(os.Stdout)

func emit(r row) {
	if err := enc.Encode(r); err != nil {
		panic(err)
	}
}

func runV1(mode string) {
	for _, c := range cases {
		emit(row{mode, c.Name, c.Diff, c.Option, c.run(json.Marshal, json.Unmarshal)})
	}
	for _, e := range errorInputs {
		err := json.Unmarshal([]byte(e.In), e.New())
		s := "<nil>"
		if err != nil {
			s = err.Error()
		}
		emit(row{Mode: mode + "-errors", Case: e.Name, Result: s})
	}
}

func main() {
	if legacyBuild {
		runV1("legacy")
		return
	}
	runV1("v1")
	runV2()
}
