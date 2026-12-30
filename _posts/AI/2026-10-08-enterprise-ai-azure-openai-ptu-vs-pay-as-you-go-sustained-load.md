---
layout: post
title: "Enterprise AI: Azure OpenAI Provisioned Throughput (PTU) vs Pay-as-you-go - Estimated Cost and Unpublished Latency Figures"
date: 2026-10-08 08:00:00 +0200
categories: ai enterprise-ai
tags: ai azure openai enterprise enterprise-ai cost performance architecture apim
author: manishtiwari25
description: "Azure OpenAI PTU vs pay-as-you-go: how pricing, sizing, break-even and spillover work. Costs are list-price estimates; latency figures are unpublished data."
image:
  path: /assets/img/headers/ai/enterprise-ai-ptu-vs-payg-azure-openai.webp
  alt: "Header card labelled latency, 429s and spillover unpublished data, costs estimates. Monthly cost: $13,600 pay-as-you-go, $87,600 for 60 PTU hourly, $15,600 for 60 PTU reserved, $12,440 for 40 PTU plus spillover. Reported p95: 4.8 s, 1.7 s for 60 PTU, 2.4 s with spillover"
---

> **Note, 30 December 2026.** Every latency, 429, spillover, workload and PTU-count figure in this post is unpublished data: no harness or raw data is published for it, so you cannot check it. The monthly costs are estimates worked out from those inputs and Azure list prices checked on 30 December 2026; they are not bills. An earlier version presented all of this as results from a real workload; those claims are gone. It also gave the 730-hour cost of hourly PTU as $86,400 (it is $87,600) and a break-even utilisation of 20-25 % (Microsoft's figures give about 96 %). Please do not quote the figures as verified.

Azure OpenAI cost reviews tend to reach the same question: *"Should we just buy PTUs?"* The honest answer is "it depends on your utilisation curve", which is true and not much help. This post shows how to work it out: what a PTU costs, how many you need, and when a reservation pays for itself. One example workload, priced five ways, shows the method.

The short version: for a workload that runs around the clock, **do not run PTU at the hourly rate, buy a reservation for predictable latency rather than for savings, and size it for the load that is always there, with pay-as-you-go taking the overflow**.

## The example workload

A document-processing service with a daytime hump and a night-time batch tail. These are example inputs, not published measurements:

- Model: `gpt-4o`.
- Average **60 requests/min**, 24x7; business-hours peak **120 requests/min**.
- **1,100 input tokens** (system prompt + document chunk) and **250 output tokens** per request on average.
- Per 30-day month, by multiplication: about **2.59 M requests**, **2.85 B input tokens**, **648 M output tokens**.
- Latency target: p95 under 3 s for the synchronous path.

About 30 % of the traffic (overnight re-indexing) is assumed not to need a synchronous answer, which matters for the last option.

## How PTU pricing actually works

Three things that are easy to get wrong:

1. **You pay for capacity, not tokens.** A PTU deployment bills per PTU per hour whether you send one token or saturate it. A deployment that is idle 60 % of the time still costs 100 %.
2. **Hourly and reserved are very different prices, and so are deployment types.** The table below has the list prices. Over 730 hours, a one-month reservation is about 64 % cheaper than the hourly rate for Global and about 80 % cheaper for Regional. Hourly is for experiments, not for running a service.
3. **Sizing is per model and per deployment type.** For `gpt-4o`, [Microsoft's sizing page](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/provisioned-throughput-sizing) lists a minimum of 15 PTU in steps of 5 for Global and Data Zone, and a minimum of 50 in steps of 50 for Regional (checked 30 December 2026).

| Price per PTU | Global | Regional |
| --- | ---: | ---: |
| Hourly | $1 | $2 |
| 1 month reserved | $260 | $286 |
| 1 year reserved | $2,652 | $2,916 |

List prices for East US 2 in USD. Source: [PTU prices in the Azure Retail Prices API](https://prices.azure.com/api/retail/prices?api-version=2023-01-01-preview&$filter=armRegionName%20eq%20%27eastus2%27%20and%20contains%28meterName,%27Provisioned%20Managed%27%29), checked 30 December 2026. The API shows the unit "1/Hour" on the reservation rows too, but those prices are for the whole term. Other regions can cost more, and your enterprise agreement will differ.

### The PTU count does not add up

The first version of this post put the 120 requests/min peak at **55 PTU**, rounded up to **60**, and the average load at about 30 (unpublished data). Microsoft's sizing table does not support that. It gives `gpt-4o` 2,500 input tokens per minute per PTU, and counts each output token as four input tokens:

- Peak: 120 x (1,100 + 4 x 250) = 252,000 tokens/min, or **about 101 PTU**. That rounds up to 105 Global PTU, about **$27,300** a month reserved.
- Average: 126,000 tokens/min, or **about 50 PTU**.

The first version counted 162,000 tokens/min, which leaves out the output weighting. The options below keep its 60 and 40 PTU so you can follow the arithmetic, but **do not copy those sizes**. Cached input tokens do not count towards `gpt-4o` utilisation, so a long shared prompt can lower the real number.

## The five options, priced

![Table labelled latency, 429s and spillover unpublished data, costs estimates. Pay-as-you-go $13,600 per month, p95 4.8 s, 0.6 % 429s; 60 PTU hourly at $2 x 730 hours $87,600, p95 1.7 s; 60 PTU one-month reservation $15,600, p95 1.7 s; 40 PTU reserved plus spillover $12,440, p95 2.4 s, 15 % spilled; pay-as-you-go plus Batch $11,560, sync p95 4.8 s](/assets/img/posts/ai/enterprise-ai-ptu-vs-payg-cost-latency-table.webp){: width="1200" height="700" }
_Latency, 429 and spillover figures are unpublished data. Costs are estimates from list prices, not bills._

### 1. Pay-as-you-go (Global Standard)

2.85 B input tokens at $2.50 per million plus 648 M output tokens at $10 per million is an estimated **$13,600 per month** ([gpt-4o token prices in the Azure Retail Prices API](https://prices.azure.com/api/retail/prices?api-version=2023-01-01-preview&$filter=armRegionName%20eq%20%27eastus2%27%20and%20contains%28meterName,%27gpt%204o%201120%27%29), listed per 1,000 tokens, checked 30 December 2026). No commitment, no idle waste. But the latency is whatever the shared pool gives you, and quota is a ceiling, not a reservation. Unpublished data: p50 1.9 s, p95 4.8 s, and 429s on 0.6 % of peak-hour requests with a 1.8 M TPM quota.

### 2. 60 PTU, hourly

60 PTU x 730 hours x $2, the Regional rate, is an estimated **$87,600 per month**, over six times pay-as-you-go. At the $1 Global rate it is $43,800, still more than three times. (60 PTU is not a size you can deploy as Regional, where `gpt-4o` comes in steps of 50.) Unpublished data: p50 1.1 s, p95 1.7 s, no 429s. Nobody should run this past a pilot, and "we'll switch to a reservation later" is easy to forget. Put a budget alert on PTU deployments the day you create them.

### 3. 60 PTU, one-month reservation

At the $260 Global rate, the estimate is **$15,600 per month**, about 15 % more than pay-as-you-go. The latency figures are the same unpublished ones as for option 2. What you pay for is capacity that sits idle overnight. If your latency target is strict and your load is steady, a reservation sized for your own peak is the simplest answer; for this example's peak, Microsoft's table makes that about $27,300, not $15,600.

### 4. 40 PTU reserved + pay-as-you-go spillover

The idea is to reserve for the load that is always there and let the pay-as-you-go deployment take a request when the PTU deployment returns 429. 40 PTU at $260 is **$10,400**. If **15 % of requests spill** (unpublished data), they add about **$2,040** in tokens, for an estimated **$12,440 per month**. Unpublished data: p50 1.2 s, p95 2.4 s. Expect a higher p95 than on PTU alone, because spilled requests carry pay-as-you-go latency plus one retry.

The 15 % does not fit Microsoft's table either. 40 PTU handles 100,000 weighted tokens/min and the average load is 126,000, so more than 20 % would spill even with perfectly flat traffic. The design is sound; take the spill share from your own metrics.

The APIM side is one backend pool with the PTU deployment as priority 1 and the pay-as-you-go deployment as priority 2, retrying on `429` and `503`:

```xml
<backends>
  <backend id="ptu-gpt4o" priority="1" />
  <backend id="payg-gpt4o" priority="2" />
</backends>
<inbound>
  <set-backend-service backend-id="aoai-pool" />
</inbound>
<backend>
  <retry condition="@(context.Response.StatusCode == 429 || context.Response.StatusCode == 503)"
         count="1" interval="0" first-fast-retry="true">
    <forward-request buffer-request-body="true" />
  </retry>
</backend>
```

Two details are easy to miss: the PTU deployment returns a `retry-after-ms` header that you should *not* honour for spillover (you want to fail over immediately, not wait), and `buffer-request-body="true"` is needed so that the retry can send the body again. If you do not need APIM for this, Azure OpenAI also has [built-in spillover](https://learn.microsoft.com/en-us/azure/foundry/openai/how-to/spillover-traffic-management) from a provisioned deployment to a standard one in the same resource.

### 5. Pay-as-you-go + Batch API for the async 30 %

The overnight re-indexing does not need an answer in seconds. Sending that 30 % through the Batch API at half price takes the pay-as-you-go estimate from $13,600 to **about $11,560**, the lowest of the five. The synchronous 70 % keeps its pay-as-you-go latency and its 429s. You can combine this with option 4 (PTU for sync, Batch for async); price that with your own PTU count and spill share.

## When PTU wins and when it does not

- **On list price alone, a PTU has to be almost full to beat pay-as-you-go.** One `gpt-4o` PTU running flat out for 30 days handles 108 M weighted tokens, which cost $270 as pay-as-you-go. A Global PTU costs $260 on a one-month reservation, so it breaks even at about 96 % utilisation. On a one-year reservation ($221 a month) it is about 82 %. These are estimates from the prices and sizing table linked above.
- **Do not size PTU for the peak if the peak is short.** Size for the base, spill the rest.
- **Hourly PTU is only for measuring**: run it for two days to get real latency numbers, then reserve or stop.
- **PTU buys latency predictability more than it buys savings.** If nobody has a p95 target, you probably do not need it yet.
- **Reservations are per deployment type, not per model.** A Global reservation does not cover a Regional deployment, but it is not tied to `gpt-4o` or, for Global, to one region ([Microsoft's PTU billing page](https://learn.microsoft.com/en-us/azure/foundry/openai/concepts/provisioned-throughput-billing), checked 30 December 2026). Check the reservation scope before assuming you are covered.

## Measuring it yourself

Do not take the table above as your numbers. The three inputs that change the answer are your utilisation curve, your token mix and your negotiated prices, and you can get all three:

1. Pull `PromptTokens`/`CompletionTokens` per minute from the Azure OpenAI metrics (or the APIM `llm-emit-token-metric` policy) for 14 days; the ratio of the 95th-percentile minute to the mean minute is your idle-waste factor.
2. Weight the output tokens and divide by the tokens per minute per PTU for your model, once for the peak and once for the mean. For any size in between, add up the minutes that go over it: that is your spillover share.
3. Multiply by the per-PTU reservation price from your agreement, not from the public page.

That is a one-page spreadsheet, and it gives the "should we buy PTUs" meeting something firm to decide on.

## Related posts

- [Enterprise AI: Model Routing for Azure OpenAI - Cheap Model First, Escalate Only When Needed](/posts/enterprise-ai-model-routing-azure-openai-apim/)
- [Enterprise AI: A Cost Observability Dashboard for Azure OpenAI with Log Analytics, KQL and Workbooks](/posts/enterprise-ai-azure-openai-cost-observability-dashboard/)
- [Enterprise AI: Per-Team Token Quotas and Chargeback for Azure OpenAI with Azure API Management](/posts/enterprise-ai-apim-token-quotas-chargeback-azure-openai/)
- [Azure OpenAI Batch API in .NET: Process Thousands of Prompts at Half the Price](/posts/azure-openai-batch-api-dotnet/)
- [Handling 429 Rate Limits from Azure OpenAI in .NET: Backoff That Actually Works](/posts/azure-openai-429-rate-limit-retry-dotnet/)
