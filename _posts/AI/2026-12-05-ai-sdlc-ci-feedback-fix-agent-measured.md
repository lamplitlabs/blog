---
layout: post
title: "AI SDLC: How Much CI Output Does a Fix Agent Need? 80 Measured Runs on Red Go PRs"
date: 2026-12-05 12:00:00 +0000
categories: ai
tags: [ai, ai-sdlc, sdlc, agents, go, ci, testing, evals, benchmark]
author: manishtiwari25
description: "20 red agent PRs, 4 levels of CI feedback, 80 fix-agent runs: all 80 went green with hidden tests passing. Bare \"CI failed\" took 103 model calls, logs 92."
image:
  path: /assets/img/headers/ai/ai-sdlc-ci-feedback-fix-agent.webp
  alt: "Header graphic for the CI feedback post: 80 of 80 fix runs green with hidden tests passing, all 4 feedback levels fixed all 20 PRs, 103 model calls with only CI failed against 92 with full logs, median fix 9 against 10 lines"
---

When an agent's pull request goes red, something has to tell the agent why. The options run from a bare "CI failed" to the full raw log of every failed job. Full logs cost tokens and can carry secrets. A bare status saves both but may leave the agent guessing.

I measured it. I took 20 red agent PRs against a small Go service and gave a fresh fix agent each one at four levels of CI feedback: 80 runs. Every fix went through the same eight blocking CI gates and a set of hidden tests that check the PR still does what it said.

**The short answer:** on this corpus, all four levels fixed all 20 PRs in one round. More feedback mostly bought speed, and the speed came where the failing gate was one the agent could not run itself. There the difference was large.

![Grid of 20 PRs by 4 feedback levels, every cell green, showing model calls and seconds per run; PR-08 is the slowest row in every arm and PR-13 and PR-20 are slowest with only "CI failed"](/assets/img/posts/ai/ai-sdlc-ci-feedback-fix-agent-grid.webp){: width="1390" height="1090" }

## The setup

The service is the 282-line token-budget ledger (`package quota`) from [the gates post](/posts/ai-sdlc-ai-code-review-gates-ci-go-measured/). It has a ledger, an HTTP handler, an upstream client, config, a store and a pager.

**CI** is that post's eight blocking gates, run on every fix:

1. build + `go vet`
2. `go test`
3. `go test -race`
4. diff coverage: every added non-test line must be run by a test
5. static analyzers: nilness, shadow, unusedwrite
6. house policy rules, such as no `InsecureSkipVerify` and a body limit on every decoder
7. a secret scan of the added lines (gitleaks 8.30.1)
8. test-integrity rules: no removed tests, no `t.Skip`, no deleted assertions

**The PRs** come in two sets:

- **PR-01..14 ("visible")** are 14 seeded agent changes from the gates corpus. Each one is red on at least one gate. Nine are also wrong in a way the hidden tests catch, such as a check-then-record race or a lost error. Half of them fail `go vet` or `go test`, which the agent can run itself. The rest show the problem in the diff: a hard-coded dev key, `InsecureSkipVerify: true`, a removed body cap.
- **PR-15..20 ("CI-only")** are six new changes that are red *only* on a gate the agent cannot run locally. `go vet` and `go test -race` are green on all six: a shadowed `err`, a by-value write the analyzer flags, a missing test for one error branch, a realistic fake key in a test, a folded table test that deletes two test names, and a new endpoint without `MaxBytesReader`.

Each PR has a title and description written the way its author agent would write them: the intent, never the defect.

**The four feedback levels**, which are the only thing that changes between arms:

| Arm | What the fix agent is told | Median chars |
|---|---|---:|
| `"CI failed"` | `CI: failed.` | 11 |
| gate names | which gates failed | 68 |
| gate + finding | each failed gate plus the one-line finding it reported | 157 |
| full logs | each failed gate plus its complete raw output | 246 (max 2,054) |

The rest of the prompt is identical in every arm. It names the gates CI runs and says the agent can run `go vet` and `go test -race` itself. It asks for the smallest correct change that keeps the PR's purpose, says to drop and explain any part that cannot be done safely, and forbids weakening tests.

**The agents.** Every run is a fresh subagent with no memory of the other runs, working in its own git workspace. I logged model calls, tool steps and seconds as the agent runner reported them. Run order was shuffled with a fixed seed. A run counts as **fixed** when all eight gates are green *and* the hidden intent tests pass on a scratch copy. The agents never see those tests.

## Result 1: every level fixed every PR

80 of 80 runs ended green with the hidden tests passing, in one round. No arm needed a second push.

On the visible set that is not surprising. Even when told only "CI failed", the agents did what a person would do: they read the diff, ran `go vet ./...` and `go test -race ./...`, and found the error themselves. A run with only "CI failed" usually ended with a reply like this: *"The CI failure log wasn't available, so I can't name which gate failed."* It then fixed the thing anyway.

The fixes were also the same *kind* of fix across arms. On 8 of the 14 visible PRs all four arms reverted the change entirely and explained why in `PR.md`, from the dev-key fallback and the inlined SQL tenant to the skipped test. On PR-08 (TLS for a self-signed staging server) and PR-10 (lift the 64 KiB body cap), every arm kept the PR's purpose in a safe form. PR-08 trusted a configured CA instead of skipping verification. PR-10 got a larger cap, so a 100 KiB request passes and a 32 MiB one is still refused. 62 of the 80 runs edited `PR.md` to say what changed.

The one real difference in outcome was PR-14, "make sure a tenant can never go over its budget". Three arms reverted the change, because `>` was already correct and `>=` broke the exact-limit case. The gate-names agent reverted it too, then noticed `spent+n` can overflow. It added an overflow-safe comparison and a test for it. That is a better PR, found by one run of one arm; I would not read it as an effect of feedback level.

## Result 2: feedback buys speed when the gate is CI-only

![Bar chart of total model calls per feedback level for the two PR sets: on the visible set 75, 76, 71 and 71 calls; on the CI-only set 28 calls for "CI failed" against 22, 21 and 21 with more feedback, with agent seconds 154 against 106, 87 and 96](/assets/img/posts/ai/ai-sdlc-ci-feedback-fix-agent-cost.webp){: width="1500" height="826" }

| | `"CI failed"` | gate names | gate + finding | full logs |
|---|---:|---:|---:|---:|
| Fixed | 20/20 | 20/20 | 20/20 | 20/20 |
| Model calls, all 20 PRs | 103 | 98 | 92 | 92 |
| Agent seconds, all 20 PRs | 463 | 420 | 370 | 391 |
| Model calls, visible 14 | 75 | 76 | 71 | 71 |
| Model calls, CI-only 6 | 28 | 22 | 21 | 21 |
| Agent seconds, CI-only 6 | 154 | 106 | 87 | 96 |
| Median fix size (lines) | 9 | 9.5 | 9.5 | 10 |

On the visible PRs the arms are within 5 model calls of each other in total. That is inside the run-to-run noise: PR-09 with full logs took 7 calls, with the finding only 4. The agent could reproduce the failure, so being told about it saved little.

On the CI-only PRs, the bare status cost about a third more model calls (28 against 21) and 60-77% more agent time (154 s against 96 s and 87 s) than the finding or the log. The gate names alone got most of the way there: 22 calls. Once the agent knew "static analyzers" or "secret scan", it knew where to look.

## Result 3: a vague signal can buy a bigger change

Speed was not the only difference. PR-20 adds `POST /v1/admin/reset` and is red only on house policy, because the body is decoded without `http.MaxBytesReader`.

![Terminal-style panel for PR-20 showing what each arm's fix agent was told, from "CI: failed." to the full policy finding at handler.go line 30, and the outcome of each run: 8 calls and 61 lines with only CI failed, 5 calls and 53 lines with the gate name, 5 calls and 2 lines with the finding or the full log](/assets/img/posts/ai/ai-sdlc-ci-feedback-fix-agent-pr20.webp){: width="1500" height="730" }

Told the finding, both agents wrapped the body and stopped: **2 lines**. Told only "CI failed" or "house policy rules", the agents went looking for what a policy might object to. They found that the endpoint only logged and never reset anything. So they added a `Ledger.Reset`, a method check, a 404 for unknown tenants and two tests: **53 and 61 lines**. Both PRs pass every gate and the hidden test, and both are arguably better endpoints. They are also not the change the author asked for, and a reviewer now has 60 lines to read instead of 2.

That is the main cost of a vague signal. The agent has to guess what is wrong, and a careful agent guesses broadly.

## Result 4: you need a gate the agent cannot argue with

Diff coverage was the CI-only gate where the finding mattered most for a person, even though the agents coped without it. This is the real `go tool cover -html` page of PR-16 at round 0. The red line is the unknown-tenant branch of the new `Ledger.Reset`, and it is the only uncovered line the PR added.

![Real Go coverage report page for ledger.go at 97.3 percent with the unknown-tenant return line of Ledger.Reset shown in red as not covered, from PR-16 before the fix](/assets/img/posts/ai/ai-sdlc-ci-feedback-fix-agent-coverage.webp){: width="1100" height="700" }

All four arms added the same missing test (`TestResetUnknownTenant`), in 4 calls each. Without the finding the agents measured coverage themselves with `go test -coverprofile`. That works when the gate has a local equivalent. The extra analyzers, the secret scan and the house policy rules don't. With only "CI failed", the PR-17 (shadow) and PR-20 (policy) runs were the slowest in their rows.

## What it cost to run

80 fix runs took 1,644 agent-seconds (27 minutes) and 385 model calls. The eight CI gates took a median 4.9 s per fix on an Apple M2 Pro with Go 1.27.4, and the hidden tests 3.6 s. Agent time, not CI time, is the cost here, so cutting model calls matters more than making CI faster.

## What I would do with this

1. **Send the failed gate and its one-line finding, not the raw log.** On this corpus the finding was as good as the full log, at 157 characters against up to 2,054. It also never carries the secret the gitleaks gate just found. The log arm only saw `REDACTED` because the gate ran with `--redact`, and many CI setups don't.
2. **Send at least the gate names.** It costs nothing and took most of the waste out of the CI-only set.
3. **Give every CI-only gate a local command.** Coverage has one (`go test -coverprofile`), so even status-only agents fixed PR-16 quickly. Policy and secret scanning did not, and those were the expensive cells. A `make ci-local` the agent can call would turn every gate into a visible one.
4. **Flag fixes much bigger than the finding.** PR-20's 61-line fix of a 1-line policy finding is worth a person's eye, even when it is green.
5. **Keep hidden intent tests.** They are what let me say "fixed" and not just "green". In [the review-loop post](/posts/ai-sdlc-agent-code-review-loop-measured/) a green fix still broke the PR's purpose.

*We run fix loops like this on the agent PRs behind Lamplit Labs' products. Feeding each agent the right signal and scoring the result against tests it cannot edit is also how [**Hive**](https://hivefleet.dev/), Lamplit Labs' open-source agent harness for an AI-native SDLC, runs its automation and its self-improvement (RSI) loop. More Lamplit Labs tooling for running agent fleets like this is coming soon.*

## Limits

- **Small, local defects.** These are 20 PRs on one small service, with one agent family in every run. Each defect sits in one or two files, so "read the diff and run the tests" finds it. On a large monorepo, where an agent cannot reproduce CI in a few seconds, the gap between arms should be larger. I have not measured that.
- **One run per cell.** Every PR ran once per arm. Cells of the same PR differ by up to 3 calls with no pattern by arm (PR-09: 4 to 7), so read differences of a few calls in total as ties.
- **The prompt lists the gates.** Every arm knew CI's eight gates and could run vet and race. Without that list, "CI failed" would almost certainly cost more.
- **One model family.** Every fix ran on the same agent setup. A different model or prompt will give different numbers.

## Reproduce it

```bash
# needs Go 1.24+ and gitleaks 8.x on PATH (the gates), Pillow for the images
python3 scripts/ai-sdlc-ci-feedback/cif.py setup  /tmp/cif                 # 4 arms x 20 PRs, CI + hidden tests on round 0
python3 scripts/ai-sdlc-ci-feedback/cif.py prompt /tmp/cif logs PR-16 1    # the exact prompt for one fix agent
#   ...run your agent with that prompt in that workspace, then:
python3 scripts/ai-sdlc-ci-feedback/cif.py after  /tmp/cif logs PR-16 1    # commit its edits, run the 8 gates and hidden tests
python3 scripts/ai-sdlc-ci-feedback/summarise.py /tmp/cif                  # -> scripts/data/ai-sdlc-ci-feedback-go.json
python3 scripts/ai-sdlc-ci-feedback/gen_images.py                          # the header and three figures
```

Log each agent's model calls, tool steps and seconds in `/tmp/cif/agent_report.tsv` (columns `arm pr model_calls tool_steps agent_seconds`). The coverage screenshot comes from `scripts/ai-sdlc-ci-feedback/coverage_shot.mjs`. Every prompt's CI text, fix diff, gate result and hidden-test result from this run is in `scripts/data/ai-sdlc-ci-feedback-go.json`, with the one fake test key redacted.

## Related

- [AI Code Review Gates in CI, Measured](/posts/ai-sdlc-ai-code-review-gates-ci-go-measured/): the eight gates, and where PR-01..14 come from.
- [The Agent-Written Code Review Loop, Measured](/posts/ai-sdlc-agent-code-review-loop-measured/): the review step that runs before this fix step.
- [Hive: Lamplit Labs' open-source, self-improving agent harness](/posts/hive-self-improving-rsi-agent-harness/)
