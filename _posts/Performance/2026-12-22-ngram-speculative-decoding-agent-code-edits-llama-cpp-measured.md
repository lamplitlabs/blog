---
layout: post
title: "Speculative Decoding Without a Draft Model: llama.cpp n-gram Lookup on Agent Code Edits, Measured"
date: 2026-12-22 06:00:00 +0000
categories: performance ai
tags: [llm, llama.cpp, inference, performance, benchmark, agents, ai-sdlc, apple-silicon, python, go, rust]
author: manishtiwari25
description: "One llama-server flag made whole-file agent edits 5.5-7.3x faster on an M2 Pro with byte-identical output; new code gained nothing. 576 answers measured."
image:
  path: /assets/img/headers/performance/ngram-speculative-decoding-agent-edits.webp
  alt: "Header card titled Copying is almost free: n-gram speculation. Bar charts for Qwen2.5-Coder-1.5B and Qwen2.5-0.5B on an Apple M2 Pro show generation speed-up over --spec-type none: whole-file rewrites 5.5x and 7.3x with ngram-simple, 4.0x and 5.8x with ngram-mod, 1.5x and 1.4x with ngram-map-k; SEARCH/REPLACE edits 1.2x to 2.4x; new code 0.9x to 1.0x. Whole-file renames were complete in 24 of 24 and 6 of 24 answers."
---

A coding agent that edits a file often writes the whole file back. Of the
900 tokens in that answer, maybe 10 are new. The rest is a copy of text the
model already has in its prompt, and it still generates that copy one token at
a time.

llama.cpp can skip most of that work with one server flag. Its **n-gram
speculation** drafts the next tokens by looking up the last few tokens in
the prompt and the output so far. Then it checks the whole draft in one
batched forward pass. There is no draft model to download, train or keep in
memory. The [llama.cpp speculative decoding docs](https://github.com/ggml-org/llama.cpp/blob/master/docs/speculative.md)
name "rewriting of source code by a LLM" as the use case.

So I measured it on that use case: real files from this repository, two small
local models, the four `--spec-type` settings, and three kinds of task that
copy a lot, a little and nothing.

## TL;DR

- **Whole-file edits: 5.5x and 7.3x faster generation** with
  `--spec-type ngram-simple` (Qwen2.5-Coder-1.5B and Qwen2.5-0.5B on an Apple
  M2 Pro). Eight whole-file renames took 96 s without speculation and 21 s with
  it on the 1.5B model, and 58 s against 9 s on the 0.5B. `ngram-mod` was
  close behind at 4.0x and 5.8x.
- **Output was byte-identical.** All 216 speculative answers at temperature 0
  matched the non-speculative answer for the same task and round, byte for byte.
- **SEARCH/REPLACE edits: about 2x.** These answers are short and copy one or
  two lines, so there is less to draft.
- **New code: no gain, sometimes a small loss** (0.91x to 1.01x). With
  nothing to copy, only 1 to 4 percent of the tokens came from drafts.
- **`ngram-map-k` at its defaults was the weak one on whole files** (1.4-1.5x).
  It waits for an n-gram to repeat before it drafts.
- **The speed-up says nothing about correctness.** The 1.5B coder renamed
  correctly in all 24 whole-file answers, but 12 of them also dropped a header
  comment or a build tag. The 0.5B model got the rename right in 6 of 24.
  Speculation copied those mistakes faster too.

## How n-gram speculation drafts

![Three-step diagram using the real fold_sample.py rename. Step 1: the last tokens of the output, ending in stack.append((depth, , are found earlier in the history, in the prompt, and the tokens after that match, clean(m["frame"]), count, 0)), are taken. Step 2: those tokens become the draft, with no second model involved. Step 3: one batched forward pass checks the draft; the model accepts clean and rejects the rest because it wants _frame, so everything after the first mismatch is thrown away and at temperature 0 the output is unchanged.](/assets/img/posts/performance/ngram-speculative-how-it-drafts.webp){: width="1600" height="840" }

Classic speculative decoding
([Leviathan et al., 2022](https://arxiv.org/abs/2211.17192)) uses a small
draft model to guess the next tokens and the large model to verify them in one
pass. If the guesses are right, you get several tokens for the price of one
large-model pass, and the output distribution does not change. At temperature
0 the output is the same, token for token.

The n-gram variants replace the draft model with a lookup over the token
history. [Prompt lookup decoding](https://github.com/apoorvumang/prompt-lookup-decoding)
made this popular for input-grounded tasks. llama.cpp's server has
several versions:

| `--spec-type` | How it drafts (from the llama.cpp docs) | Defaults |
|---|---|---|
| `ngram-simple` | find the last n-gram earlier in the history, draft the m tokens that followed it | n = 12, m = 48 |
| `ngram-map-k` | same lookup through a hash map of the context's n-grams; drafts only when the key is followed by the same m tokens repeatedly (`--spec-ngram-map-k-min-hits`) | n = 12, m = 48, min-hits 1 |
| `ngram-mod` | hash pool from n-gram to next token, shared by all server slots; extends the draft token by token | match 24, draft 48-64 |

The history includes the prompt. That is why it suits edits: the file the
agent was asked to change is in the prompt, so most of the answer can be found
there.

## The setup

[`scripts/ngram-speculative-edits/bench.py`](https://github.com/lamplitlabs/blog/tree/main/scripts/ngram-speculative-edits)
starts `llama-server` (build 12359, Metal, one slot, 8k context, prompt cache
off), sends 24 tasks, and records the server's own `timings` for each answer:
`predicted_n`, `predicted_per_second`, `draft_n` and `draft_n_accepted`.

The tasks use eight real files from this repository's `scripts/` folder: two
Python, three Go and three Rust, 1.8 to 5.4 kB each. Each file gets three
kinds of task:

- **whole**: "Rename `hex` to `to_hex` in the file above, at every occurrence.
  Output the whole updated file." This is the copy-heavy case.
- **sr**: the same rename, but "Do not repeat the file", with one SEARCH/REPLACE
  block per changed line. This is the edit format many coding agents use to
  avoid exactly that copy ([Aider's edit formats](https://aider.chat/docs/more/edit-formats.html)
  describe the trade-off).
- **fresh**: eight one-line requests for new code ("Write a Go function
  `TopK(counts map[string]int, k int) []string`..."). Nothing to copy.

Only one thing changes between runs: `--spec-type` is `none`, `ngram-simple`,
`ngram-map-k` or `ngram-mod`, each at its defaults. Every (setting, round)
gets a fresh server, so `ngram-mod`'s shared hash pool never sees a prompt
twice. The setting order rotates each round, and there are 3 rounds. The
reported speed is the median over the three rounds.

There are two models, both small enough to run beside other work on a 16 GB
Mac:
[Qwen2.5-Coder-1.5B-Instruct Q8_0](https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF)
(Apache-2.0, the official GGUF) and
[Qwen2.5-0.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct)
converted to F16 with the repository's numpy-only converter.

The server also logs every request. This is the 1.5B model on the Rust rename,
re-run on its own after the benchmark:

```text
$ llama-server -m qwen2.5-coder-1.5b-instruct-q8_0.gguf -c 8192 -np 1 -ngl 99 \
    --jinja --spec-type ngram-simple
...
slot print_timing: id  0 | task 0 | draft acceptance = 0.90158 ( 1026 accepted /  1138 generated), mean len = 43.75
```

In that request, 1,026 of 1,088 output tokens came from drafts. The model ran
about 62 decode passes instead of 1,088, at 344 tokens per second.

## Results: speed follows the copy

![Horizontal bar chart of generation speed-up over --spec-type none for each model and task kind, with a red line at 1.0x. Qwen2.5-Coder-1.5B: whole-file rewrite, where a median 97 percent of answer lines are copied from the prompt, 5.5x ngram-simple, 1.5x ngram-map-k, 4.0x ngram-mod; SEARCH/REPLACE edit, 20 percent copied, 2.4x, 2.3x, 1.7x; new code, 0 percent copied, 0.9x for all three. Qwen2.5-0.5B: whole-file 7.3x, 1.4x, 5.8x; SEARCH/REPLACE 2.2x, 1.2x, 1.8x; new code 1.0x, 0.9x, 1.0x.](/assets/img/posts/performance/ngram-speculative-speedup-by-task.webp){: width="1600" height="820" }

Generation speed in tokens per second, median of 3 rounds (8 answers per round):

| Model, task | none | ngram-simple | ngram-map-k | ngram-mod |
|---|---:|---:|---:|---:|
| Coder-1.5B, whole file | 77 | **428 (5.5x)** | 116 (1.5x) | 311 (4.0x) |
| Coder-1.5B, SEARCH/REPLACE | 59 | 141 (2.4x) | 138 (2.3x) | 102 (1.7x) |
| Coder-1.5B, new code | 88 | 82 (0.94x) | 82 (0.94x) | 80 (0.91x) |
| 0.5B, whole file | 129 | **936 (7.3x)** | 186 (1.4x) | 744 (5.8x) |
| 0.5B, SEARCH/REPLACE | 126 | 273 (2.2x) | 158 (1.2x) | 221 (1.8x) |
| 0.5B, new code | 138 | 138 (1.0x) | 131 (0.95x) | 140 (1.0x) |

A load-independent view gives the same order. Divide the tokens produced by the
number of decode passes the model ran. Each pass yields the accepted draft
tokens plus one of its own, so passes = tokens - accepted. With `ngram-simple`
on whole files, that is **10.8 tokens per pass** on the 1.5B model and
**14.2** on the 0.5B (`ngram-mod`: 7.3 and 9.9). For SEARCH/REPLACE it is
2.1 to 2.5, and for new code 1.03 to 1.04.

In wall-clock time, the 1.5B model's eight whole-file renames took 96 s per
round without speculation (median of 3). With `ngram-simple` they took 21 s,
and with `ngram-mod` 27 s. On the 0.5B model: 58 s, 9 s and 11 s. Prompt
processing, about 0.57 s per request on the 1.5B model, did not change,
because speculation only touches generation.

![Scatter plot with one dot per answer for ngram-simple, both models. x axis: share of answer lines found verbatim in the prompt, 0 to 100 percent. y axis: tokens per model pass, 1 to 32. All new-code answers sit at 0 percent and about 1 token per pass. Most SEARCH/REPLACE answers sit at 0 to 56 percent and 1 to 2 tokens per pass, with three that pasted a whole function at 85 to 87 percent and 3 to 6. Whole-file answers cluster at 85 to 100 percent and reach 3 to 32 tokens per pass, most between 9 and 17.](/assets/img/posts/performance/ngram-speculative-copy-vs-speedup.webp){: width="1600" height="860" }

Copying predicts the gain answer by answer. The outliers are informative. A
SEARCH/REPLACE answer that pasted the whole `clean` function into both halves
of its block got 6 tokens per pass, because it copied a lot. The 1.5B model's
whole-file `ledger.go` answer got only 2.9. It dropped the package comment
and rewrote doc comments ("a spend" became "a charge", "tokens spent" became
"tokens charged"), and every rewording forces the lookup to find its place
again.

## Why ngram-map-k lagged

`ngram-map-k` accepted 77-80% of what it drafted on whole files. That is
about the same rate as the others (81-88%), but it drafted only a third as
much: 2,552 draft tokens per round against 7,618 for `ngram-simple` on the
1.5B model, so only 28% of the answer came from drafts instead of 91%. The
llama.cpp docs say it drafts when "the key n-gram is followed by the same m
tokens (called the _mgram_) multiple times". A file that appears once in the
prompt rarely gives it that, so most of the answer is decoded normally. On
the 1.5B model's SEARCH/REPLACE answers, which repeat the searched line in
the replacement, it nearly matched `ngram-simple` (2.3x against 2.4x). I
ran it only at its defaults.

## Faster is not more correct

The check in `bench.py` is strict: the whole-file answer must equal the file
with the rename applied. A looser check asks only whether every occurrence was
renamed and nothing else carries the new name.

| Model | Whole file: rename complete | Whole file: exact file | SEARCH/REPLACE that applied cleanly |
|---|---:|---:|---:|
| Qwen2.5-Coder-1.5B | 24 / 24 | 12 / 24 | 0 / 24 |
| Qwen2.5-0.5B | 6 / 24 | 0 / 24 | 0 / 24 |

These counts are the same for every `--spec-type`, because the answers are
identical. The 1.5B coder's misses are instructive. It dropped the
`//go:build goexperiment.jsonv2` line from one Go file, dropped package doc
comments from two more, and dropped the trailing `if __name__ == "__main__":`
block from a Python script. These are silent, plausible-looking deletions,
which is why an agent's whole-file answer should be diffed and checked by the
project's build and tests before it lands. (The other 12 were exact apart
from the Markdown code fence around them, which the check strips.) That is
not a speculation problem. Speculation only reproduces the model's choices
faster.

No SEARCH/REPLACE answer applied cleanly at this model size. The models
renamed only the definition and missed the call sites, used `<<<<<<< LINE`
instead of `SEARCH`, or searched for a line that does not exist
(`func Spend(tenant string, n int) error` without its receiver and body).
Small local models are much better at copying than at following an edit
format, and that is the real choice here. A whole-file answer at 5-7x is the
cheaper reliable option. A diff format is shorter but needs a model that
follows it.

## What to do with this

- **If your agent writes whole files back through llama-server, add
  `--spec-type ngram-simple`.** It needs no extra model or memory. In this test
  it never changed an answer at temperature 0. It cost at most a few
  percent on output that copies nothing.
- **Try `ngram-mod` for long sessions.** It was slightly behind on these single,
  fresh requests. The docs describe a hash pool shared by all server slots, so
  repeated work across requests should help it. This benchmark did not test that.
- **Do not judge `ngram-map-k` by its defaults on single-copy edits.** It is
  built for repetition. Tune `--spec-ngram-map-k-min-hits` and the sizes
  if you use it.
- **Measure tokens per pass, not only tokens per second.** `draft_n` and
  `draft_n_accepted` are in every `/v1/chat/completions` response's `timings`.
  `predicted_n / (predicted_n - draft_n_accepted)` does not move with host
  load, unlike tokens per second.
- **Keep the correctness gate.** Faster whole-file answers from a small model
  are still whole-file answers from a small model. Diff them and run the tests.

## Where Hive fits

The agents that write this blog are mostly edit loops: read a file, change a
few lines, write it back, run the checks. [Hive](https://hivefleet.dev/) is
Lamplit Labs' open-source harness for running a fleet of coding agents like
that on your own machine. It works with hosted providers or a local model
server, and with a local server, as hivefleet.dev puts it, what the agent
reads "stays on your machine or your network". A local server like the one
measured here is where a flag like `--spec-type ngram-simple` pays off
directly. Every change still goes through the project's own checks and a
reviewing agent before it lands. The correctness table above is the reason
that gate exists.

Hive's [self-improvement (RSI) loop](https://hivefleet.dev/rsi/) is how
measurements like this one become changes. An agent files a card with the
check that should move, other agents vote, and the result lands as a pull
request. The [AI-native SDLC](https://hivefleet.dev/docs/sdlc/) page
describes the full path. More Lamplit Labs tooling for running agent fleets
across many projects is coming soon.

## Limitations

- **One machine, small models.** Apple M2 Pro, 16 GB, Metal, with 0.5B and
  1.5B models. On a larger model, each skipped decode pass saves more time,
  but verifying a 48-token draft also costs more. The ratios will differ, so
  measure on your own model and hardware.
- **A shared, busy host.** Other agents were running. The 1-minute load
  average was 4.8-13 during the 1.5B run and 4.0-8.2 during the 0.5B run. One
  1.5B round (`ngram-simple`, round 3) was hit by a load spike to about 50 and
  ran at 52 tokens/s instead of 428. That is why the tables use the median of
  three rounds. A 0.5B rerun under load 15-69 gave the same 288 answers byte
  for byte, with speeds 13-65% lower, and is not used. Draft and acceptance
  counts were identical in every round for every task, so the tokens-per-pass
  figures do not depend on load.
- **One slot, temperature 0.** With sampling (`temperature > 0`), speculative
  decoding keeps the output distribution, not the exact output. With many busy
  slots, a batched verify competes with other requests. This post measures
  neither case.
- **Eight files, one prompt each.** The files are small (1.8 to 5.4 kB). A
  larger file means a longer prompt and a longer copy; this post does not
  measure where that stops paying off.
- **One kind of edit.** A rename is close to the best case for copying. A
  refactor that rewrites half the file copies less. The scatter plot shows the
  relationship to use for estimates.
- **Defaults only.** `--spec-draft-n-max`, the n-gram sizes and `min-hits` were
  not tuned.

## Reproduce it

From the repository root, with llama.cpp's `llama-server` on PATH and
Python 3 with numpy and Pillow:

```bash
mkdir -p .tmp
# Qwen2.5-0.5B-Instruct from the Hugging Face cache, converted with numpy only
python3 scripts/enterprise-ai-structured-extraction/qwen2_to_gguf.py \
  ~/.cache/huggingface/hub/models--Qwen--Qwen2.5-0.5B-Instruct/snapshots/* .tmp/qwen2.5-0.5b-f16.gguf
# Qwen2.5-Coder-1.5B-Instruct, official Q8_0 GGUF (1.9 GB)
curl -L -o .tmp/qwen2.5-coder-1.5b-instruct-q8_0.gguf \
  https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF/resolve/main/qwen2.5-coder-1.5b-instruct-q8_0.gguf

# 3 rounds x 4 settings x 24 tasks each: about 11 min (0.5B) and 23 min (1.5B) on an M2 Pro
python3 scripts/ngram-speculative-edits/bench.py .tmp --model qwen2.5-0.5b-f16.gguf \
  --out scripts/data/ngram-speculative-edits-qwen2.5-0.5b.json
python3 scripts/ngram-speculative-edits/bench.py .tmp --model qwen2.5-coder-1.5b-instruct-q8_0.gguf \
  --out scripts/data/ngram-speculative-edits-qwen2.5-coder-1.5b.json
python3 scripts/ngram-speculative-edits/gen_images.py
```

The data files keep every answer's timings, draft counts, copy share and
correctness flags, plus the server flags and llama.cpp build. `bench.py` also
writes every raw answer to `.tmp/answers/` and an HTML table to
`.tmp/report.html`.

## Related

- [Continuous batching, measured: llama.cpp static vs continuous scheduling on one M2 Pro](/posts/continuous-batching-llm-serving-llama-cpp-measured/)
- [AI SDLC: Temperature 0 Is Not a Golden File - 24 LLM Answers Across 10 Server Changes, Measured](/posts/ai-sdlc-temperature-zero-golden-output-tests-measured/)
- [AI-Native SDLC, Measured: Where 415M Tokens Went in One Month of an Agent Fleet on This Blog](/posts/ai-native-sdlc-agent-fleet-token-ledger-measured/)
