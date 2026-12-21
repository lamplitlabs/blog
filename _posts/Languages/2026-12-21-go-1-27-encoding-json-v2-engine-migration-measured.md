---
layout: post
title: "Go 1.27 Moved encoding/json onto v2: 21 Behaviour Differences and the Speed, Measured"
date: 2026-12-21 08:00:00 +0000
categories: languages go
tags: [go, golang, json, serialization, migration, performance, benchmark, security]
author: manishtiwari25
description: "Go 1.27's v1 encoding/json on the v2 engine: 21 of 21 edge cases unchanged, Unmarshal 1.77x faster, Marshal 0.87x. json/v2 changed 20 of 21, 8 into errors."
image:
  path: /assets/img/headers/languages/go-json-v2-engine.webp
  alt: "Header card titled Go 1.27: encoding/json now runs on v2. Left panel, behaviour over 21 payloads: the v1 API in 1.27 against the old v1 code 21 of 21 same, v1 error texts 13 of 15 same, json/v2 defaults 20 of 21 differ, 8 of them now an error, v2 plus the one named option restores 19 of 20. Right panel, speed against the old v1 code as a geomean over Go's 7 JSON corpora on an M2 Pro: Unmarshal into a struct 1.77x with the v1 API and 2.38x with json/v2, Decoder into a struct 1.43x and 2.47x, Unmarshal into any 0.97x and 1.74x, Marshal of a struct 0.87x and 0.82x."
---

Go 1.27 ships two new packages, `encoding/json/v2` and `encoding/json/jsontext`, and it quietly does something bigger: the old `encoding/json` package you already import is now **implemented on top of the v2 engine**. The [Go 1.27 release notes](https://go.dev/doc/go1.27#jsonv2) say the behaviour is preserved, "the exact text of error messages may differ", unmarshal is "significantly faster", and `GOEXPERIMENT=nojsonv2` restores the old code for now.

So there are two questions for anyone with Go services:

1. **I only upgraded the toolchain.** Does my `json.Unmarshal` code behave the same, and is it faster?
2. **I want to move to `encoding/json/v2`.** Which of my payloads will now decode differently or fail?

I answered both on one machine with one program. The same source is built twice, once with Go 1.27's default and once with `GOEXPERIMENT=nojsonv2` (the old v1 code), and run on:

- **21 payloads**, one for each behaviour difference in the "Migrating to v2" list of the [`encoding/json` documentation](https://pkg.go.dev/encoding/json), plus the three options that list does not give an example for;
- **15 malformed inputs**, to compare error texts;
- **Go's own JSON benchmark corpora**, the seven files under `$GOROOT/src/encoding/json/internal/jsontest/_embed` (from 18 KB to 2 MB), with `Unmarshal`, `Decoder` and `Marshal` through both APIs.

Everything below is in this blog's repository under [`scripts/go-json-v2/`](https://github.com/lamplitlabs/blog/tree/main/scripts/go-json-v2), and the numbers are in `scripts/data/go-json-v2.json`.

## The short answer

- **Upgrading changed none of the 21 behaviours.** The v1 API on the v2 engine gave byte-for-byte the same output as the old code for all 21 payloads, including duplicate names, invalid UTF-8 and case-insensitive field matching.
- **2 of 15 error texts changed.** If a test or a log alert matches `err.Error()`, look at it.
- **`json.Unmarshal` into a struct was 1.77x faster** (geomean over the seven corpora), with about half the allocations on the larger files. `json.NewDecoder(r).Decode` was 1.43x faster.
- **`json.Marshal` was 0.87x**, so 13% slower on geomean and up to 1.5x slower on two object-heavy corpora. `Unmarshal` into `any` was flat (0.97x) and slower on three corpora.
- **Switching to `encoding/json/v2` with its defaults changed 20 of the 21 behaviours, and 8 of them became errors** where v1 accepted the input. Adding the single option the documentation names for each difference brought back the old result in 19 of 20 cases. The exception is a pointer-receiver `MarshalJSON` method, which needs two options.
- **A small binary that uses only the v1 API grew from 2.99 MB to 3.78 MB** (stripped: 1.97 MB to 2.49 MB).

## How it was measured

One Apple M2 Pro, macOS, `go1.27.4 darwin/arm64`. The host is a shared build machine: the load average was between 3 and 8 during the runs, so I alternated the two test binaries in each round (old build, new build, ten rounds) and report medians. The per-corpus minimum gives the same geomeans to within 0.03.

`run.sh` does this:

```bash
GOEXPERIMENT=nojsonv2 go run ./probe > probe-legacy.jsonl   # old v1 code
go run ./probe                       > probe-new.jsonl      # v1 API, v2 API, v2 + options

GOEXPERIMENT=nojsonv2 go test -c -o bench-legacy.test ./bench
go test -c -o bench-new.test ./bench
for i in $(seq 1 10); do                                     # alternate, 300 ms per benchmark
  for b in legacy new; do ./bench-$b.test -test.bench . -test.benchtime 300ms; done
done
```

The benchmark types are copied from Go's internal `jsontest` package, because it cannot be imported. The v2 benchmarks and the v2 part of the probe sit behind `//go:build goexperiment.jsonv2`, so the same directory compiles both ways.

## Result 1: the v1 API kept every behaviour

![Table of 21 payloads, one row per documented v1/v2 difference, with five columns: the payload, the old v1 code's result, whether the v1 API in Go 1.27 matched it, the json/v2 default result, and whether v2 plus one named option restored it. The v1 API column is green "same" in all 21 rows. The json/v2 column is red in 20 rows: PATH no longer fills path, duplicate names and invalid UTF-8 are errors, omitempty keeps retries 0 and dry_run false, a string tag on a string is an error, nil slice and map become [] and {}, a 4-element array into [3]int is an error, [4]byte becomes base64, []myByte becomes an array of numbers, RawMessage escapes are normalised to A/b, the pointer MarshalJSON now runs, a map key MarshalJSON now runs, 0 of 20 map marshals were sorted, < > & are not escaped, null zeroes N=7, merge into slice and map is reversed, time.Duration, a struct with no exported fields and a comma fraction time are errors, base64 with a newline is an error. Only the underscore row is the same under v2 defaults. The last column says restored in 19 rows and no for the pointer MarshalJSON row.](/assets/img/posts/languages/go-json-v2-behaviour-matrix.webp){: width="1600" height="1390" }

The middle column is the one that matters for an upgrade: all 21 rows are green. The probe also passes `json.DefaultOptionsV1()` to `jsonv2.Unmarshal` and `jsonv2.Marshal`, and that matched the old code in all 21 rows too. The documentation says that this is what `json.Unmarshal` now does internally.

It also catches the security-relevant v1 behaviours, which are kept as they were:

- `{"PATH":"/etc/passwd"}` still fills a field tagged `json:"path"`. v1 matches names case-insensitively.
- `{"path":"docs/a.md","path":"/etc/passwd"}` still decodes to `/etc/passwd`. v1 keeps the last duplicate.
- An invalid UTF-8 byte still turns into U+FFFD without an error.

If you have a policy check that reads JSON with one parser while the executor reads it with another, as in [the tool-call argument post](/posts/ai-security-tool-call-argument-parser-differentials-rust-serde-measured/), upgrading to Go 1.27 does **not** close those gaps for v1 callers. You have to opt in to that.

To check which option controls which behaviour, the probe also runs `DefaultOptionsV1()` with one option switched off at a time, for all 21 options. Each one changed exactly the payload(s) the documentation names and nothing else. `CallMethodsWithLegacySemantics`, `MergeWithLegacySemantics` and `ReportErrorsWithLegacySemantics` changed two payloads each, and every other option changed one.

## Result 2: two error texts changed

![Terminal panel titled error texts: legacy v1 vs v1 on the v2 engine. It reports that 13 of 15 error strings are byte-for-byte the same and lists the two that are not. A non-number in an id field tagged string: old "json: invalid use of ,string struct tag, trying to unmarshal "abc" into int64", Go 1.27 "json: cannot unmarshal number abc into Go struct field quoted.id of type int64". Bad base64: old "illegal base64 data at input byte 0", Go 1.27 "json: cannot unmarshal string into Go struct field blob.data of type []uint8: illegal base64 data at input byte 0".](/assets/img/posts/languages/go-json-v2-error-texts.webp){: width="1600" height="548" }

Syntax errors (a trailing comma, truncated input, single quotes, trailing data), type mismatches (a string into an int, a float into an int, an overflow) and a bad RFC 3339 time all produced exactly the same text. The two that changed are both clearer now. The base64 error is now a `*json.UnmarshalTypeError` that names the field, where it used to be a bare `base64.CorruptInputError`. The 1.27 API list shows that `UnmarshalTypeError` gained an `Err` field and an `Unwrap` method, and I checked that `errors.As` with a `base64.CorruptInputError` target still finds the base64 error through it. A type switch or a type assertion on `err` itself no longer matches.

## Result 3: decoding is faster, encoding is a bit slower

![Four bar-chart panels of speed against the old v1 code, one bar pair per corpus, old-code ns/op divided by new ns/op, medians of 10 alternating rounds, go1.27.4, Apple M2 Pro. json.Unmarshal into the corpus struct: v1 API 1.48x to 2.92x on the five large corpora (citm 2.92, synthea 2.40, twitter 2.17, golang 1.81, canada 1.48) and 0.95x and 1.43x on the two small string corpora; json/v2 1.32x to 3.90x. json.Unmarshal into any: v1 API 0.71x golang, 0.74x canada and 0.89x string escaped in red, citm 1.22x; json/v2 1.26x to 2.44x. json.NewDecoder Decode into the struct: v1 API 0.76x on string escaped in red, 1.02x to 2.38x elsewhere; json/v2 1.41x to 3.91x. json.Marshal of the struct: v1 API 0.67x citm, 0.73x twitter, 0.77x golang in red, about 1.0x on the rest; json/v2 similar.](/assets/img/posts/languages/go-json-v2-speed-per-corpus.webp){: width="1600" height="1040" }

Absolute numbers for two corpora, median ns/op turned into milliseconds:

| Corpus, operation | old v1 code | v1 API, Go 1.27 | json/v2 API |
|---|---:|---:|---:|
| twitter (632 KB), Unmarshal into struct | 4.09 ms | 1.88 ms | 1.54 ms |
| citm (1.7 MB), Unmarshal into struct | 10.32 ms | 3.53 ms | 2.65 ms |
| citm, Marshal of struct | 0.68 ms | 1.02 ms | 1.04 ms |
| twitter, Marshal of struct | 0.56 ms | 0.76 ms | 0.80 ms |
| golang (1.9 MB), Unmarshal into `any` | 15.62 ms | 22.08 ms | 10.94 ms |

Decoding into a struct is the common case in an HTTP handler, and that is where the gain is: twitter went from **7,064 to 3,063 allocations** per decode and citm from 16,748 to 7,397. That matches the release notes. The Marshal regression on citm, twitter and golang is not in the release notes, which say Marshal is "broadly at parity". These three corpora are object-heavy with many short strings, and both APIs on the new engine are about equally slow there, so the cost is in the new encoder and not in the v1 options. On the floats (canada), FHIR records and the long-string corpora, Marshal was at 0.95x to 1.00x.

### Why `Unmarshal` into `any` did not get faster

The v2 API decoded into `any` 1.74x faster, but the v1 API on the same engine was at 0.97x. To find out why, I timed `jsonv2.Unmarshal(data, &v, json.DefaultOptionsV1(), <one option off>)` on three corpora, five rounds each, with full v1 options run at the start and at the end of each corpus as the 1.0x reference.

![Two bar charts titled Which v1 option costs time? DefaultOptionsV1 minus one option, speed against full DefaultOptionsV1, geomean of the golang, citm and twitter corpora, medians of 5 rounds. Unmarshal into any: drop AllowDuplicateNames 1.39x, plain v2 with no v1 options 1.95x, every other single option between 0.98x and 1.01x. Marshal of the struct: every bar between 0.97x and 1.02x, plain v2 1.02x.](/assets/img/posts/languages/go-json-v2-option-cost.webp){: width="1600" height="670" }

One option explains most of it. In `arshal_default.go` the v2 engine has a fast path for `any` (`unmarshalValueAny`), and it is only taken when `AllowDuplicateNames` is **off**, because that path cannot apply v1's "last duplicate wins" merge. v1 semantics allow duplicates, so v1 callers never take the fast path. Turning that one option off gave 1.39x. Plain v2 gave 1.95x, and the rest of that difference comes from the other options together, not from one of them. For Marshal, no single option and not even plain v2 moved the time by more than 3%, which confirms the encoder itself is the cost.

## Result 4: what changes if you move to `encoding/json/v2`

The red column in the matrix above is the migration list. In this probe, 8 of the 20 differences turned accepted input into an error:

| Input | v1 | `encoding/json/v2` default | Option to get v1 back |
|---|---|---|---|
| `{"path":"a","path":"b"}` | `b` | error: duplicate name | `jsontext.AllowDuplicateNames(true)` |
| string with byte `0xE9` | `"caf\ufffd"` | error: invalid UTF-8 | `jsontext.AllowInvalidUTF8(true)` |
| `json:",string"` on a `string` field | quoted string | error | `json.StringifyWithLegacySemantics(true)` |
| `[255,128,0,1]` into `[3]int` | `[255 128 0]` | error: too many elements | `json.UnmarshalArrayFromAnyLength(true)` |
| `time.Duration` field | `1500000000` | error: no default representation | `json.FormatDurationAsNano(true)` |
| struct with no exported fields | `{}` | error | `json.ReportErrorsWithLegacySemantics(true)` |
| `"2026-12-21T10:00:00,5Z"` | parsed | error: comma fraction | `json.ParseTimeWithLooseRFC3339(true)` |
| base64 with `\n` inside | `"hello"` | error | `json.ParseBytesWithLooseRFC4648(true)` |

The other 12 do not fail. They give different output, which is harder to notice: `omitempty` no longer drops `0` and `false` (use `omitzero`), nil slices and maps become `[]` and `{}`, `[4]byte` becomes base64, `< > &` are no longer escaped, a JSON `null` now always zeroes the field, and **maps are no longer sorted** (0 of 20 marshals of a 12-key map came out in key order, against 20 of 20 with v1). If a test compares marshalled JSON byte for byte, or a cache key is built from it, pass `jsonv2.Deterministic(true)`.

Two cases need more care:

- **Case-insensitive names.** `jsonv2.MatchCaseInsensitiveNames(true)` alone is *looser* than v1. It also ignores `_` and `-`, so `{"DRYRUN":true}` filled a `json:"dry_run"` field, which v1 never did. To match v1, add `json.MatchCaseSensitiveDelimiter(true)` as well.
- **A `MarshalJSON` method on a pointer receiver.** v1 only calls it when the value is addressable, so an `invoice{Total: money{1999}}` passed by value marshalled as `{"total":{}}`. v2 calls it and writes `"19.99 EUR"`. v2 calls methods regardless of addressability, which is what most authors of such a method expect. `CallMethodsWithLegacySemantics(true)` alone does not restore v1's output here. Instead it errors, because the method is skipped and v2 then rejects a struct with no exported fields. You also need `ReportErrorsWithLegacySemantics(true)`.

### A middle path for code that reads untrusted JSON

You can keep the v1 API and v1 types and still reject the duplicate-key trick at the places where JSON comes from outside, such as tool-call arguments from a model, webhook bodies, or anything a policy check looks at before something else acts on it:

```go
import (
	"encoding/json"
	"encoding/json/jsontext"
	jsonv2 "encoding/json/v2"
)

var strictV1 = jsonv2.JoinOptions(json.DefaultOptionsV1(), jsontext.AllowDuplicateNames(false))

var r ReadFile
err := jsonv2.Unmarshal(body, &r, strictV1)
// {"path":"docs/a.md","path":"/etc/passwd"} -> error: duplicate object member name
// {"PATH":"docs/a.md"}                       -> {Path:docs/a.md}, v1 case folding kept
```

According to the option-cost chart, the same change makes decoding into `any` 1.39x faster.

## Limitations

- **One machine, one OS, one Go release.** An M2 Pro under shared load. On amd64 the ratios may differ. I did not measure Go 1.26 itself. The "old" numbers come from Go 1.27.4's `GOEXPERIMENT=nojsonv2` build, which the release notes describe as the original v1 implementation.
- **The corpora are Go's benchmark files, not your payloads.** They are large documents. A service that decodes many 300-byte bodies spends more of its time in per-call setup, which these benchmarks do not isolate. Run `bench/` on your own payloads before you trust a ratio.
- **21 payloads cover the documented differences, not every edge case.** The probe has one example per difference. Your types, especially custom `MarshalJSON`/`UnmarshalJSON` methods and embedded structs, can hit combinations it does not.
- **`GOEXPERIMENT=nojsonv2` is temporary.** The release notes say the opt-out is "expected to be removed in a future release". It is a way to compare, not a place to stay.
- **The v2 API changed during the experiment** (the `format`, `unknown` and `inline` tag options were removed or renamed, per the release notes). Code written against the `GOEXPERIMENT=jsonv2` previews of Go 1.25 and 1.26 may not compile on 1.27.

## Reproduce it

```bash
# Go >= 1.27 and unzstd. About 10 minutes on an M2 Pro.
bash scripts/go-json-v2/run.sh /tmp/jsonv2-work 10
python3 scripts/go-json-v2/summarise.py /tmp/jsonv2-work     # -> scripts/data/go-json-v2.json
python3 scripts/go-json-v2/gen_images.py --work /tmp/jsonv2-work
```

`run.sh` uses `stat -f` for the binary sizes, which is the macOS form. On Linux, use `stat -c '%s %n'`. To check your own code, the useful step is the same one the probe takes: build your tests once with `GOEXPERIMENT=nojsonv2` and once without, and compare the outputs.

## Takeaways

- **Upgrading to Go 1.27 is low risk for v1 callers.** 21 of 21 documented behaviours were unchanged, and 13 of 15 error texts too. Check tests that match the text of `,string`-tag and base64 errors.
- **Expect faster decoding and slightly slower encoding.** In this run, struct `Unmarshal` was 1.77x faster with about half the allocations, `Marshal` was 0.87x on geomean, and object-heavy encodes were down to 0.67x. Measure your own encode-heavy paths.
- **`encoding/json/v2` is stricter by default.** Duplicate names, invalid UTF-8, `time.Duration` and loose timestamps became errors in 8 of 20 cases, and maps are no longer sorted. One named option restored 19 of 20, and the pointer-`MarshalJSON` case needs two.
- **You do not have to migrate to get the safer parse.** `DefaultOptionsV1()` plus `AllowDuplicateNames(false)` at trust boundaries rejects the duplicate-key trick and decodes `any` faster.

The agents that write and check this blog run on [Hive](https://hivefleet.dev/), Lamplit Labs' open-source, self-improving (RSI) agent harness for an AI-native SDLC. A toolchain upgrade like this one is the kind of change Hive can try in a throwaway clone and keep only when the project's own checks agree. The same build-twice-and-compare method works without it.

## Related posts

- [AI Security: Your Tool Gate and Your Rust Executor Read Different JSON, Measured](/posts/ai-security-tool-call-argument-parser-differentials-rust-serde-measured/): why duplicate names and case folding matter when two parsers read the same tool call.
- [AI Security: One URL, Two Hosts - Go, Node and Python URL Parsers Measured](/posts/ai-security-url-parser-differential-go-node-python-measured/): the same parser-differential idea for URLs.
- [Go Generics and GC Shapes: When a Generic Call Costs 3.5x, Measured](/posts/go-generics-gc-shape-stenciling-performance-measured/): another Go performance post from the same machine.
- [Go pprof alloc_space: 2.87 GB of garbage from one `+=` in a loop](/posts/go-pprof-alloc-space-escape-analysis/): how to find allocation hot spots like the ones the new decoder removed.
- [Hive: Lamplit Labs' open-source, self-improving (RSI) agent harness](/posts/hive-self-improving-rsi-agent-harness/): the product mentioned above.
