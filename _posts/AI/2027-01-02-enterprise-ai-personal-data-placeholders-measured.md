---
layout: post
title: "Enterprise AI: Hide Names From the Model, Then Put Them Back"
date: 2027-01-02 06:00:00 +0100
categories: ai
tags: [ai, enterprise-ai, llm, python, privacy, benchmark, llama.cpp]
author: manishtiwari25
description: "Swap names and phone numbers for stand-ins before a model call, then restore them in a streamed answer. We tested the ways to do it on 150 tickets."
image:
  path: /assets/img/headers/ai/enterprise-ai-personal-data-placeholders-measured.webp
  alt: "Header graphic titled Hide the names, then put them back. Bars count fully right replies out of 150 from Qwen3 4B: real names 148, numbered tag 150, random id in a tag 134, random id 115, fake name with only the full name mapped 0, fake name with parts mapped 149, type only 0"
---

A support ticket holds a name, a phone number and a mail address. The model that
drafts the reply rarely needs the real ones. So you can send stand-ins, and put the
real values back when the answer arrives:

```text
you send:       <PERSON_1> (<PHONE_1>) says <PERSON_2> has the parcel.
model answers:  Hi <PERSON_1>, we will ask <PERSON_2>.
user reads:     Hi Anna Keller, we will ask Jonas Weber.
```

Two things can go wrong: the swap back can miss, or the model can mix the stand-ins
up. We tested both on 150 invented delivery tickets and two small local models.

- **Use numbered tags** such as `<PERSON_1>`, give the customer number 1, and tell
  the model to copy tags exactly. The 4B model got all 150 replies right.
- **Buffer the stream.** Replacing inside each piece failed in every answer that
  contained a stand-in.
- **Be careful with fake names.** They read well, but a question about the hidden
  value gets a confident wrong answer.

## The stream cuts your tag in pieces

A streamed answer arrives a few characters at a time. A tag such as `<PERSON_1>` is
several pieces long, so code that looks at one piece never sees a whole tag.

![One answer arriving in ten pieces. Replacing inside each piece leaves both PERSON tags in the text, while holding back a possible tag shows Anna Keller and Jonas Weber](/assets/img/posts/ai/enterprise-ai-personal-data-placeholders-measured-stream.webp){: width="1500" height="660" }

Waiting for the whole answer would fix it, but then the user stares at an empty box.
Instead, hold back only the text that could still become a tag. We replayed 1,950
recorded replies, piece by piece as the models sent them. Of these, 1,866 contained a
stand-in:

| Method | Wrong replies |
| --- | ---: |
| Replace inside each piece | 1,866 |
| Hold back a possible tag | 0 |

The buffer never held more than 20 characters. It took about 7 to 14 microseconds
per piece on a busy M2 Pro.

## Try it

[`pii_swap.py`](https://github.com/lamplitlabs/blog/blob/main/scripts/pii-placeholders/pii_swap.py)
is 77 lines of Python with no dependencies. Save it next to this file:

```python
from pii_swap import Swap

swap = Swap({"PERSON": ["Anna Keller", "Jonas Weber"],
             "PHONE": ["+44 20 7946 0123"]})
print(swap.hide("Anna Keller (+44 20 7946 0123) says Jonas Weber has the parcel."))

stream = swap.stream()
for piece in ["Hi <", "PERSON", "_", "1", ">, we will ask <", "PERSON", "_", "2", ">."]:
    print(stream.feed(piece), end="", flush=True)
print(stream.close())
```

```text
<PERSON_1> (<PHONE_1>) says <PERSON_2> has the parcel.
Hi Anna Keller, we will ask Jonas Weber.
```

Make one `Swap` per request and keep it in your own process. It holds the real values.

Two details are easy to miss:

- **A sender can type a tag.** If a ticket already contains `<PERSON_2>`, the code
  skips that number. Otherwise the sender's text would be filled with somebody's name.
- **JSON needs care.** A name like `Maya "May" Ortiz` breaks the document if you
  replace inside the raw JSON. Parse first, then call `swap.restore_json(data)`.

## Which stand-in should you use?

Each ticket names three people: the customer, the neighbour who has the parcel, and
a support agent. We asked for a short reply that greets the customer, names the
neighbour and gives the customer's phone number. A reply counts only if all three are
right and no stand-in is left over. We also asked for five fields as JSON.

Results for Qwen3 4B:

| Stand-in | Replies right | JSON right | Prompt tokens |
| --- | ---: | ---: | ---: |
| Real names | 148 | 150 | 166 |
| `<PERSON_1>` | 150 | 150 | 181 |
| `<PERSON_1>`, not told | 144 | 150 | 157 |
| `<PERSON_7daa494addf1>` | 134 | 144 | 239 |
| `PERSON_7daa494addf1` | 115 | 147 | 229 |
| Fake, full name only | 0 | 150 | 167 |
| Fake, parts too | 149 | 150 | 167 |
| `<PERSON>` | 0 | 0 | 169 |

"Not told" means we left out this line of the prompt: "Names and contact details are
replaced by tokens such as `<PERSON_1>`. Copy a token exactly when you need it."
Without it, the model sometimes made up a neighbour called Sarah and the phone number
555-1234.

**Type only** cannot work here. Three people become the same `<PERSON>`, and nothing
tells them apart afterwards.

**Random ids** are long and look alike. In 32 of the 35 wrong replies with a plain
random id, the model named the support agent as the neighbour:

![The model read one random id for the support agent and another for the neighbour, then wrote the support agent's id as the neighbour. It is a valid id, so it is filled in without an error](/assets/img/posts/ai/enterprise-ai-personal-data-placeholders-measured-mix-up.webp){: width="1500" height="620" }

No check on the tag itself can catch this, because the tag is real. If the name
matters, let your code fill it in from the order record instead.

**Fake names** failed for a simple reason. We mapped "Clara Brandt" to the customer,
and the model wrote "Hi Clara". Map first and last names too, and 149 replies are
right. But then every real "Clara" in an answer is replaced as well.

### The number 1 helps

In this test `<PERSON_1>` was always the customer. That is a hint the random ids do not
give. On the smaller model we also numbered people in the order they appear, which
made the customer number 3. Right replies fell from 83 to 52.

We did not run that version on the 4B model, so part of the lead of numbered tags
there may come from the numbering. If your code knows who the customer is, use it.

## When the model needs the hidden value

Some questions are about the value itself. We asked which country code the phone
number starts with, and allowed the answer UNKNOWN.

![Answers about the country code from Qwen3 4B on 150 tickets. Real number: 150 right. Numbered tag: 150 unknown. Tag without a note: 23 right, 76 unknown, 51 wrong. Random id in a tag: 24 right, 81 unknown, 45 wrong. Random id: 5 right, 128 unknown, 17 wrong. Fake number: 150 wrong](/assets/img/posts/ai/enterprise-ai-personal-data-placeholders-measured-unknown.webp){: width="1500" height="590" }

With a numbered tag and the note, the model said UNKNOWN every time. With a fake
number it answered 33, the code of the fake, every time. Nothing in that answer shows
that it is wrong.

So work out such facts in your own code before the swap, and send them as plain text:
`<PHONE_1> (country code +44)`.

## A smaller model mixes people up anyway

Qwen2.5 1.5B got only 54 of 150 replies right with the real names. It often greeted
the neighbour or the agent. Numbered tags gave 83, and fake names with parts gave 78.

It was also worse at copying tags into JSON: 106 right, against 147 with real names
and 150 with fake ones. Test your own model before you choose.

## What this does not do

- **It does not find personal data.** You pass in the values you know, for example
  from the customer record. "Ms Keller" or "anna keller" stays in the text unless you
  add it. [Presidio](https://presidio.dataprivacystack.org/) can detect names, and its
  own page says there is no guarantee that it finds everything.
- **It does not make the data anonymous.** You can still reverse the swap, and the rest
  of the ticket may point to a person. Under
  [Recital 26 of the GDPR](https://gdpr-info.eu/recitals/no-26/), pseudonymised data
  that can be linked back with additional information is still personal data.
- **The test is small.** The tickets are invented, English and built from a few sentence
  patterns. Both models are small, compressed to 4 bits and ran at temperature 0. Large
  hosted models may do better.
- **We changed the test along the way.** After a full run on the small model and a short
  one on the 4B model, we reworded the reply prompt, because it did not say whose number
  to give, and ran everything again. We added the random id in a tag and the numbering by
  order later, to explain what we saw.

If you already run a gateway, look there first.
[LiteLLM](https://docs.litellm.ai/docs/proxy/guardrails/pii_masking_v2) can mask with
Presidio and restore the answer with `output_parse_pii`. Its documentation shows
`[PERSON]`, while the [source we read](https://github.com/BerriAI/litellm/blob/7b6f0cff32b67f23665f0afb536bed5df593f505/litellm/proxy/guardrails/guardrail_hooks/presidio.py)
numbers the tags. We did not run it.

The same goes for automation. If agents work on your tickets, for example in
[Hive](https://hivefleet.dev), our open-source automation tool, swap the values before
the ticket text becomes a task.

## Run the test yourself

The [scripts](https://github.com/lamplitlabs/blog/tree/main/scripts/pii-placeholders)
and [every recorded answer](https://github.com/lamplitlabs/blog/tree/main/scripts/data/pii-placeholders)
are in the blog's repository. This needs no model:

```sh
git clone --depth 1 https://github.com/lamplitlabs/blog
cd blog/scripts/pii-placeholders
python3 test_pii_swap.py
python3 demo.py
python3 score.py ../data/pii-placeholders/*.gz --out /tmp/results.json
```

The README lists the model files with their hashes, and the commands for a new run
with `llama-server`.

## Sources

- GDPR: [Article 4(5)](https://gdpr-info.eu/art-4-gdpr/), which defines pseudonymisation,
  and [Recital 26](https://gdpr-info.eu/recitals/no-26/).
- Microsoft Presidio: [documentation](https://presidio.dataprivacystack.org/) and its
  [pseudonymization sample](https://github.com/microsoft/presidio/blob/main/docs/samples/python/pseudonymization.ipynb),
  which also numbers the people.
- LiteLLM: [PII masking with Presidio](https://docs.litellm.ai/docs/proxy/guardrails/pii_masking_v2).
- Models: [Qwen3 4B Instruct 2507](https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF)
  and [Qwen2.5 1.5B Instruct](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF),
  run with [llama.cpp](https://github.com/ggml-org/llama.cpp).
