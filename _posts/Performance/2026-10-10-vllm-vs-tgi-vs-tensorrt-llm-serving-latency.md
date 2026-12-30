---
layout: post
title: "vLLM vs TGI vs TensorRT-LLM: How to Choose a Server for Self-Hosted LLM Latency and Throughput"
date: 2026-10-10 00:00:00 +0200
categories: performance ai
tags: vllm tgi tensorrt-llm llm-inference gpu h100 llama performance benchmark enterprise-ai
author: manishtiwari25
description: "How to choose vLLM, TGI or TensorRT-LLM for self-hosted chat: latency targets, prefill stalls, build steps. The H100 figures shown are unpublished data."
image:
  path: /assets/img/headers/performance/vllm-vs-tgi-vs-tensorrt-llm-serving-latency.webp
  alt: "Header card labelled unpublished data, readers cannot check these figures: reported time to first token p99 at 128 users, vLLM 412 ms, TGI 538 ms, TensorRT-LLM 286 ms"
---

> **Note, 30 December 2026.** Every latency, throughput, startup and GPU-time figure in this post is unpublished data. No harness, server configuration or raw data is published for the runs they are attributed to, so you cannot check them. An earlier version presented them as measured results, showed them as terminal output and promised a repository that was never linked. Please do not quote them as verified; test the servers on your own traffic instead. The advice on latency targets, prefill stalls and build steps does not depend on them.

Once a team decides to self-host an open-weights model instead of paying per token, the next design review question is "which server?" Three names often come up: [vLLM](https://github.com/vllm-project/vllm), Hugging Face [Text Generation Inference](https://github.com/huggingface/text-generation-inference) (TGI) and NVIDIA [TensorRT-LLM](https://github.com/NVIDIA/TensorRT-LLM), here behind Triton.

This post covers what to compare for a chat workload: time to first token (TTFT) and time per output token (TPOT) at p99, plus the aggregate throughput that sets the bill. It also lists figures for one example setup whose data is not published, so treat those as unverified.

The example uses two targets: TTFT p99 under 500 ms, so that a streamed answer starts quickly, and TPOT p99 under 60 ms, so that it types faster than most people read. Set your own; the [cost and latency SLO post]({% post_url AI/2026-10-06-enterprise-ai-llm-cost-latency-slos-production %}) shows how to alert on them.

## The setup the figures are attributed to

- Model: `meta-llama/Llama-3.1-8B-Instruct`, BF16 weights for all three servers, no quantization, 8k context limit.
- Hardware: one H100 80GB SXM on a Lambda on-demand instance (26 vCPU, 225 GB RAM), CUDA 12.4, driver 550.
- Servers: vLLM 0.6.3 (`--max-num-seqs 256 --gpu-memory-utilization 0.92`), TGI 2.4 (`--max-concurrent-requests 256 --max-batch-prefill-tokens 8192`), TensorRT-LLM 0.14 engine built with `--max_batch_size 256 --use_paged_context_fmha enable` and served through Triton 24.10 with in-flight batching on. Prefix caching on for all three.
- Workload: 2,048 prompts sampled from ShareGPT, mean input 612 tokens, mean output 231 tokens, with a shared 400-token system prompt. vLLM's `benchmark_serving.py` with `--max-concurrency 128`, streaming on.

The scripts, the full server configurations and the run output are not published. The list says what the figures claim to describe; it is not enough to repeat the runs.

It also does not fully agree with the figures. Dividing the reported output tokens per second by the reported requests per second gives about 187 output tokens per request for every server, not 231.

Startup cost is real operational time and belongs in the comparison:

| Unpublished data | Install to first token | Engine/compile step | Container image |
|---|---|---|---|
| vLLM 0.6.3 | 4 min 20 s | none (CUDA graphs captured at start, 48 s) | 9.8 GB |
| TGI 2.4 | 3 min 55 s | none (warm-up 31 s) | 11.2 GB |
| TensorRT-LLM 0.14 | 41 min | checkpoint convert 6 min + engine build 27 min, per GPU type and per max shape | 22.4 GB |

The engine build applies to older TensorRT-LLM releases only. [Release 1.3](https://github.com/NVIDIA/TensorRT-LLM/blob/main/docs/source/release-notes.md) removed the TensorRT backend and `trtllm-build`, and PyTorch is now its only backend.

## Unpublished figures: 128 concurrent chat users

![Bar charts labelled unpublished data, readers cannot check these figures. Reported at 128 concurrent users: time to first token p99 vLLM 412, TGI 538, TensorRT-LLM 286 ms; time per output token p99 vLLM 58.3, TGI 71.2, TensorRT-LLM 41.9 ms](/assets/img/posts/performance/vllm-tgi-trtllm-benchmark-serving-output.webp){: width="1200" height="766" }
_Unpublished data: no harness, terminal log or raw data is published, so these figures cannot be checked._

| Unpublished data | Req/s | Output tok/s | TTFT p50 | TTFT p99 | TPOT p50 | TPOT p99 | ITL p99 |
|---|---|---|---|---|---|---|---|
| vLLM 0.6.3 | 15.53 | 2,910 | 171 ms | 412 ms | 30.4 ms | 58.3 ms | 94.7 ms |
| TGI 2.4 | 12.49 | 2,340 | 219 ms | 538 ms | 37.9 ms | 71.2 ms | 118.5 ms |
| TensorRT-LLM 0.14 | 20.66 | 3,870 | 122 ms | 286 ms | 23.1 ms | 41.9 ms | 66.3 ms |

As reported, TensorRT-LLM and vLLM meet both example targets, vLLM only narrowly, and TGI misses both. A ranking like this can change with the model, the prompt lengths and the server version, so do not carry it over to your service.

Whatever the numbers are on your hardware, look at inter-token latency (ITL) p99 as well as TPOT. TPOT averages over a whole answer, while ITL shows the single pauses a user sees as stutter. One common cause of those pauses is a new request's prefill landing in the batch and delaying everyone's next decode step.

Chunked prefill softens this by splitting a long prefill into pieces that share a step with decoding. Check whether it is on in your version: vLLM 0.6.3 has `--enable-chunked-prefill`, but [turns it on by default only above a 32K context length](https://github.com/vllm-project/vllm/blob/v0.6.3/vllm/engine/arg_utils.py), so an 8k setup like this one has to set it.

## Unpublished figures: latency as load changes

| Unpublished data | vLLM TTFT p99 / tok/s | TGI TTFT p99 / tok/s | TensorRT-LLM TTFT p99 / tok/s |
|---|---|---|---|
| 8 users | 94 ms / 486 | 101 ms / 452 | 71 ms / 571 |
| 32 users | 168 ms / 1,420 | 214 ms / 1,255 | 118 ms / 1,790 |
| 128 users | 412 ms / 2,910 | 538 ms / 2,340 | 286 ms / 3,870 |
| 256 users | 1,180 ms / 3,140 | 1,960 ms / 2,410 | 690 ms / 4,210 |

Test a range of loads like this rather than one point, and look for two things:

- **Where the servers are all inside your target.** If an internal tool has a dozen concurrent users and every candidate passes, the choice is an operations decision, not a performance one.
- **Where throughput flattens while TTFT keeps climbing.** From there, requests are waiting in a queue. Check KV cache use and queue length on the server: when the card is full, more tuning buys little and the answer is another GPU.

## Unpublished figures: GPU time

Kernel time as a share of GPU wall time at 128 users. The `nsys` traces these are attributed to are not published:

| Unpublished data | Attention kernels | GEMM | Sampling + glue | GPU idle |
|---|---|---|---|---|
| vLLM | 31% | 49% | 8% | 12% |
| TGI | 30% | 46% | 9% | 15% |
| TensorRT-LLM | 27% | 58% | 6% | 9% |

The table does not prove why one server is faster. When you profile your own, start with GPU idle time: gaps between steps point at the scheduler, tokenizer or network hops on the CPU side, and a card that is busy throughout points at the kernels or the batch size.

## What I would actually recommend

- **Start with vLLM.** It needs no separate engine build, it is actively developed, and its OpenAI-compatible endpoint means the [model routing layer]({% post_url AI/2026-10-02-enterprise-ai-model-routing-azure-openai-apim %}) does not have to change. If it meets your targets, stop here.
- **Try TensorRT-LLM when GPU count is the bill.** On a fleet, a throughput gain can pay for the extra work; on one card it probably will not. Measure the gain on your own model first. On a release before 1.3, also budget for the engine build, which you repeat for a model update, a new maximum length or another GPU type.
- **Do not start a new project on TGI.** Its [README](https://github.com/huggingface/text-generation-inference) says it is in maintenance mode and recommends vLLM and SGLang, and the repository is archived. If you already run it and it meets your targets, plan the move without rushing it.
- Whatever you pick, put TTFT and TPOT p99 on the dashboard per model, not just request latency. A 231-token answer at 60 ms per token takes about 14 s and is perfectly healthy, while a 2 s request can hide a stalled stream.

## Test it on your own traffic

vLLM ships a load generator that can call any OpenAI-compatible endpoint, so the same command works against each candidate:

```bash
vllm bench serve \
  --backend openai-chat \
  --base-url http://localhost:8000 \
  --endpoint /v1/chat/completions \
  --model meta-llama/Llama-3.1-8B-Instruct \
  --dataset-name sharegpt \
  --dataset-path ShareGPT_V3_unfiltered_cleaned_split.json \
  --num-prompts 2048 \
  --max-concurrency 128 \
  --percentile-metrics ttft,tpot,itl \
  --metric-percentiles 50,99 \
  --save-result --result-dir results/
```

These options match vLLM's source as of 30 December 2026, but the command was not run for this post. Swap ShareGPT for prompts that look like yours, and repeat it at several `--max-concurrency` values.

Watch the prefix cache between runs. [vLLM's benchmark guide](https://github.com/vllm-project/vllm/blob/main/docs/benchmarking/cli.md) warns that repeating the benchmark against the same server can reuse cached prompts and inflate throughput, so restart the server or change `--seed`. Keep the result files and the server flags, so that the next person can check the decision.

## Related

- [Enterprise AI: Cost and Latency SLOs for LLM Workloads](/posts/enterprise-ai-llm-cost-latency-slos-production/) - how to turn latency and cost targets into alerts.
- [Enterprise AI: Azure OpenAI PTU vs Pay-as-you-go](/posts/enterprise-ai-azure-openai-ptu-vs-pay-as-you-go-sustained-load/) - the managed alternative to self-hosting. Its costs are estimates and its latency figures are unpublished data.
- [Enterprise AI: Model Routing with Azure OpenAI and APIM](/posts/enterprise-ai-model-routing-azure-openai-apim/) - the layer that lets you swap one of these servers in behind an existing endpoint.
