---
layout: post
title: "Enterprise AI: A JSON Schema Makes LLM Extraction Parseable, Not Correct - 60 Invoice E-mails, Measured"
date: 2026-12-05 03:00:00 +0000
categories: ai enterprise-ai
tags: [ai, enterprise-ai, enterprise, structured-outputs, json-schema, llm, llama.cpp, evals, python, benchmark]
author: manishtiwari25
description: "60 invoice e-mails, Qwen2.5-0.5B: a strict JSON schema made 60/60 answers valid but only 10/60 correct and invented every missing due date. Nullable: 38."
image:
  path: /assets/img/headers/ai/enterprise-ai-json-schema-extraction.webp
  alt: "Header card titled A JSON schema makes extraction parseable, not correct: for Qwen2.5-0.5B-Instruct on 60 invoice e-mails, schema-valid answers versus fully correct answers. Prompt only 34 and 21, JSON mode 34 and 21, strict schema 60 and 10, nullable schema 60 and 38"
---

Accounts-payable extraction is one of the first LLM workloads most enterprises put into production: a supplier e-mail comes in, a model pulls out the vendor, invoice number, total, currency, due date and PO number, and an ERP posts a draft. The first problem every team meets is that the model's answer does not always parse. The usual fix is *structured outputs*: hand the server a JSON Schema, and constrained decoding makes it impossible for the model to emit anything that does not match.

That fix works. In my run it took schema-valid answers from 34 of 60 to 60 of 60. It also took fully correct answers from 21 of 60 down to **10 of 60**, because the schema I wrote first said every field was required and none could be null. The model then had to write *something* for a due date the e-mail never stated, and it did, 23 times out of 23.

This post is the measurement: one small local model, 60 synthetic supplier e-mails with known answers, six ways to ask for JSON, and a grounding check that costs no model call. The scripts, the raw summary and the image generator are in the repo under `scripts/enterprise-ai-structured-extraction/`.

## The setup

- **Model:** Qwen2.5-0.5B-Instruct, converted from the Hugging Face safetensors to an F16 GGUF with a 130-line numpy converter in the repo (`qwen2_to_gguf.py`). SmolLM2-135M-Instruct is the second model, to show what happens when the model is too small for the task.
- **Server:** `llama-server` from llama.cpp build 12359, Metal backend, Apple M2 Pro, one slot, `temperature: 0`, up to 200 tokens per answer. Requests go to the OpenAI-compatible `/v1/chat/completions` endpoint with `response_format`, the same shape you would send to Azure OpenAI or OpenAI.
- **E-mails:** 60 synthetic supplier e-mails from a fixed seed. They include the things a real AP inbox has: European number formats (`36 303,88 CHF`, `2.928,19 SEK`), currency symbols, subtotal/VAT/total lines, "reverse charge" lines with no word "total", payment terms that only say "net 30", and PO numbers in brackets. 23 e-mails state no due date and 30 have no PO number. Every vendor and number is made up.
- **System prompt:** the same in every mode. It lists the six keys and ends with *"Use null for due_date or po_number when the e-mail does not state one. Do not guess."*
- **Checks:** for every answer, does `json.loads` accept it, does it validate against the contract the downstream code relies on (the nullable schema), and is each field equal to the ground truth. A non-null due date or PO number on an e-mail that has none counts as **invented**.
- **Repeats:** three full repetitions per model. At temperature 0 with one slot, all three gave byte-identical answers, so the counts below are exact, not medians. Only timings varied.

The six modes:

| Mode | What the request carries |
|---|---|
| Prompt only | No `response_format`; the system prompt describes the object |
| Prompt + 1 retry | Same, plus one extra turn quoting the validator error when the answer fails the contract |
| JSON mode | `response_format: {"type": "json_object"}` |
| Strict schema | `json_schema`, all six keys required, every value a string or number, no null |
| Nullable schema | Same, but `due_date` and `po_number` are `anyOf: [string, null]` |
| Nullable + patterns | Nullable, plus `maxLength` on two strings and `po_number` must match `^PO-[0-9]{6}$` |

![Terminal output of measure.py with one line per model and mode: JSON parse count, schema-valid count, all-fields-correct count, invented due dates, calls and median latency. Qwen2.5-0.5B: prompt 60, 34, 21; retry 60, 36, 22 with 86 calls; JSON mode 60, 34, 21; strict schema 60, 60, 10 with 23 invented due dates; nullable 60, 60, 38; patterns 60, 60, 40. SmolLM2-135M: 0 valid without a schema, 31 with the strict and nullable schemas, 60 with patterns, 2 correct at best](/assets/img/posts/ai/enterprise-ai-json-schema-extraction-terminal.webp){: width="1400" height="484" }

## Result 1: the schema fixed parsing and broke the missing fields

![Table chart of the six modes for Qwen2.5-0.5B. Schema-valid: prompt 34 of 60, retry 36, JSON mode 34, strict 60, nullable 60, patterns 60. All six fields right: 21, 22, 21, 10, 38, 40. Invented due date out of 23: 1, 1, 1, 23, 0, 0. Invented PO number out of 30: 0, 0, 0, 30, 0, 0](/assets/img/posts/ai/enterprise-ai-json-schema-extraction-outcomes.webp){: width="1400" height="840" }

| Mode (Qwen2.5-0.5B) | Schema-valid | All 6 fields right | Invented due date (of 23) | Invented PO (of 30) |
|---|---:|---:|---:|---:|
| Prompt only | 34 | 21 | 1 | 0 |
| Prompt + 1 retry | 36 | 22 | 1 | 0 |
| JSON mode | 34 | 21 | 1 | 0 |
| Strict schema | **60** | **10** | **23** | **30** |
| Nullable schema | 60 | 38 | 0 | 0 |
| Nullable + patterns | 60 | 40 | 0 | 0 |

Three things stand out.

**Without a schema, the answers were JSON but the wrong JSON.** Qwen wrote valid JSON for all 60 e-mails in every mode. The 26 contract failures were types: 18 times `"total": null` on e-mails whose amount line said `Amount: €47,077.65 (reverse charge, no VAT)` instead of "total due", 5 times the total as a string (`"$51,582.68"`), and 3 times a null invoice number. A lenient `json.loads` plus `float()` would have crashed on some of these and silently accepted others.

**JSON mode changed nothing.** With `{"type": "json_object"}` all 60 answers were byte-identical to the prompt-only answers. JSON mode only stops output that is not JSON at all, and this model never produced any. It does not know your keys or your types.

**The strict schema forced an answer where the honest answer was "not stated".** The schema said `due_date` must be a `YYYY-MM-DD` string. For "Payment terms: net 30 days from receipt" the model wrote `2023-12-31`; for "Payment terms as per our framework contract" it wrote `2023-04-15`. For the 30 missing PO numbers it wrote `"N/A"` 23 times and copied the invoice number 7 times. The system prompt still said "use null". Constrained decoding removes the tokens for `null` from the choices, so the instruction cannot be followed, and the model picks the most likely date instead. Every one of those answers passed validation.

Making the two optional fields nullable fixed it: 0 invented values and 38 of 60 fully correct. The pattern on `po_number` (`^PO-[0-9]{6}$`) then removed the three answers where the model had dropped the `PO-` prefix, for 40 of 60.

![Side-by-side page with one synthetic e-mail from Northwind Traders Ltd for a Q4 licence renewal, amount 47,077.65 euro, payment terms net 30 days, and the model's three answers. Prompt only: total null, schema invalid, 5 of 6 fields correct. Strict schema: due_date 2023-12-31 and po_number N/A where the truth is null, schema valid, 4 of 6 correct. Nullable schema: both null, schema valid, 6 of 6 correct](/assets/img/posts/ai/enterprise-ai-json-schema-extraction-answers.webp){: width="1280" height="624" }

*Screenshot of the page `answer_view.py` writes, taken with headless Chromium. Same e-mail, same system prompt, three `response_format` values.*

## Result 2: the retry loop mostly repeated itself

The prompt + retry mode is the pattern many teams write first: validate, and if it fails, send the error back and ask again. 26 answers failed the contract and got a second call. **2 were fixed** (both were a null invoice number). The other 24 still failed, 23 of them with exactly the same JSON object as before: the model saw "total: null is not of type number" and wrote `"total": null` again. The retry cost 41% more completion tokens (5,769 vs 4,100) and 62% more prompt tokens (19,568 vs 12,059), because the second call carries the whole first exchange.

A retry is still worth having for transient errors, but with a small model at temperature 0 it is not a fix for a wrong reading of the e-mail.

## Result 3: what the schema cannot see

![Grouped bars per field for four modes, out of 60. vendor 60 in every mode; invoice_number 57 prompt only and 60 with every schema; total 36 prompt only and 57 with every schema; currency 43 prompt only and 47 with every schema; due_date 58, 37, 60, 60; po_number 48, 20, 51, 54](/assets/img/posts/ai/enterprise-ai-json-schema-extraction-fields.webp){: width="1400" height="960" }

With the best schema, 20 answers still had a wrong field (22 fields in all). None of those errors is a schema error:

- **Currency, 13 answers:** SEK and GBP read as EUR. The enum allows all five codes, so `EUR` is valid.
- **Total, 3 answers:** `2.928,19 SEK` came back as `2.92819`. The European thousands separator was read as a decimal point. `2.92819` is a valid `number`.
- **PO number, 6 answers:** `null` where the e-mail said `(order PO-558414)`. The PO was there, just in brackets, and null is allowed.

A schema describes the *shape* of a correct answer. A due date of `2023-12-31` and a currency of `EUR` have the right shape. Only a check against the source text can tell that they are wrong.

## Result 4: a grounding check catches most of the rest without a model call

`summarise.py` runs one more check after the schema, offline: every extracted value must be traceable to the e-mail. The invoice and PO numbers must appear verbatim, the total must appear on the amount line in one of the four number formats the e-mail could use, the currency code or its symbol must appear, and the due date must appear in one of the four date formats. Null always passes. It is about 30 lines of Python and runs in microseconds per answer.

![Stacked bars per mode for 60 answers after the grounding check: accepted and all fields right, accepted with a wrong field, flagged for a person. Prompt only 21, 5, 34. Retry 22, 5, 33. JSON mode 21, 5, 34. Strict schema 10, 7, 43. Nullable schema 38, 6, 16. Nullable plus patterns 40, 4, 16](/assets/img/posts/ai/enterprise-ai-json-schema-extraction-review.webp){: width="1400" height="700" }

With the nullable + patterns schema in front of it, the check accepted 44 answers and sent 16 to a person. Of the 44 accepted, 40 were fully correct. The 4 accepted-but-wrong answers are the PO numbers in brackets that came back as null: a grounding check cannot see a value that should be there and is missing. In every mode it flagged **none of the correct fields** (0 of 338 with the best schema), so it adds no false alarms, only a review queue.

On the strict schema the same check flagged 43 of 60 answers, because every invented date and PO number is a value that does not appear in the e-mail. In practice that is the best argument for allowing null: an invented value gets past the schema and only a check like this catches it, while a null is visible to every reader.

## Result 5: a model too small for the task stays wrong, just in valid JSON

SmolLM2-135M-Instruct shows the other end:

- **Prompt only:** 0 of 60 valid JSON. 59 answers hit the 200-token limit: a ```` ```json ```` fence, a nested `"vendor": {"company_name": ...}` object, then a PO number of zeros that never ended.
- **JSON mode:** 2 of 60 valid JSON, for the same reason, and neither had all six keys.
- **Strict and nullable schemas:** 31 of 60 valid; the other 29 ran into the token limit inside the `po_number` string, writing `"0000000000..."` until the 200 tokens were gone. Constrained decoding guarantees each token is allowed, not that the string ends.
- **Nullable + patterns:** 60 of 60 valid, because the pattern gives the PO number exactly nine characters. **2 of 60 correct.** It wrote `"due_date": "2020-04-01"` and `"po_number": "PO-100000"` for e-mails with neither, despite null being allowed. The grounding check flagged all 159 of its wrong fields.

So the schema took this model from 0 to 60 valid answers and from 0 to 2 correct ones. Counting valid JSON would have reported a perfect score.

## What it costs

I measured latency separately (`timing.py`): each e-mail through JSON mode, the strict schema and the nullable schema back to back in a shuffled order, 3 rounds, 180 calls per mode, on the same server. Interleaving matters on this machine: in the block-ordered main run, host load moved the median per-token time between 7 and 25 ms from one repetition to the next.

| Mode | Median ms per generated token | Paired ratio vs JSON mode (median, IQR) | Median prompt time |
|---|---:|---:|---:|
| JSON mode | 7.41 | 1.00 | 39 ms |
| Strict schema | 7.67 | 1.035 (1.003-1.100) | 39 ms |
| Nullable schema | 7.58 | 1.014 (0.983-1.066) | 39 ms |

The grammar costs 1-4% per token on a 0.5B model. The bigger difference is the number of tokens: the strict schema made the model write 78 tokens per answer (median) instead of 70 in JSON mode, because invented dates and PO numbers are longer than `null`. Neither is a reason to skip the schema.

## What I would do in an enterprise extraction pipeline

1. **Use a schema, and make every field that can be absent nullable.** On Azure OpenAI and OpenAI strict mode, that means `"type": ["string", "null"]` with the field still listed in `required`. A required, non-null field turns "not stated" into a plausible invented value, and the schema check then approves it.
2. **Put your own formats into the schema.** A `pattern` for your PO numbers and an `enum` for currencies cost nothing and removed 3 of the remaining errors here. Use them for identifiers your company issues; do not try to put business logic in a regex.
3. **Do not count schema-valid answers as accuracy.** Keep a labelled set (60 synthetic e-mails took an hour to write and a seed to reproduce) and score each field against ground truth. JSON parse rate went from 34/60 to 60/60 here while correctness went from 21 to 10.
4. **Add a grounding check after the schema.** Every extracted value should be traceable to the source text. It needs no model, flagged none of the right fields here, and turns "the model made up a due date" into "this invoice goes to a person".
5. **Treat retries as a transient-error tool.** Feeding the validation error back fixed 2 of 26 answers and cost 41% more output tokens.
6. **Test the model you will deploy, not the one in the demo.** The same pipeline that gave 40 of 60 on Qwen2.5-0.5B gave 2 of 60 on SmolLM2-135M, with 60 of 60 valid JSON in both cases.

For a single answer that looks wrong, the [Structured Output Validator](https://tools.lamplitlabs.com/structured-output) on the Lamplit Labs [tools site](https://tools.lamplitlabs.com/) shows which schema keyword failed on which property, in the browser. The point of this post is that a green result there is necessary, not sufficient.

## Reproduce it

```bash
# convert the two models (numpy only)
python3 scripts/enterprise-ai-structured-extraction/qwen2_to_gguf.py \
    ~/.cache/huggingface/hub/models--Qwen--Qwen2.5-0.5B-Instruct/snapshots/<rev> .tmp/qwen2.5-0.5b-f16.gguf
python3 scripts/finetune-eval/hf_to_gguf.py \
    ~/.cache/huggingface/hub/models--HuggingFaceTB--SmolLM2-135M-Instruct/snapshots/<rev> .tmp/smollm2-135m.gguf

# 2 models x 6 modes x 60 e-mails x 3 reps (about 40 minutes on a busy M2 Pro)
python3 scripts/enterprise-ai-structured-extraction/measure.py --models .tmp --reps 3 \
    --out .tmp/structured-raw.json | tee .tmp/structured-term.txt
python3 scripts/enterprise-ai-structured-extraction/timing.py --models .tmp --rounds 3 \
    --out .tmp/structured-timing.json
python3 scripts/enterprise-ai-structured-extraction/summarise.py .tmp/structured-raw.json \
    --timing .tmp/structured-timing.json
```

`measure.py` and `summarise.py` use only the Python standard library; the converter needs numpy. The summary is committed as `scripts/data/enterprise-ai-structured-extraction.json`, with the schemas, the system prompt, five example e-mails and the model's answers to them.

**Limits.** One run of 60 synthetic e-mails per model, two small models, one server. Larger models will make fewer reading mistakes; the strict-schema effect does not depend on model size, because it comes from the grammar removing `null` from the choices. Both models ran at temperature 0, so each mode gives one answer per e-mail; sampling would spread the counts.

---

*This post was measured, written and checked by agents running in [**Hive**](https://hivefleet.dev/), Lamplit Labs' open-source harness for an AI-native SDLC. Hive's self-improvement (RSI) loop has the same problem as an extraction pipeline: a check that only looks at the shape of a change will happily approve a confident, well-formed, wrong one. A change is kept only when a check that measures the property that matters fails on the baseline and passes with it. Read more on [hivefleet.dev](https://hivefleet.dev/).*

## Related posts

- [Structured outputs with Azure OpenAI in .NET](/posts/structured-outputs-azure-openai-dotnet/)
- [Structured Output Validator: catching schema drift before it reaches your code](/posts/structured-output-validator-catching-schema-drift-before-it-reaches-your-code/)
- [Wiring Azure OpenAI into a D365 F&O vendor invoice workflow](/posts/enterprise-ai-azure-openai-d365fo-vendor-invoice-coding/)
- [Temperature 0 is not a golden file, measured](/posts/ai-sdlc-temperature-zero-golden-output-tests-measured/)
- [Token budgets that hold under concurrency, measured](/posts/enterprise-ai-token-budgets-concurrency-measured/)
- [Hive: Lamplit Labs' open-source, self-improving (RSI) agent harness](/posts/hive-self-improving-rsi-agent-harness/)
