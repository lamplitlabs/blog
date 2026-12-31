---
layout: post
title: "Fine-Tuning: Should the Prompt Count in the Loss? Measured at Five Learning Rates"
date: 2026-12-31 06:00:00 +0100
categories: ai
tags: [fine-tuning, model-training, llm, evals, python, benchmark, enterprise-ai]
author: manishtiwari25
description: "Train on the whole example or on the answer only? On a 135M model the winner flipped with the learning rate, and the easy test set never noticed."
image:
  path: /assets/img/headers/ai/fine-tuning-loss-mask.webp
  alt: "Header titled Which tokens go in the loss. Left: one invoice e-mail and its JSON answer, first with every line highlighted, then with only the answer highlighted. Right: a line chart of e-mails fully right on new suppliers at five learning rates, where the two lines cross."
---

A fine-tuning example has two parts: a prompt and the answer you want. The
training loss can cover both, or only the answer. In most trainers that is one
setting, and it is easy to never look at it.

We fine-tuned SmolLM2-135M to turn invoice e-mails into JSON, both ways, with
everything else equal. The first result looked clear: with the loss on every
token, the model got 34 of 60 e-mails from new suppliers right, against 23 with
the loss on the answer only. Then we lowered the learning rate, and the
answer-only model won, 33 to 26.

- **With each loss at its best learning rate, the two tied**: 34.0 and 32.7 of
  60, with runs of one setting up to 15 e-mails apart.
- **On a larger model, Qwen2.5-0.5B with LoRA, the choice hardly mattered**: 43
  to 46 of 60 for every combination we tried.
- **The easy test set saw none of this.** On suppliers from the training data
  all 30 small models scored between 55 and 60. On new suppliers the same models
  scored between 0 and 40.
- **One token mattered more than the whole prompt.** Leave the end token out of
  the loss and the model does not know when to stop: 1 of 60 answers was valid
  JSON.

## What "loss on the answer only" means

A causal language model learns to predict each next token. PyTorch's
cross-entropy skips every position whose label is
[`-100`](https://docs.pytorch.org/docs/stable/generated/torch.nn.CrossEntropyLoss.html),
so leaving the prompt out is a matter of labels:

```python
ids = prompt_ids + answer_ids + [tok.eos_token_id]

labels_all    = list(ids)
labels_answer = [-100] * len(prompt_ids) + answer_ids + [tok.eos_token_id]
```

The model still reads the prompt in both cases. It is only not graded on
predicting it.

What you get by default depends on the tool:

- TRL's [`SFTTrainer`](https://huggingface.co/docs/trl/sft_trainer) uses the
  answer only when the dataset has separate prompt and completion columns. With
  one text column it uses the full sequence, and the `assistant_only_loss`
  option does not apply. With a `messages` column it uses the full sequence
  unless you set `assistant_only_loss=True`, which needs a chat template with
  {% raw %}`{% generation %}`{% endraw %} markers.
- The Transformers
  [`DataCollatorForLanguageModeling`](https://huggingface.co/docs/transformers/main_classes/data_collator)
  with `mlm=False` copies the inputs to the labels and masks only padding.
- `llama-finetune` from llama.cpp, which we used in
  [an earlier post]({% post_url AI/2026-12-07-fine-tuning-smollm2-invoice-extraction-vs-schema-only-measured %}),
  has no mask: its
  [labels](https://github.com/ggml-org/llama.cpp/blob/master/common/common.cpp)
  are the same text, one token later.

That earlier post named answer-only loss as something we had not tested. This
is that test.

## The setup

- **Data:** 400 synthetic invoice e-mails from 20 suppliers. The answer is a
  JSON object with six fields: vendor, invoice number, total, currency, due
  date and PO number. Answers are 42% of the tokens.
- **Training:** all weights of SmolLM2-135M-Instruct, 3 epochs, batches of 8,
  AdamW, a short warm-up and then a linear decay. Three seeds per setting. For
  one seed, both losses see the same examples in the same order.
- **Two test sets of 60 e-mails each:** one from the 20 training suppliers, and
  one from 20 other suppliers who also word their e-mails differently.
- **Score:** an e-mail counts only if all six fields are right.

The code is one short training loop in plain PyTorch, so the mask is visible
and nothing depends on a trainer's defaults.

## Which loss won depended on the learning rate

![Line chart of e-mails from new suppliers with all six fields right, of 60, at five learning rates. Loss on every token averages 29, 26, 34, 34 and 3. Loss on the answer only averages 32, 33, 23, 26 and 7. The lines cross between 3e-5 and 1e-4, and single runs scatter widely at 3e-4.](/assets/img/posts/ai/fine-tuning-loss-mask-learning-rate.webp){: width="1600" height="860" }

Average e-mails fully right on new suppliers, of 60, with the three seeds in
brackets:

| Rate | Every token | Answer only |
|---|---|---|
| 1e-5 | 29.0 (29, 29, 29) | 31.7 (32, 32, 31) |
| 3e-5 | 25.7 (21, 25, 31) | **32.7** (31, 34, 33) |
| 1e-4 | **34.0** (36, 34, 32) | 23.0 (18, 27, 24) |
| 3e-4 | **34.0** (40, 37, 25) | 26.3 (16, 32, 31) |
| 1e-3 | 3.3 (0, 8, 2) | 6.7 (3, 12, 5) |

Someone who tests only at 1e-4 concludes that masking the prompt costs 11
e-mails. Someone who tests only at 3e-5 concludes that it gains 7. Both ran a
fair comparison, with three seeds, and both would be wrong about the loss.

At 1e-4 we also tried the middle way, prompt tokens at a tenth of the weight.
It landed in the middle: 30.3 (25, 30, 36).

The mistakes behind the 1e-4 gap are specific. Fifteen of the new e-mails give
the due date as "To be paid by", a phrase that is not in the training data. Over
three seeds the answer-only models returned `null` for 33 of those 45 dates.
The full-loss models did so for 9.

Why the two losses want different rates, we did not test. One plausible part:
when the prompt is masked, the whole update comes from the answer tokens, and
the loss on unseen prompts ended higher in those runs at every rate. That fits a model that
moves further from where it started at the same rate.

## The easy test set could not tell the models apart

![Dot chart of 30 fine-tuned models scored on two test sets. On suppliers seen in training every model gets 55 to 60 of 60 e-mails right, in one tight cluster. On new suppliers the same models spread from 0 to 40.](/assets/img/posts/ai/fine-tuning-loss-mask-two-test-sets.webp){: width="1600" height="900" }

Twelve of the 30 models scored a perfect 60 on suppliers from the training data.
On new suppliers those twelve scored between 0 and 40. The rank correlation
between the two scores was -0.01: the easy set said nothing about which model to
ship.

A model trained at 1e-3 shows how that happens. It answers every familiar e-mail
correctly and gets none of the new ones right.

If you hold out a random tenth of your data, you have built the easy set. Hold
out whole suppliers, customers or templates instead. We wrote more about that in
[how to build an eval set]({% post_url AI/2026-10-27-fine-tuning-data-curation-eval-set-construction %}).

## The token you must not mask

An off-by-one in the mask can drop the end token. We trained one model like that
on purpose, with the loss on the answer but not on the token after it.

It learned the task as well as its answer-only twin: in both, 18 of 60 new
e-mails had the right fields in the first JSON object. But it did not stop there. It
wrote the object again, and sometimes again:

```text
{"vendor": "Fourth Coffee Ltd", "invoice_number": "R-936-91", ...}
{"vendor": "Fourth Coffee Ltd", "invoice_number": "R-936-91", ...}
```

`json.loads` accepted 1 of its 60 answers, and the average answer took 143
tokens instead of 67.

You can hit this without writing a mask. SmolLM2-Instruct uses `<|im_end|>` both
as its end token and as its padding token. The Transformers collator masks
padding by token id, so it masks the end token too. This script prints what
a job really trains on:

![Terminal output of check_labels.py for SmolLM2. Loss on every token trains on 170 of 170 tokens, answer only on 73, and both learn to stop. The answer mask without the end token and the stock DataCollatorForLanguageModeling both report in red: NO, the end token is not in the loss.](/assets/img/posts/ai/fine-tuning-loss-mask-check-labels.webp){: width="1600" height="1026" }

For SmolLM2 the fix is one line before you build the collator, because
the tokenizer already has another special token to pad with:

```python
tok.pad_token = "<|endoftext|>"
```

With `--pad-token "<|endoftext|>"` the script checks that fix: 170 of 170 tokens,
and "learns to stop: yes".
Qwen2.5-0.5B-Instruct has separate tokens for the two jobs and passes as it is.

## A larger model with LoRA

We ran the same data through Qwen2.5-0.5B-Instruct, this time training a LoRA
adapter (rank 16) instead of all the weights. E-mails fully right on new
suppliers, of 60:

| Rate | Every token | Answer only |
|---|---|---|
| 1e-4 | 45.7 (48, 45, 44) | 43.0 (45, 41, 43) |
| 3e-4 | 45.3 (45, 46, 45) | 45.3 (50, 45, 41) |

Here the choice hardly matters. The averages are at most three e-mails apart,
and in none of the six seed-by-seed comparisons is the difference more than
chance would give. All 12 models scored 60 of 60 on suppliers from the training
data, so once more only the new suppliers showed any difference.

The larger model gained far more than either loss did: about 45 instead of 34.
Most of what it still gets wrong is the invoice number, in 12 to 14 e-mails out
of 60 on average per setting. Better training data for that field would be the
next thing to try, not the loss.

## What to do with your own fine-tune

1. **Print the labels of one example before you train.** Decode the first and
   the last token in the loss. It takes seconds and finds the end-token fault.
2. **Tune the learning rate for each loss separately.** Three or four rates, a
   factor of three apart, were enough to change our conclusion.
3. **Hold out whole groups**, and choose on that score.
4. **Run more than one seed.** At 3e-4 one setting gave 40, 37 and 25.

These steps matter more when nobody is watching. An agent that tunes a model in
a loop keeps whatever scored better, so with the easy test set it would be
choosing at random. That is the trap we measured for speedups in
[how many runs before a loop believes a speedup]({% post_url AI/2026-12-25-ai-native-sdlc-benchmark-noise-rsi-loop-measured %}),
and the self-improvement loop in [Hive](https://hivefleet.dev), our open-source
harness for coding agents, asks a gain to reproduce in a second measurement
before it keeps the change.

## Limits

- The task is one kind of synthetic extraction, with short prompts and answers
  that mostly copy from the prompt. Long chats or free text may behave
  differently.
- We picked the best learning rate on the same 60 e-mails we report, so the
  best scores are a little flattering for both losses. A real project needs a
  third set for that choice.
- Three seeds show that the order flips. They do not settle a difference of one
  or two e-mails.
- The Qwen models differ from the small ones in size and in training method, so
  we cannot say which of the two made the choice matter less. They ran at two
  learning rates only.
- The prompt weight of 0.1 ran at one learning rate, and the model without the
  end token ran once.
- We read TRL's defaults in its documentation and did not run TRL.

A larger study by
[Huerta-Enochian and Ko](https://arxiv.org/abs/2401.13586) varied the weight of
the prompt instead of the learning rate. For data with short answers, small
weights between 0.01 and 0.5 did best on multiple-choice and short-answer
benchmarks, and weights near 1 did best on long answers. They used one seed.

## Run it yourself

The scripts are in
[`scripts/finetune-loss-mask`](https://github.com/lamplitlabs/blog/tree/main/scripts/finetune-loss-mask):
`train.py`, `check_labels.py` and the full sweep. The scores of every run are in
[`finetune-loss-mask.json`](https://github.com/lamplitlabs/blog/blob/main/scripts/data/finetune-loss-mask.json).
With [uv](https://docs.astral.sh/uv/) installed, one comparison is:

```bash
uv run --no-project --python 3.13 --with torch --with transformers python \
  scripts/finetune-loss-mask/train.py --model HuggingFaceTB/SmolLM2-135M-Instruct \
  --tag smol --loss all,answer --lr 3e-5 --seeds 1 --out raw.jsonl
```

On a busy M2 Pro with 16 GB, training took between 3 and 10 minutes per
SmolLM2 model and 7 to 13 per Qwen model, plus scoring. We used PyTorch 2.14.0 and Transformers 4.57.6.

## Sources

- PyTorch: [`CrossEntropyLoss`](https://docs.pytorch.org/docs/stable/generated/torch.nn.CrossEntropyLoss.html),
  for `ignore_index=-100`.
- Hugging Face: [TRL `SFTTrainer`](https://huggingface.co/docs/trl/sft_trainer) and the
  [Transformers data collators](https://huggingface.co/docs/transformers/main_classes/data_collator).
- Huerta-Enochian and Ko, 2024:
  [Instruction Fine-Tuning: Does Prompt Loss Matter?](https://arxiv.org/abs/2401.13586)
- Model cards: [SmolLM2-135M-Instruct](https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct) and
  [Qwen2.5-0.5B-Instruct](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct).
