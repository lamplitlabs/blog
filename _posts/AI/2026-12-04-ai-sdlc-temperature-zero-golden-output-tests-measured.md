---
layout: post
title: "AI SDLC: Temperature 0 Is Not a Golden File - 24 LLM Answers Across 10 Server Changes, Measured"
date: 2026-12-04 09:00:00 +0000
categories: ai ai-sdlc
tags: [ai, ai-sdlc, sdlc, testing, evals, ci, llm, llama.cpp, quantization, python, benchmark]
author: manishtiwari25
description: "Same model, same prompts, temperature 0: a KV cache change kept 15 of 24 answers byte-identical, the CPU backend 8, Q4_K_M weights 1. Assert properties instead."
image:
  path: /assets/img/headers/ai/ai-sdlc-temperature-zero-golden-tests.webp
  alt: "Header card titled Temperature 0 is not a golden file: answers byte-identical to the baseline, out of 24, after one deployment change. Fresh process 24, 8 slots with concurrent requests 23, prompt cache 23, micro-batch 64 24, flash attention off 21, KV cache q8_0 15, CPU backend 8 and 8, F32 weights 5, Q4_K_M weights 1"
---

A common first LLM test in a pull request looks like this: call the model at `temperature=0`, save the answer to `golden/answer.txt`, and fail the build when the next answer differs. Temperature 0 means greedy decoding: the model picks the most likely next token every time, so the same prompt should give the same text.

It does, as long as nothing else changes. But a deployment has many settings that have nothing to do with the prompt: the number of parallel slots, the prompt cache, flash attention, the KV cache type, the backend, and the quantisation of the weights. Each one changes the floating-point arithmetic slightly. Greedy decoding turns a small arithmetic change into a different word whenever two candidate tokens are almost tied.

I wanted to know how often that happens, so I measured it. I ran one small model with 24 prompts at temperature 0, changed one server setting at a time, and compared every answer token by token with the baseline. The script, the raw answers and the image generator are in the repo under `scripts/ai-sdlc-temperature-zero/`.

## The setup

- **Model:** SmolLM2-135M-Instruct, converted from the Hugging Face safetensors to GGUF with the repo's own `scripts/finetune-eval/hf_to_gguf.py`, then quantised with `llama-quantize` to Q8_0 (baseline) and Q4_K_M. The unquantised F32 file is a third variant.
- **Server:** `llama-server` from llama.cpp build 12359, Metal backend, Apple M2 Pro. One fresh server process per configuration.
- **Prompts:** 16 "Write a Python function that ..." prompts (merge two sorted lists, validate an IBAN, a token bucket rate limiter, ...) and 8 invoice-extraction prompts. Each extraction prompt is a synthetic supplier e-mail with a system prompt that asks for one JSON object with `vendor`, `invoice_number`, `total`, `currency` and `due_date`.
- **Decoding:** `temperature: 0`, up to 200 tokens, with `n_probs: 2`, so the server also returns the top-2 log-probabilities at every step. Those show how close each choice was.
- **Two checks per answer:**
  - *Identical:* the text is byte-identical to the baseline answer. This is what a golden-file test checks.
  - *Property:* code answers must contain a ```` ```python ```` block that `ast.parse` accepts and that defines a function. Extraction answers must contain JSON that `json.loads` accepts and whose `invoice_number` matches the e-mail.
- **Repeats:** the whole sweep ran three times.

A 135M model is small enough to run the whole sweep in about four minutes on a laptop, and too small to be good at these tasks. The baseline passes the property check on 17 of 24 prompts. That is fine for this test: the question is not whether the answers are good, but whether they stay the same.

## The results

![Terminal output of measure.py: one line per configuration with byte-identical answers out of 24, property-check passes out of 24 and seconds. Baseline 24 and 17, fresh process 24 and 17, 8 slots 23 and 17 with 1 and 1 prompts changing between concurrent rounds, prompt cache 23 and 17, micro-batch 64 24 and 17, flash attention off 21 and 16, KV cache q8_0 15 and 16, CPU 8 threads 8 and 16, CPU 4 threads 8 and 16, F32 weights 5 and 17, Q4_K_M weights 1 and 18. The baseline has 4,419 generated tokens, 10 with a top-1 to top-2 log-prob gap under 0.01](/assets/img/posts/ai/ai-sdlc-temperature-zero-golden-tests-terminal.webp){: width="1400" height="486" }

| Change from the baseline (one at a time) | Identical to baseline | Property check passes | Same answers in all 3 runs? |
|---|---:|---:|---|
| none (baseline, Q8_0, Metal, 1 slot) | 24/24 | 17/24 | yes |
| same settings, fresh process | 24/24 | 17/24 | yes |
| micro-batch 64 instead of 512 (`-ub 64`) | 24/24 | 17/24 | yes |
| 8 slots, 8 concurrent mixed requests (`-np 8`) | 23, 23, 22 | 17, 17, 16 | **no** |
| prompt cache on, each prompt sent twice | 23/24 | 17/24 | yes |
| flash attention off (`-fa off`) | 21/24 | 16/24 | yes |
| KV cache q8_0 instead of f16 | 15/24 | 16/24 | yes |
| CPU backend, 8 threads (`-ngl 0`) | 8/24 | 16/24 | yes |
| CPU backend, 4 threads | 8/24 | 16/24 | yes |
| F32 weights instead of Q8_0 | 5/24 | 17/24 | yes |
| Q4_K_M weights instead of Q8_0 | 1/24 | 18/24 | yes |

Four things stand out.

**1. A fixed configuration was fully deterministic.** The baseline gave the same 24 answers in all three sweeps, and so did a fresh process with the same flags. Every configuration except one also reproduced its *own* answers exactly in all three sweeps. On one machine, with fixed flags and one request at a time, greedy decoding is a reliable replay. Changing the micro-batch size from 512 to 64 did not change a single token either.

**2. Concurrency was the only setting that was not reproducible.** With 8 slots and 8 concurrent requests, each sweep sent the 24 prompts three times in different orders. Within one sweep, 1 or 2 of the 24 answers changed between those rounds. Across the three sweeps, 23, 23 and 22 answers matched the baseline. The two prompts that moved were always the same ones: "counts words in a text file" (`code-14`) and the Tailspin Toys invoice (`extract-05`). When several requests share a batch, the kernels can add numbers in a different order, so the same prompt can get slightly different logits depending on what else is in the batch. A hosted model API batches your request with other customers' requests all the time, so a test against one can see the same thing.

**3. The model's precision decides more than the prompt.** Switching the KV cache to q8_0 changed 9 answers. Running on the CPU instead of Metal changed 16. The 8-thread and 4-thread CPU runs gave identical answers to each other, so thread count was not the cause: the different kernels were. F32 weights, which are *more* precise than the baseline, changed 19. Q4_K_M weights changed 23 of 24, usually within the first 20 tokens.

**4. The property check barely moved.** Across all ten changes, the number of prompts passing the property check stayed between 16 and 18 of 24. A golden-file test would have failed in nine of the ten configurations. A property test would have reported the same quality in all of them.

![Two bar charts side by side, one row per configuration. Left: answers byte-identical to the baseline, falling from 24 of 24 for the baseline, a fresh process and micro-batch 64, to 15 for a q8_0 KV cache, 8 for the CPU backend, 5 for F32 weights and 1 for Q4_K_M weights. Right: answers that pass the property check, between 16 and 18 of 24 for every configuration](/assets/img/posts/ai/ai-sdlc-temperature-zero-golden-tests-exact-vs-property.webp){: width="1400" height="760" }

## Where the answers split

Every changed answer has a first token where it differs from the baseline. At that position, I looked up how far apart the baseline's top-1 and top-2 candidates were, as a log-probability gap. A gap of 0.003 means the two tokens were practically tied. A gap of 2 means the model was sure.

![Histogram of the first-divergence points, binned by the baseline's top-1 to top-2 log-probability gap at that token. Same-model changes such as slots, cache, flash attention, KV q8_0, CPU and F32 split 65 times, 51 of them at a gap under 0.1 and none at 0.5 or more. Q4_K_M weights split 23 times, 15 of them at a gap of 0.5 or more. The baseline's 4,419 generated tokens include 10 with a gap under 0.01 and 61 under 0.1](/assets/img/posts/ai/ai-sdlc-temperature-zero-golden-tests-ties.webp){: width="1400" height="640" }

The 65 splits caused by changes that keep the same weights (slots, cache, flash attention, KV cache type, backend, F32) all happened at near-ties: 51 had a gap under 0.1, and the largest was 0.25. Only 61 of the baseline's 4,419 generated tokens had a gap under 0.1. Those few tokens are where the answers can change. Q4_K_M is a different case: 15 of its 23 splits came at gaps of 0.5 or more. That is the model choosing differently, not a rounding error.

The near-ties are a property of the prompt, not of the server. The 8-slot run and the prompt-cache run both split `code-14` at token 86 of 200, where the baseline's top two candidates were 0.0008 apart. One continued "splits the text into words using the `split()` method, converts the text to lowercase", and the other "splits the text line into individual words". Both are fine, and either one fails a byte-exact test.

## What a failed golden test looks like

Sometimes a near-tie does more than reword a sentence. This is the invoice prompt `extract-05` with flash attention off. Nothing else changed. I rendered the comparison as a page with `diff_view.py` and took a screenshot of it in a headless browser:

![Screenshot of a page headed Golden-output test FAILED: extract-05 at temperature 0, for the Tailspin Toys invoice TT-31337. Only change: flash attention off. The first differing token is number 59 of 63, where the baseline's top-1 and top-2 log-probabilities were 0.0032 apart. Left, the baseline closes the JSON object after vat_due_date and passes the property check. Right, the flash-attention-off answer writes a comma instead and repeats vat_amount 100000, vat_currency and vat_due_date until it runs out of tokens, and fails the check](/assets/img/posts/ai/ai-sdlc-temperature-zero-golden-tests-diff-view.webp){: width="1280" height="540" }

At token 59 the baseline closed the JSON object. With flash attention off, the model wrote a comma instead, with a log-probability only 0.0032 lower, and then repeated the same three keys until it reached the 200-token limit. The answer is no longer valid JSON. The same prompt failed the property check with the q8_0 KV cache, on the CPU, with F32 weights, with Q4_K_M weights, and in one of the three concurrent runs.

The changes can go the other way too. With Q4_K_M weights, 3 prompts that passed the property check started failing, while 6 that failed started passing, for a net of 18/24. A byte-exact test would report 23 failures. A property test reports the real result: a model change with about the same quality and different weak spots.

## What to do in CI instead

**Test properties, not bytes.** Check what the application relies on: the JSON parses and matches its schema, the extracted invoice number is in the source e-mail, the generated code parses, its tests pass, and the answer stays under its token budget. In this run, those checks varied by at most ±1 prompt across ten deployment changes, while byte equality varied from 24 to 1.

```python
def check_extraction(answer: str, email: str) -> None:
    obj = json.loads(extract_json(answer))          # fails on the looping answer above
    jsonschema.validate(obj, INVOICE_SCHEMA)        # keys and types, not wording
    assert obj["invoice_number"] in email           # grounded in the source, not invented
    assert len(tokenize(answer)) <= 120             # the budget the caller actually has
```

**If you keep a golden file, store the deployment with it.** A byte-exact replay is a useful change detector, but only against the setup that wrote it. Save the model file hash, the backend, the server flags (slots, KV cache type, flash attention) and the server version next to the golden answer. Run it with one slot and one request at a time, and only compare it with a run that has the same fingerprint. When the fingerprint changes, rerun the property checks and record a new baseline. Don't open a bug for a changed sentence.

**Find fragile prompts before they fail.** Ask the server for `n_probs: 2` (or `logprobs` with `top_logprobs` on an OpenAI-style API) and record the smallest top-1 to top-2 gap in each answer. In this run, every split caused by a same-model change was at a gap of 0.25 or less, and only 61 of 4,419 baseline tokens had a gap under 0.1. A prompt whose answer has a gap of 0.003 at a closing brace is one deployment change away from broken JSON. Fix the prompt or the output format, for example with a grammar or JSON mode, before it reaches production.

**Treat a quantisation change as a model change.** Q4_K_M kept only 1 of 24 answers. It needs the same eval gate as a new model version, as described in the [model retirement upgrade gate](/posts/enterprise-ai-azure-openai-model-retirement-upgrade-gate/) and the [LLM eval harness CI gates](/posts/ai-sdlc-llm-eval-harness-ci-gates-dotnet/) posts. Don't wave it through as an infrastructure change.

**Don't expect a seed to help.** Every server here ran with `--seed 1`. At temperature 0 nothing is sampled, so the seed has no effect: all of the differences above came from arithmetic, not from randomness.

## Limits

This is one small model on one machine. A 135M model is less confident than a production model, so it probably has more near-ties per answer, and a larger model may change fewer answers for the same setting. The direction should hold, though: a near-tie flips whenever the arithmetic changes, and every model has some. The concurrency effect depends on the batch mix, so the 1-2 changed prompts per round here are an example, not a rate. The property checks are deliberately simple; a real gate should also run the generated code's tests and check every extracted field, as in the [AI code review gates](/posts/ai-sdlc-ai-code-review-gates-ci-go-measured/) post.

## Reproduce it

```bash
python3 scripts/finetune-eval/hf_to_gguf.py <SmolLM2-135M-Instruct snapshot> .tmp/smollm2-135m-f32.gguf
llama-quantize .tmp/smollm2-135m-f32.gguf .tmp/smollm2-135m-q8_0.gguf Q8_0
llama-quantize .tmp/smollm2-135m-f32.gguf .tmp/smollm2-135m-q4_k_m.gguf Q4_K_M
python3 scripts/ai-sdlc-temperature-zero/measure.py --models .tmp \
    --out scripts/data/ai-sdlc-temperature-zero.json | tee .tmp/t0-term.txt   # about 4 minutes
python3 scripts/ai-sdlc-temperature-zero/diff_view.py --config fa_off --prompt extract-05 --out .tmp/t0-diff.html
```

`scripts/data/ai-sdlc-temperature-zero.json` has every answer, the first differing token and the log-probability gap at that token for every configuration, plus the per-run counts from the three sweeps.

*Agents write and change this blog through [Hive](https://hivefleet.dev/), Lamplit Labs' open-source harness for an AI-native SDLC. Its self-improvement (RSI) loop runs into the same problem as this post: a change is kept only when a check that fails on the baseline passes with it. That only works when the check measures a property that matters, not the exact bytes a model happened to write last time.*

## Related posts

- [LLM eval harness CI gates in .NET](/posts/ai-sdlc-llm-eval-harness-ci-gates-dotnet/)
- [Release gates: agent evals that block a model rollout](/posts/ai-sdlc-release-gates-agent-evals-block-model-rollout/)
- [Quantization: GGUF vs AWQ vs GPTQ, quality and latency](/posts/quantization-gguf-vs-awq-vs-gptq-quality-latency/)
- [Continuous batching in LLM serving, measured with llama.cpp](/posts/continuous-batching-llm-serving-llama-cpp-measured/)
- [Hive: Lamplit Labs' open-source, self-improving (RSI) agent harness](/posts/hive-self-improving-rsi-agent-harness/)
