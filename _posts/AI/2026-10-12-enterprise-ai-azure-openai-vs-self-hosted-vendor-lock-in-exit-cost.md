---
layout: post
title: "Enterprise AI: Vendor Lock-In and Exit Cost - Azure OpenAI Managed Endpoints vs a Self-Hosted Open-Weights Model"
date: 2026-10-12 01:00:00 +0200
categories: ai enterprise-ai
tags: ai azure openai enterprise enterprise-ai architecture cost self-hosted vllm llama risk finops
author: manishtiwari25
description: "What it actually costs to leave: a lock-in audit and a priced exit plan for one 1.4 B token a month workload on Azure OpenAI vs self-hosted Llama 3.1 70B."
image:
  path: /assets/img/headers/ai/enterprise-ai-azure-openai-vs-self-hosted-vendor-lock-in-exit-cost.webp
  alt: "Horizontal bar chart of three-year run cost plus one-time exit cost before mitigation, in thousands of dollars: Azure OpenAI gpt-4o-mini pay-as-you-go 39k run plus 105k exit, Azure OpenAI gpt-4o on 50 PTU with one-year reservations at list price 398k plus 186k, self-hosted Llama 3.1 70B on a reserved A100 VM 122k plus 64k, self-hosted three-node HA cluster 366k plus 108k"
---

![Bar chart of 3-year run cost plus exit cost before mitigation: Azure OpenAI gpt-4o-mini $39k + $105k, gpt-4o 50 PTU at list price $398k + $186k, self-hosted reserved A100 $122k + $64k, self-hosted 3-node HA $366k + $108k](/assets/img/headers/ai/enterprise-ai-azure-openai-vs-self-hosted-vendor-lock-in-exit-cost.webp){: width="1200" height="630" }

Every architecture review of a managed LLM endpoint eventually reaches the sentence *"but what if we need to leave?"*. It is usually said by the person arguing for self-hosting, and it is usually answered with a shrug, because nobody has priced the exit. The previous post in this series priced the [run cost of self-hosted Llama 3.1 70B against Azure OpenAI]({% post_url AI/2026-10-10-enterprise-ai-self-hosted-llm-vs-azure-openai-cost-latency %}) and the managed API won by 3 to 9 times. This post prices the other half of the decision: **what it costs to migrate off each option**, where the lock-in actually lives, and how much of it you can design away for a few weeks of work.

The short version: the lock-in is real but it is **not where people think**. The API shape is the cheapest thing to swap. Prompts, embeddings and reserved commitments are where the money goes, and two of those three bite the self-hosted option just as hard.

## The workload, again

Same back-office document-processing service as the last two posts: about 2.6 M requests and 1.4 B tokens a month, p95 target under 3 s, a 400-item golden set as the quality bar, a retrieval index of 2.1 M chunks. Four candidate platforms, priced per month (A, C and D from the previous post, B from Azure's public list price) and here extended to a three-year horizon:

| Option | Monthly run cost | 3-year run cost |
|---|---|---|
| A. Azure OpenAI `gpt-4o-mini`, pay-as-you-go, behind APIM | $1,092 | $39,312 |
| B. Azure OpenAI `gpt-4o`, 50 PTU, reserved 1-year | $11,050 | $397,800 |
| C. Self-hosted Llama 3.1 70B, 1x NC48ads A100 reserved 1-year | $3,387 | $121,932 |
| D. Self-hosted, 3-node HA cluster, reserved | $10,161 | $365,796 |

**You can check option B's price.** On 30 December 2026 the [Azure Retail Prices API](https://prices.azure.com/api/retail/prices?api-version=2023-01-01-preview&$filter=armRegionName%20eq%20%27eastus2%27%20and%20meterName%20eq%20%27Provisioned%20Managed%20Global%20Unit%27%20and%20reservationTerm%20eq%20%271%20Year%27) listed a one-year Global reservation in East US 2 at $2,652 per PTU. (The row's unit says `1/Hour`, but the price is for the whole year.) That is $221 a month, so 50 PTU cost $11,050 a month, and three one-year reservations in a row cost $397,800 if the price does not change. The 50 PTU size is an input of this example, not a sizing result.

*Updated 30 December 2026: option B used to rest on an unsourced price of about $173 per PTU per month. Its run cost, exit cost and the chart now use the list price.*

Run cost tells you nothing about lock-in. For that you need to count the touch points.

## Step 1: Audit the lock-in surface

We went through the service and listed every place where it depends on something the platform owns, then scored each 0 (portable today), 1 (config change), 2 (days of work), 3 (rewrite or re-baseline). Here is the result for the managed option and for the self-hosted option, with the mitigation that brings the score down.

![Table of 11 lock-in touch points scored 0 to 3 for Azure OpenAI and self-hosted vLLM with mitigation per row: API shape 1 vs 0, prompts tuned to one model 3 vs 2, embeddings and vector index 3 vs 3, content filter 2 vs 0, Entra ID auth 2 vs 0, rate limits 1 vs 0, observability 1 vs 1, fine-tuned weights 3 vs 0, PTU or reserved commitments 2 vs 2, GPU quota and drivers 0 vs 2, data residency contract 1 vs 0; totals 19 vs 10 out of 33](/assets/img/posts/ai/enterprise-ai-lock-in-surface-audit-matrix.webp){: width="1200" height="720" }

Three things stood out once it was written down:

1. **The API is a 1.** vLLM, Ollama, TGI and every serious hosted provider expose an OpenAI-compatible `/chat/completions`. Our .NET client needed a base URL, an auth header and the removal of the `api-version` query parameter. Half a day including the tests.
2. **Prompts and embeddings are the 3s on both sides.** The 14 production prompts were tuned against `gpt-4o-mini` over nine months; the first run of the golden set against Llama 3.1 70B with the unchanged prompts scored 0.84, not the 0.90 we got after tuning. The 2.1 M-chunk index uses `text-embedding-3-small` vectors, and **embeddings from one model are meaningless to another**: you re-embed everything or you keep paying the old vendor for queries. This is the single largest exit cost and it is identical in direction if you move from a self-hosted embedder to a managed one.
3. **Self-hosting swaps vendor lock-in for infrastructure lock-in.** GPU quota in a region, a pinned CUDA/driver/vLLM triple that took two weeks to make stable, and a reserved instance you cannot return. Lower total score, not zero.

## Step 2: Price the exit

For each option we wrote the migration plan to the *other* side (A/B to self-hosted, C/D to managed) and costed it with the team's loaded rate of $110 per engineer-hour, real cloud list prices, and the measured volumes. Numbers are one-time USD.

| Exit cost item | A. PAYG managed | B. PTU managed | C. Self-hosted single node | D. Self-hosted HA |
|---|---|---|---|---|
| Client/API adaptation (4 person-days) | $3,520 | $3,520 | $3,520 | $3,520 |
| Prompt re-tuning to 0.90 on golden set (3 engineers x 3 weeks) | $39,600 | $39,600 | $26,400 | $26,400 |
| Re-embed 2.1 M chunks (1.6 B tokens) | $2,100 compute | $2,100 compute | $320 API | $320 API |
| Re-index + dual-read validation (2 weeks) | $8,800 | $8,800 | $8,800 | $8,800 |
| Guardrails / content filter replacement | $13,200 | $13,200 | $0 | $0 |
| Auth and quota re-plumbing in APIM | $4,400 | $4,400 | $2,200 | $2,200 |
| Parallel run, both platforms live (2 months) | $6,774 | $22,100 | $2,184 | $2,184 |
| Unused reserved commitment write-off (mid-term) | $0 | $66,300 | $20,322 | $60,966 |
| New-platform stand-up (GPU quota, IaC, on-call runbook) | $26,400 | $26,400 | $0 | $0 |
| Shrink a 3-node cluster: decommission, data egress | $0 | $0 | $0 | $4,100 |
| **Total exit cost** | **$104,794** | **$186,420** | **$63,746** | **$108,490** |

Option B's two price-based lines are two months ($22,100) and six months ($66,300) of its $11,050 PTU bill.

Reading the table honestly:

- **Leaving the cheap managed option costs about 8 years of its run cost.** That is the number the self-hosting advocate is pointing at, and it is correct. But it is a one-time $105k against a run-cost gap of about $27.5k a year ($82,620 over three years) versus option C. The managed option still wins on three-year total (run + exit) at **$144k vs $186k**, and it wins by more if you never actually leave.
- **Reservations are the exit cost nobody budgets.** About a third of option B's exit is the unused PTU reservation; a third of C's and more than half of D's is the unused VM reservation. Commitment length, not platform, is the lever. A one-month PTU reservation lists at $260 per PTU, 18 % more per month than the one-year price, and the pay-as-you-go GPU VM costs 59 % more than the reserved one ($5,376 against $3,387). In return they remove most or all of a write-off of $20k to $66k. Price both and let finance choose knowingly.
- **Prompt re-tuning dominates and it is symmetric.** Moving in either direction costs three weeks of three people. The only mitigation is the one we already recommended for [model routing]({% post_url AI/2026-10-02-enterprise-ai-model-routing-azure-openai-apim %}): keep the golden set in CI and run every prompt change against two models, so the second model never drifts more than one release behind.
- **The header chart plots these totals**, rounded to $105k, $186k, $64k and $108k. They are the unmitigated numbers: the three mitigations in the next section are not in them.

## Step 3: Buy down the lock-in before you need it

The audit gives you a to-do list that is far cheaper than the exit. We did these three in one sprint, about $22k of time, and they cut the exit for option A from $105k to roughly $68k:

1. **Store raw chunk text next to every vector, and make re-embedding a batch job that already exists.** We wrote the job, ran it once against the self-hosted `bge-m3` on the vLLM node (11 hours, $62 of GPU) and kept the second index cold. The 3 for embeddings becomes a 1.
2. **Put every prompt behind the golden-set gate against two models.** The CI step runs the 400 items against `gpt-4o-mini` and against Llama 3.1 70B weekly and fails if either drops below 0.88. Keeping the second model within two points means the re-tuning line shrinks from three weeks to one.
3. **Own the gateway concerns.** Quotas, auth token exchange, token logging and the audit trail already live in APIM from the [quota and chargeback post]({% post_url AI/2026-10-05-enterprise-ai-apim-token-quotas-chargeback-azure-openai %}); we moved the content-filter decision behind the same policy so that swapping the backend does not change what the client sees. The 2s for auth and filtering become 1s.

Here is option A's exit again, row by row. Only the four rows that these mitigations touch change; the two rows that are $0 for option A are left out.

| Exit item | Before | Mitigated | Assumption |
|---|---|---|---|
| Client/API | $3,520 | $3,520 | Unchanged |
| Prompt re-tuning | $39,600 | $13,200 | 3 engineers x 1 week, not 3 |
| Re-embedding | $2,100 | $62 | One more full run of the existing job |
| Re-index, dual-read | $8,800 | $8,800 | Unchanged: still needs live validation |
| Content filter | $13,200 | $6,600 | Half the effort (estimate) |
| Auth and quotas | $4,400 | $2,200 | Half the effort (estimate) |
| Parallel run | $6,774 | $6,774 | Unchanged: still 2 months |
| Platform stand-up | $26,400 | $26,400 | Unchanged: not one of the three |
| **Total** | **$104,794** | **$67,556** | **$37,238 less** |

The two halved rows are the softest numbers: they assume that a score going from 2 to 1 means half the work, which is an estimate and not a measured time. If those two rows did not shrink at all, the mitigated exit would be $76,356. Platform stand-up stays at full price because this post has no figure for how much of it the tagged self-hosted deployment (see the decision below) would save. The sprint's $22k is not in the table.

*Updated 2 January 2027: this section used to quote a lower mitigated exit without showing the rows. That figure matches this table only if platform stand-up is left out, and none of the three mitigations covers it. The totals here and in the decision below now follow from the table.*

Things we deliberately did **not** do: build a provider-abstraction layer over the SDK (the OpenAI-compatible surface already is that layer, and a homemade one is a maintenance tax), and avoid fine-tuning out of fear (if you fine-tune, prefer LoRA adapters on an open-weights model that you can export; a fine-tuned managed deployment is the one genuinely non-portable artifact).

## The decision we recorded

An ADR with four lines of numbers beats a debate. Ours says:

- Stay on **Azure OpenAI `gpt-4o-mini` pay-as-you-go** (option A). Three-year run + mitigated exit is **$107k** ($39,312 + $67,556), lowest of the four: the run cost alone is higher for each of the others, starting at $122k for option C. Adding the $22k sprint makes it $129k, still below option C's $186k with its unmitigated exit.
- **No multi-year reservation** on either side until monthly volume is stable above 10 B tokens, because a reservation pays only if you stay long enough. This post prices one-year terms, not multi-year ones. A full year at the one-year price saves $23,400 on option B (against one-month reservations), and $23,868 on C and $71,604 on D (against pay-as-you-go VMs). Leaving halfway through the year writes off $66,300, $20,322 and $60,966. So a full year's saving is larger than that write-off for C and D, but not for B. If you do leave halfway, you have earned only half the saving, and that is less than the write-off for all three.
- The three mitigations above are **done and tested**, and the self-hosted path is a tagged deployment that the quarterly review re-runs against the golden set. Lock-in is now measured as "$68k and three weeks", reviewed every quarter, rather than feared. In the tables above, three weeks is one week of prompt re-tuning plus two weeks of dual-read validation; platform stand-up and the two-month parallel run come on top.

Lock-in is not a property of the vendor. It is a property of how many of your own artifacts only make sense against one model. Count them, price them, and the Azure OpenAI vs self-hosted argument mostly answers itself.

## Related

- [Enterprise AI: Self-Hosted Llama 3.1 70B on vLLM vs Azure OpenAI - Cost and Latency at 1.4 B Tokens a Month](/posts/enterprise-ai-self-hosted-llm-vs-azure-openai-cost-latency/) - the run-cost half of this decision.
- [Enterprise AI: Azure OpenAI Provisioned Throughput (PTU) vs Pay-as-you-go - Estimated Cost and Unpublished Latency Figures](/posts/enterprise-ai-azure-openai-ptu-vs-pay-as-you-go-sustained-load/) - how PTU pricing and sizing work. Its price table has the $2,652 one-year price used for option B. Its costs are estimates and its latency figures are unpublished data.
- [Enterprise AI: Model Routing for Azure OpenAI - Cheap Model First, Escalate Only When Needed](/posts/enterprise-ai-model-routing-azure-openai-apim/) - the golden-set gate that keeps a second model within reach.
- [Enterprise AI: Cost and Latency SLOs for LLM Workloads - Burn-Rate Alerts for Azure OpenAI in Production](/posts/enterprise-ai-llm-cost-latency-slos-production/) - the SLO that the parallel-run phase has to keep meeting.
