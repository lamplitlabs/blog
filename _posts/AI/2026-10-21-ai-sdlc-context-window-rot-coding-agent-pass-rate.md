---
layout: post
title: "Context-window rot in coding agents: a hypothesis, and how to measure it"
description: "Do coding agents fail more often as one thread grows? A hypothesis with illustrative charts, and a test plan: what to log, the control arm and the buckets."
date: 2026-10-21 08:05:00 +0000
last_modified_at: 2026-12-29 19:00:00 +0000
categories: [ai]
tags: [ai-sdlc, coding-agents, llm, evaluation, context-window]
image:
  path: /assets/img/headers/ai/ai-sdlc-context-window-rot-coding-agent-pass-rate.webp
  alt: "Diagram of a test design, marked illustrative, not measured. Arm A is one growing thread: seven earlier steps, the test and files, then the patch. Arm B is a fresh session: the same test and files, then the patch."
---

> **Correction, 29 December 2026.** The figures in this post were illustrative, not measured. Earlier text wrongly presented them as results from our own logs. We have no data behind them: not the pass rates, not the task count, and not the gains we said a harness change brought. Please do not quote them. The post now states the idea as a hypothesis and explains how you could test it. Both charts are redrawn without percentages and marked as illustrative.

"Context-window rot" is the idea that a coding agent gets worse as its thread gets longer, well before the window is full. If it holds for your agent, a bigger window will not fix it, and starting a new session might. This post covers what published research supports, what remains a guess, and how to find out for your own agent and repository.

## The hypothesis

Take one task: a failing test, a repository, and an agent told to make the test pass. Give it to the agent in two ways:

- **One growing thread.** The agent has already explored, run tools, pasted CI output and re-read files. The task comes on top of all that.
- **A fresh session.** The agent gets only the task: the failing test and the files it needs.

The hypothesis is that pass@1, the share of tasks whose first patch passes the test, falls as the thread grows, while the fresh session stays level. The fresh session never sees the earlier work, so it is the baseline at every thread size.

![Sketch marked illustrative, not measured: as one growing thread goes from 8K to 192K tokens, its line falls steadily while the line for a fresh session on the same task stays level](/assets/img/posts/ai/context-window-rot-pass-rate.webp){: width="1200" height="800" }
_Illustrative, not measured. We drew these lines to show the shape the hypothesis predicts._

## What published research shows

Three public studies point in this direction. None of them tests your agent on your code.

- [NoLiMa](https://arxiv.org/abs/2502.05167) tested 13 models on finding a fact that shares few words with the question. At 32K tokens, 11 of them fell below half of their short-context score.
- [LongCodeBench](https://arxiv.org/abs/2505.07897) tests code comprehension and bug fixing with long contexts. Its authors call long context "a weakness for all models".
- [Chroma's context rot report](https://www.trychroma.com/research/context-rot) compared short prompts holding only the relevant parts with full prompts of about 113K tokens. All the models tested did better on the short ones.

These studies mostly put a long input in front of a model. An agent thread is different: the agent wrote much of it, including its own mistakes. Whether that makes things better or worse is what you would be measuring.

## A second guess: content matters as well as length

Two threads of the same length can hold very different things. The second hypothesis is that filler unrelated to the task does more harm than relevant files do.

![Sketch marked illustrative, not measured: at one fixed context size, the bar for relevant files only is the tallest, followed by raw CI logs, old tool calls and, lowest, unrelated files](/assets/img/posts/ai/context-window-rot-what-fills-window.webp){: width="1200" height="800" }
_Illustrative, not measured. The order of the bars is a guess too, and your test may reverse it._

Each filler suggests a failure you can look for when you read the patches:

- **Raw CI logs:** the agent reacts to a noisy message instead of the assertion that failed.
- **Old tool calls:** the agent treats an earlier dead end as a fact.
- **Unrelated files:** the agent edits a plausible file it happened to see.

## How to measure it

### 1. Log one record per attempt

Write the record when the agent produces its diff, before the test runs. Add the result afterwards. These fields are enough:

| Field | Why you need it |
| --- | --- |
| Task ID and repository commit | Compares the same task across arms |
| Arm and repeat number | Tells the growing thread from the fresh session |
| Model, version and settings | A model update in mid-test spoils the comparison |
| Tokens in the window at patch time | The variable you are testing |
| Tokens by source: task, files, CI logs, tool calls | Needed for the second hypothesis |
| Whether the harness compacted the thread | A compacted thread is no longer the thread you built |
| Files changed | Shows edits to the wrong file |
| First patch passed: yes or no | The outcome |

Use the token count the model API reports for that call. The total for the whole session is a different number, because each call sends the conversation again.

### 2. Run a control arm

Run every task in both arms, with the same model, settings and repository commit. Decide the context size yourself: fill the thread to the target with earlier work, then give it the task.

Do not simply sort your existing logs by context size. Hard tasks take more steps, so they end up with longer threads and also fail more often. That alone would draw a falling line, even if length did no harm.

To test content separately from length, add arms with the same number of tokens but different filler.

### 3. Fix the buckets before you start

Choose the sizes in advance, for example 8K, 32K, 64K, 128K and 192K tokens, within what your model allows. Choosing them after seeing the results makes it easy to find a cliff that is not there.

Then check that you have enough tasks. With 50 tasks in a bucket and 40 passes, the 95% interval (Wilson) runs from about 67% to 89%, so small differences mean little. To detect a fall from 80% to 60% with 80% power at the usual 5% level, a simple two-group comparison needs about 82 attempts per arm in each bucket. A fall from 80% to 70% needs about 294. Running the same tasks in both arms can lower those numbers if you analyse the results as pairs.

Repeats of one task are not independent tasks. Count them together, or a few easy tasks will decide the result.

### 4. Decide what would prove you wrong

Write this down before the first run:

- **Both arms fall together:** the fresh arm holds no earlier work, so thread length is not the cause. Check whether the larger buckets got harder tasks.
- **Both arms stay level:** you found no rot at these sizes. Keep your long threads.
- **Only some fillers hurt:** clean up what enters the window before you limit its length.

## What to try if you find it

These are suggestions to test, not results. Try one at a time against your own baseline.

1. **Restart instead of continuing.** Past a size you choose, start a fresh session with the failing test, the relevant files and a short summary of what was tried. The risk is that the summary leaves out something the agent needed.
2. **Shorten CI output before the agent sees it again.** Keep the failing assertion and the lines around it, and leave the full log in a file the agent can open.
3. **Check which files the patch touches.** Our [merge gates post]({% post_url AI/2026-10-12-ai-sdlc-gating-ai-coding-agent-pull-requests-before-merge %}) describes a scope check that fails a pull request when it changes files outside the task's allow-list. The same check can run earlier, as soon as the agent proposes a patch.

There is a separate reason to watch thread length: cost. In a [measured month of our own agent fleet]({% post_url AI/2026-12-10-ai-native-sdlc-agent-fleet-token-ledger-measured %}), the median tokens per call rose from 33k in `improve` runs of under 20 calls to 88k in runs of 100 to 199 calls. That post measures tokens, not pass rates, so it neither supports nor weakens the hypothesis here.

## Related

- [How we evaluate and gate coding-agent pull requests before merge]({% post_url AI/2026-10-12-ai-sdlc-gating-ai-coding-agent-pull-requests-before-merge %}): five gates, including the scope check
- [Running an LLM eval harness as a CI quality gate in .NET]({% post_url AI/2026-10-19-ai-sdlc-llm-eval-harness-ci-gates-dotnet %}): comparing a run with a stored baseline
- [Reviewing AI-generated code: seven defect classes and a checklist]({% post_url AI/2026-10-19-ai-sdlc-reviewing-ai-generated-code-defect-classes-checklist %}): what to look for when you read the patches
- [Model context window chart]({% post_url AI/2026-10-12-model-context-window-chart-how-much-fits-before-you-start-trimming %}): window sizes by model
