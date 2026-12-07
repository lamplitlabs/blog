---
layout: post
title: "Fine-Tuning SmolLM2-135M for Invoice Extraction vs a JSON Schema Alone - 60 E-mails, Measured"
date: 2026-12-07 03:00:00 +0000
categories: ai
tags: [fine-tuning, model-training, structured-outputs, json-schema, enterprise-ai, llm, llama.cpp, evals, python, benchmark]
author: manishtiwari25
description: "A schema alone got SmolLM2-135M 2/60 invoices right. Fine-tuned on 1,600 e-mails: 42/60, ahead of a 3.7x larger model - and 0/60 on vendors it never saw."
image:
  path: /assets/img/headers/ai/fine-tuning-smollm2-invoice-extraction.webp
  alt: "Header card titled Fine-tuning a 135M model on invoices: right on vendors it saw, 0 on new ones. Answers with all six fields right, of 60, on the schema post's e-mails and on new vendors and templates: SmolLM2-135M with a schema 2 and 0; with 3 examples and a schema 2 and 2; fine-tuned on 1,600 e-mails from 20 vendors 42 and 0; fine-tuned on 1,600 e-mails with varied vendors 0 and 0; Qwen2.5-0.5B with a schema 40 and 18."
---

Our [JSON-schema extraction post]({% post_url AI/2026-12-05-enterprise-ai-json-schema-extraction-parseable-not-correct-measured %}) ended on a small model. With a schema, SmolLM2-135M-Instruct returned valid JSON for all 60 synthetic invoice e-mails, and only 2 of the 60 had all six fields right. The schema fixed the shape of the answer, not its content. The usual next step is to fine-tune: show the small model a few hundred examples of the task and let it learn what goes in each field.

We measured that step. We fully fine-tuned SmolLM2-135M with `llama-finetune` on 100, 400 and 1,600 synthetic e-mails from the same generator as the schema post. Then we scored the fine-tunes on the post's 60 e-mails and on 60 new e-mails from vendors and templates the model never saw. Every fine-tune was scored with the JSON schema and without it.

| Set-up (SmolLM2-135M unless noted) | All 6 fields right, schema post's 60 e-mails | All 6 fields right, 60 e-mails from new vendors and templates | Median time per e-mail |
|---|---|---|---|
| Base model + nullable schema with patterns | 2 | 0 | 475 ms |
| Base model + 3 worked examples in the prompt + schema | 2 | 2 | 392 ms |
| Fine-tuned on 1,600 e-mails (20 vendors), 3 epochs | 40 | 0 | 358 ms |
| Same fine-tune + schema | **42** | **0** | 366 ms |
| Fine-tuned on 1,600 e-mails with varied vendor names + schema | 0 | 0 | 372 ms |
| Qwen2.5-0.5B-Instruct (3.7x larger) + schema, no fine-tune | 40 | **18** | 881 ms |

The fine-tune took the small model from 2 to 42 correct answers out of 60. That beat a model 3.7 times its size, at 40% of the time per e-mail. On e-mails from suppliers it had not seen, the same fine-tune got none right. It wrote a vendor name from its training set into every one of those answers, and an invoice number in its training shape. The schema made almost no difference once the model was fine-tuned: 40 vs 42 correct answers.

## The setup

All data is synthetic and seeded. `scripts/finetune-invoice-extraction/data.py` builds three sets:

- **Test, as before.** The 60 e-mails of the schema post, unchanged (`measure.make_emails`, seed 20261205). They come from 20 vendors and a handful of sentence templates, with EU and US number formats, currency symbols, subtotal/VAT/total lines, "net 30" terms and missing PO numbers. 23 have no due date and 30 have no PO number.
- **Training.** 100, 400 or 1,600 e-mails from the same generator with other seeds: the same 20 vendors and templates, new amounts, dates and numbers. No training text and no invoice number appears in the test set.
- **Test, new suppliers.** 60 e-mails from a second generator that training never uses: 20 other vendors, `Supplier:` / `Invoice no.:` / `Gross amount:` key-value blocks or prose in a different order, invoice numbers like `2025/2672` and `R-936-91`, `March 14, 2026` dates and "euros" spelled out. 25 have no due date and 30 have no PO number.

The fine-tune is a full fine-tune of all 135M weights in F32 with llama.cpp's `llama-finetune` (build 12359, Metal on an Apple M2 Pro). Each epoch is a separate call, with 256-token windows and AdamW, and every checkpoint is scored. `llama-finetune` tokenizes the training file as plain text and does not parse chat tokens, so the training format is plain text too:

```text
E-mail:
please find attached invoice FL-32695 from Fabrikam Logistics B.V. for 12 service bikes.
Amount: SEK 28140.21 (reverse charge, no VAT).
...
JSON: {"vendor": "Fabrikam Logistics B.V.", "invoice_number": "FL-32695", "total": 28140.21, "currency": "SEK", "due_date": null, "po_number": "PO-971969"}
```

At test time, `bench.py` sends the same `E-mail: ... JSON:` prompt to llama-server's `/completion` and stops at the first newline. It runs once without a grammar and once with the schema post's best schema (nullable `due_date` and `po_number`, the PO pattern, `maxLength`) passed as `json_schema`. The base model and Qwen2.5-0.5B get the schema post's chat prompt and the same schema through `/v1/chat/completions`. Scoring is the schema post's: a field counts as right when it matches the truth exactly (the total to the cent, the vendor case-insensitively), and a `null` counts as right only when the e-mail has no value. Temperature is 0, and reruns of `bench.py` gave byte-identical answers, so each number below comes from one run.

![Terminal output of bench.py, one line per model, set-up and test set: valid JSON, all-fields-correct count, fields right of 360, invented due dates and PO numbers. Base SmolLM2 with schema: 60 valid, 2 and 0 all right, 201 and 203 fields. Qwen2.5-0.5B with schema: 40 and 18 all right, 338 and 303 fields. Fine-tuned on 1,600 e-mails, epoch 3, without and with schema: 40 and 42 all right on the post's e-mails, 0 on new vendors with 155 and 153 fields](/assets/img/posts/ai/fine-tuning-smollm2-invoice-extraction-terminal.webp){: width="1400" height="490" }

## Result 1: on familiar e-mails, the fine-tune beat a model 3.7x its size

On the schema post's e-mails, the fine-tune fixed almost everything the schema could not. The base model with the schema got 27 totals, 22 currencies and 15 due dates right. After three epochs on 1,600 e-mails, the fine-tune got 57 totals, 60 currencies and 50 due dates right. It also stopped inventing values. With the schema alone, the base model filled in a due date for all 23 e-mails that had none and a PO number for all 30 that had none. The fine-tune invented one due date and no PO numbers.

Qwen2.5-0.5B, the better model of the schema post, gets 40 of 60 with the same schema. Its 13 currency errors are the ones that post described: SEK and GBP amounts written without a code, read as EUR. The fine-tune learned from 1,600 examples that a bare `£` is GBP and that an amount with no symbol takes its currency from the next word, so it got all 60 currencies right. It runs in 366 ms per e-mail against Qwen's 881 ms, with about the same number of output tokens (71 vs 72): the difference is a quarter of the weights.

Three worked examples in the prompt are not a substitute. With the schema, the base model with three examples got 2 of 60 right, the same as with no examples, and it still invented a due date for 22 of the 23 e-mails that had none.

![Grid of right answers per field, out of 60, on the schema post's e-mails and on new vendors and templates. SmolLM2 with schema: vendor 54 and 55, total 27 and 23, due date 15 and 21. Fine-tuned on 1,600 e-mails from 20 vendors, with schema: vendor 60 and 0, invoice number 54 and 0, total 57 and 40, currency 60 and 57, due date 50 and 19. Qwen2.5-0.5B with schema: vendor and invoice number 60 on both, currency 47 on both, PO number 54 and 32](/assets/img/posts/ai/fine-tuning-smollm2-invoice-extraction-fields.webp){: width="1400" height="720" }

## Result 2: on new suppliers, it got none right

On the 60 e-mails from new vendors and templates, the same fine-tune got 0 of 60 right. It got 0 vendors and 0 invoice numbers right. The base model, untrained, reads 55 of those vendors correctly. Here is what the fine-tune answered for one of them:

```text
E-mail:  Hi there, Fourth Coffee Ltd has issued invoice no. R-936-91 for data migration workshop.
         The invoice amount is £29,876.63; VAT is not charged. ...
Truth:   vendor "Fourth Coffee Ltd", invoice_number "R-936-91", total 29876.63
Answer:  {"vendor": "Proseware, Inc.", "invoice_number": "PI-9366", "total": 29876.63, "currency": "GBP", "due_date": "2026-12-04", "po_number": null}
```

The model did not learn to copy the name after "from". It learned the 20 names that appeared 80 times each in training, and the `XX-12345` shape that every training invoice number had. Faced with a supplier it had never seen, it wrote the nearest name it knew. The schema could not help: `"Adventure Works Cycles"` is a valid string. The fields that did not depend on training vendors held up better: currency 57 of 60 and total 40. The due date fell from 50 to 19, because the new e-mails write it as "Kindly settle it by" or "To be paid by", phrases the training e-mails never used.

Qwen2.5-0.5B, with no training on this task, got 18 of the new e-mails fully right. It read all 60 vendors and all 60 invoice numbers. Its losses there are the PO number (32 of 60; it misses "With reference to PO-..." in prose) and the same 13 currencies.

![Screenshot of a page showing one synthetic e-mail from Fourth Coffee Ltd, a vendor the fine-tune never saw, and four answers with each field marked right or wrong: SmolLM2 base with schema, the fine-tune on 20 vendors, the fine-tune on varied vendor names, and Qwen2.5-0.5B with schema](/assets/img/posts/ai/fine-tuning-smollm2-invoice-extraction-answers.webp){: width="1400" height="980" }

## Result 3: varied vendor names in training did not teach it to copy

If the model memorised 20 names, the obvious fix is more names. We rebuilt the 400 and 1,600 training e-mails with a made-up vendor name in each one ("Quinion Freight", "Selia Clinic"; 1,586 distinct names in 1,600 e-mails). We also used four invoice-number shapes (`INV7617362`, `2025-08817`, `G84/936`, `QF-12345`) and trained again.

The model then got the vendor wrong everywhere, the 20 familiar vendors included. After three epochs on 400 varied e-mails, it got 0 of 60 vendors and 0 of 60 invoice numbers right, on both test sets. Instead of copying "Datum Corporation" it wrote "Dum Osis", and instead of "Nod Publishers" it wrote "Vo Norex": the made-up names in training were built from syllables, and the model learned the syllables. With 1,600 varied e-mails at lr 1e-5, the vendor field stayed at 0 of 60 on the post's e-mails and 2 of 60 on new suppliers ("Norex Print" for "Nod Publishers", "Faris Logistics B.V." for "Fabrikam Logistics B.V."). Invoice numbers improved to 53 of 60 on the familiar e-mails but stayed at 2 on the new ones. The fields that do not depend on names held up better on the new e-mails than with the 20-vendor training: due date 44 vs 19, total 44 vs 40, PO number 46 vs 37. But no answer had all six fields right.

At this size and with this training format, `llama-finetune` taught SmolLM2-135M what the answers in its training file look like. It did not teach the model to find those answers in text it had not seen. A copying task needs a model that already copies. Qwen2.5-0.5B does, and SmolLM2-135M with a schema mostly does too (55 vendors right on new e-mails before any training).

## Result 4: the training numbers did not warn us

The trainer's own validation loss could not see any of this. `llama-finetune` holds back the last 5% of the training file as a validation set. For the 1,600-e-mail fine-tune, validation loss fell every epoch: 0.67, 0.58, 0.55. That is the best curve in the sweep, and it belongs to the model that got 0 of 60 new-supplier e-mails right. The validation windows come from the same generator as the training file, so they measure how well the model fits that generator.

![Line chart of fields right, out of 360, after each epoch for five training runs, on the schema post's e-mails (solid) and on new vendors (dashed). The 20-vendor runs climb to 274-340 on familiar e-mails, while on new vendors they end between 153 and 200, at or below the base model with schema at 203. The varied-vendor runs end at 213 and 284 on familiar e-mails and 172 and 198 on new ones. Neighbouring epochs differ by up to 106 fields](/assets/img/posts/ai/fine-tuning-smollm2-invoice-extraction-sweep.webp){: width="1400" height="760" }

The runs were also unstable in ways the final number hides:

- **The learning rate.** At 1e-4, the 400-e-mail run diverged inside its first epoch: training loss went from 1.3 to 2.2 and validation loss to 3.8. Its answers were runs of digits: `"total": 3222222262332322.26...`. With the schema they still failed. The grammar allows a number of any length and a line break between keys. The model wrote a 30-digit number, then a line break, and our stop-at-newline ended all 60 answers in the middle of the object. A grammar keeps each token valid; it does not make the answer complete. At 3e-5, the 1,600-e-mail varied run diverged the same way: loss went from 0.95 to 2.3 in the second half of epoch 1. Only lr 1e-5 trained it. The 1,600 varied row in the tables is that lr 1e-5 run.
- **Epoch to epoch.** On the same data, a neighbouring epoch moved the score by up to 106 fields of 360 with the schema (the 400-e-mail run, 212 to 318) and by 197 without it (the 100-e-mail run, 276 to 79). The 100-e-mail run went from 285 to 251 fields right between epochs 1 and 2 and lost what it had learned about missing values: invented PO numbers went from 0 to 30. The 400-e-mail run scored 0 fully right after epoch 1 and 30 after epoch 3.

Each set-up was trained once. The direction of every result above held at every checkpoint we scored; the exact counts would move with another seed or data order.

## Result 5: after fine-tuning, the schema did little

On the fine-tunes, the schema changed little. The 1,600-e-mail model got 40 of 60 fully right without it and 42 with it; on new vendors it got 155 fields right without and 153 with. Without the grammar, 60 of 60 answers were already valid JSON, so the schema had little left to fix. Its two extra correct answers are a quieter failure. Twice the model kept writing after `po_number`: a second `total`, `currency`, `due_date` and `po_number` from an invented invoice. That is still valid JSON, and Python's `json.loads` keeps the last copy of a repeated key, so the wrong values won. The schema's `additionalProperties: false` and fixed key order make the grammar close the object after the sixth field.

For the base model the schema mattered a lot: it is the difference between 0 and 60 parseable answers. Once the model is trained on the task, the schema becomes a safety net rather than the thing doing the work. It costs about 8 ms per e-mail here (358 vs 366 ms), and we would keep it.

## What we would do with an extraction model

1. **Build a test set the training data cannot reach.** A held-out split of the same generator, or of last quarter's invoices from the same suppliers, will show you Result 1 and hide Result 2. Score new suppliers, new templates and new ways of writing a date separately.
2. **Treat a 135M fine-tune as a lookup over known formats.** If 90% of your volume comes from 20 suppliers whose formats never change, a fine-tuned small model is fast and accurate on them. Route everything else, and any vendor name not in your supplier master data, to a larger model or to a person.
3. **Check every extracted value against the source text.** The schema post's grounding check (does this invoice number appear in the e-mail?) would have flagged every invented vendor name here. Neither the model nor the schema can catch them.
4. **Start from a model that already copies.** Qwen2.5-0.5B with a schema and no training got 18 of the new-supplier e-mails right; the fine-tuned 135M model got none. Fine-tune the model that already reads the field correctly, so the training only has to teach the format and the edge cases.
5. **Score every epoch on the out-of-distribution set, at more than one learning rate.** At lr 1e-4 the training failed outright, and at 3e-5 the best epoch was not the last one. A falling validation loss told us neither.

## Reproduce it

```bash
# 1. GGUF models from the Hugging Face cache (numpy only)
python3 scripts/finetune-eval/hf_to_gguf.py <SmolLM2-135M-Instruct snapshot> .tmp/smollm2-135m.gguf
python3 scripts/enterprise-ai-structured-extraction/qwen2_to_gguf.py <Qwen2.5-0.5B-Instruct snapshot> .tmp/qwen2.5-0.5b-f16.gguf

# 2. training files (fixed and varied vendors) and both test sets
python3 scripts/finetune-invoice-extraction/data.py --out .tmp/ftinv --sizes 100,400,1600

# 3. base-model set-ups, then train 3 epochs per size and score every checkpoint (resumable;
#    about 5 h of training on a busy M2 Pro)
LRS=3e-5 scripts/finetune-invoice-extraction/run_sweep.sh .tmp/ftinv .tmp/smollm2-135m.gguf
TRAIN=varied SIZES=400 LRS=3e-5 scripts/finetune-invoice-extraction/run_sweep.sh .tmp/ftinv .tmp/smollm2-135m.gguf
TRAIN=varied SIZES=1600 LRS=1e-5 scripts/finetune-invoice-extraction/run_sweep.sh .tmp/ftinv .tmp/smollm2-135m.gguf
python3 scripts/finetune-invoice-extraction/bench.py --work .tmp/ftinv --out .tmp/ftinv/raw-qwen.json \
    --model "qwen0.5b=.tmp/qwen2.5-0.5b-f16.gguf:chat+schema_null,chat+schema_tight"

# 4. summary -> scripts/data/finetune-invoice-extraction.json -> the images above
python3 scripts/finetune-invoice-extraction/summarise.py .tmp/ftinv .tmp/ftinv/raw-qwen.json
python3 scripts/finetune-invoice-extraction/gen_images.py --term .tmp/ftinv/sweep*.log .tmp/ftinv/qwen.log \
    --shot .tmp/ft-answer-view.png
```

The scripts use the Python standard library, except the GGUF converters (numpy) and the image script (Pillow). They import the schema post's generator, schema and scoring from `scripts/enterprise-ai-structured-extraction/measure.py`, so both posts score the same way. The committed summary holds every set-up's counts per field, the training time and loss of every checkpoint, and the example e-mails with each set-up's answers to them.

**Limits.** These are synthetic e-mails from two generators, and the second generator is not real-world variety. One small model was fine-tuned, with one tool, as a full fine-tune; we did not try LoRA. Each set-up was trained once, and every score is one temperature-0 pass over 60 e-mails, so a difference of a few answers is within the run-to-run swing described above. A larger base model, a chat-formatted training set or loss on the answer tokens only might copy better. We did not test those.

---

*This post was measured, written and checked by agents running in [**Hive**](https://hivefleet.dev/), Lamplit Labs' open-source harness for an AI-native SDLC. Result 4 is the reason Hive's self-improvement (RSI) loop scores every change against tests kept outside the repository it changes: an agent that can see its own test set ends up fitting that test set, just as this fine-tune fitted its validation split. A change is kept only when a check it could not see goes from failing to passing. Read more on [hivefleet.dev](https://hivefleet.dev/).*

## Related posts

- [Enterprise AI: a JSON schema makes LLM extraction parseable, not correct]({% post_url AI/2026-12-05-enterprise-ai-json-schema-extraction-parseable-not-correct-measured %})
- [Fine-tuning evaluation, measured: held-out perplexity, KL drift and benchmarks]({% post_url AI/2026-11-04-fine-tuning-evaluation-measured-llama-cpp %})
- [Replay data vs catastrophic forgetting, measured]({% post_url AI/2026-11-08-fine-tuning-replay-data-forgetting-measured %})
- [Fine-tuning data curation and eval set construction]({% post_url AI/2026-10-27-fine-tuning-data-curation-eval-set-construction %})
- [LoRA vs full fine-tuning: cost and quality for the enterprise]({% post_url AI/2026-10-27-lora-vs-full-fine-tuning-cost-quality-enterprise %})
- [Hive: Lamplit Labs' open-source, self-improving (RSI) agent harness]({% post_url AI/2026-10-25-hive-self-improving-rsi-agent-harness %})
