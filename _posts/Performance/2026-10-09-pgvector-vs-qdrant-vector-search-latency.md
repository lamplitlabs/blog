---
layout: post
title: "pgvector vs Qdrant: Vector Search Latency, Tenant Filters, and How to Choose"
date: 2026-10-09 00:00:00 +0200
categories: performance ai
tags: pgvector qdrant postgresql vector-database rag embeddings performance benchmark hnsw
author: manishtiwari25
description: "How to choose pgvector or Qdrant for RAG: index types, recall, and why a tenant filter decides it. The latency figures shown are unpublished data."
image:
  path: /assets/img/headers/performance/pgvector-vs-qdrant-vector-search-latency.webp
  alt: "Header card labelled unpublished data, readers cannot check these figures: top-10 search p99 over 1M embeddings reported as 61.0 ms for pgvector IVFFlat, 18.4 ms for pgvector HNSW and 9.7 ms for Qdrant HNSW"
---

> **Note, 30 December 2026.** Every latency, throughput, recall, build-time and index-size figure in this post is unpublished data. No harness, dataset or raw output is published for the runs they are attributed to, so you cannot check them, and two of the recall figures do not fit the post's own explanation (see the filter section). An earlier version presented them as measured results with a picture of terminal output. Please do not quote them as verified; test your own data instead. The advice on indexes, filters and recall does not depend on them.

RAG services meet the same question in design reviews: "we already run PostgreSQL, can we just use pgvector, or do we need a dedicated vector database?" This post covers what separates the two, and the one query shape that usually decides it: a search with a tenant filter.

It compares three candidates: [pgvector](https://github.com/pgvector/pgvector) on PostgreSQL with an IVFFlat index, the same pgvector with an HNSW index, and [Qdrant](https://qdrant.tech/) with its native HNSW index. The example vectors have the shape used in the [Azure OpenAI embeddings post]({% post_url AI/2026-10-01-azure-openai-embeddings-semantic-search-dotnet %}): `text-embedding-3-small`, 1536 dimensions, cosine distance.

## The setup the figures are attributed to

- 1,000,000 chunks, each with a `tenant_id` (200 tenants) and a 1536-d embedding.
- 10,000 queries with exact (brute-force) top-10 neighbours computed once, to give `recall@10`.
- pgvector 0.8 on PostgreSQL 16 and Qdrant 1.12, on one machine, one at a time, with 64 concurrent clients.
- Index parameters set so that each candidate clears **recall@10 >= 0.95**. Keep this rule in your own test: comparing latency at different recall is a common way for vector benchmarks to mislead.

Build times matter for the first deploy and for every reindex:

| Unpublished data | Parameters | Build time | Index size |
|---|---|---|---|
| pgvector IVFFlat | `lists = 1000` | 4 min 10 s | 6.1 GB |
| pgvector HNSW | `m = 16, ef_construction = 128` | 38 min | 7.9 GB |
| Qdrant HNSW | `m = 16, ef_construct = 128` | 21 min | 7.2 GB |

An IVFFlat build is k-means plus a bucket assignment, so it is quick. An HNSW build inserts every vector into a graph and costs more. In pgvector it slows down sharply once the graph no longer fits in `maintenance_work_mem`, and it can use parallel workers, so set both before you judge the build time.

## Unfiltered top-10

| Unpublished data | recall@10 | QPS | p50 | p99 |
|---|---|---|---|---|
| pgvector IVFFlat, `probes = 40` | 0.951 | 902 | 38.2 ms | 61.0 ms |
| pgvector HNSW, `ef_search = 100` | 0.978 | 4,365 | 11.6 ms | 18.4 ms |
| Qdrant HNSW, `ef = 100` | 0.981 | 8,608 | 5.9 ms | 9.7 ms |

What holds without the figures:

1. **IVFFlat pays for recall with work.** Scanning 40 of 1,000 lists is about 4% of the corpus, or some 40,000 full 1536-d distance computations per query. The index is cheap to build, and that is its main advantage.
2. **HNSW in pgvector is a real contender.** Behind a RAG endpoint, the LLM call often takes a second or more, so a search in the tens of milliseconds is a small share of the answer time.
3. **A dedicated engine does less around the search.** PostgreSQL goes through the planner, the executor and the buffer manager, and returns rows over its wire protocol. Qdrant's query path is built for this one job. That is a reason to expect it to be faster, not a proof of how much.

## The query real services run: filtered by tenant

Enterprise retrieval is rarely "nearest 10 in the whole corpus". It is "nearest 10 that this user is allowed to see". The figures below are reported for a `WHERE tenant_id = 42` that keeps about 0.5% of the rows:

| Unpublished data | recall@10 | QPS | p99 |
|---|---|---|---|
| pgvector HNSW, `ef_search = 100` | 0.71 | 4,290 | 18.9 ms |
| pgvector HNSW, `ef_search = 400` | 0.962 | 1,812 | 47.3 ms |
| pgvector HNSW, partitioned by tenant | 0.994 | 6,120 | 13.6 ms |
| Qdrant HNSW, payload index | 0.979 | 8,160 | 10.4 ms |

![Bar chart labelled unpublished data, readers cannot check these figures: p99 with a tenant filter reported as 18.9 ms for pgvector HNSW at ef_search 100, 47.3 ms at ef_search 400, 13.6 ms with one partition per tenant, and 10.4 ms for Qdrant with a payload index](/assets/img/posts/performance/pgvector-qdrant-vecbench-output.webp){: width="1200" height="620" }
_Unpublished data: no harness or raw output backs these bars._

**Why recall drops in pgvector.** An HNSW scan returns its candidates first, and PostgreSQL applies the `WHERE` afterwards. With `ef_search = 100` and a filter that keeps 1 row in 200, about half a matching row is left if the tenant's rows are spread evenly, so the query returns fewer than 10 rows.

By that arithmetic even `ef_search = 400` leaves about two rows. The reported recalls of 0.71 and 0.962 are far higher than that, and nothing published explains why. Treat both rows as unreliable, and measure recall on your own data.

There are three ways out, and they work differently:

- **Iterative scans.** pgvector 0.8 added `hnsw.iterative_scan`, which keeps scanning until enough rows pass the filter or a limit is reached. Try this before raising `ef_search`.
- **Partition by the filter column.** With one HNSW index per tenant, the filter becomes partition pruning and each graph is small. The price is operational: 200 indexes to build and rebuild, and it helps only for a column you know in advance.
- **An ordinary index on the filter column.** When a tenant has only a few thousand rows, PostgreSQL can fetch them all and compute exact distances. Recall is then 1.0 by definition.

Qdrant applies the filter while it walks the graph, using the payload index, and adds graph links so that a filtered search does not fall apart. That ability is the strongest reason to run a separate vector database.

## Where the time goes, from the Postgres side

```sql
SET hnsw.ef_search = 100;
EXPLAIN (ANALYZE, BUFFERS)
SELECT id FROM chunks
ORDER BY embedding <=> $1
LIMIT 10;
```

Look at the buffer count. A 1536-d `vector` takes about 6 KB, so an 8 KB page holds only one, and each hop through the graph lands on another page. The unpublished figures put this at about 2,100 page visits per query.

Fewer dimensions mean fewer pages: the Azure embeddings API accepts `dimensions: 768` for `text-embedding-3-small`, and at that size two vectors fit on a page. It is a cheap change to test, as long as you check recall again afterwards.

## How to choose

- **Already on PostgreSQL, one tenant or coarse filters:** start with pgvector HNSW. You keep one database, one backup and one set of permissions, and the search can `JOIN` the document metadata in the same statement. Skip IVFFlat unless build time is what you cannot afford.
- **Selective filters per user or tenant:** turn on iterative scans, or partition by that column, or use an engine that filters inside the graph search. Do not ship the default settings untested. Compare against a brute-force truth set first, because the latency will look fine while the answers are quietly wrong.
- **Many millions of vectors, or many different filter columns:** test a dedicated engine. Building the graph becomes a scheduled job in PostgreSQL, and you cannot partition by every column.

The number to look for in your own test is recall under the filter your product really uses. A fast answer with rows missing is worse than a slow one.

## Related

- [Azure OpenAI Embeddings for Semantic Search in .NET](/posts/azure-openai-embeddings-semantic-search-dotnet/) - how to produce 1536-d vectors like these, and a brute-force search to compare with.
- [Evaluating a RAG Retriever with a Golden Set in .NET](/posts/evaluating-rag-retriever-golden-set-dotnet/) - how to build the truth set that makes recall@10 measurable.
- [pg vs Prisma vs Drizzle: PostgreSQL Driver Latency from Node.js 22](/posts/postgres-driver-latency-pg-vs-prisma-vs-drizzle/) - PostgreSQL access from Node.js without a vector index.
