# Beyond Keyword Search: Building a Hybrid Search Engine with Elasticsearch, BM25, and Vector Embeddings

*How do you build a search system that understands both what a user types and what a user actually means — and how do you prove it worked?*

---

## Search relevance is not search speed

There is a well-understood body of work on making Elasticsearch *fast*: shard sizing, bulk ingestion, query versus filter context, pagination strategy, search-as-you-type. That work answers the question "how do we return results quickly over a large dataset?"

This article is about a different question, and it has a different answer:

> **Given that we can return results quickly, are they the right results?**

A search engine can be flawlessly fast and still useless. If a user types *"something to stop my neck hurting at my desk"* and the top result is a desk mat because the word "desk" appeared twice, the p99 latency is irrelevant. The system matched the string and missed the person.

![Speed and relevance are different problems](assets/figures/speed-vs-relevance.png)

> 📺 **Prefer to watch?** There is a six-minute narrated walkthrough of this whole experiment: **https://youtu.be/Kd13zdPqUfo**. A silent two-and-a-half minute cut with burned-in captions is in the repo at `video/hybrid-search-demo.mp4` if you'd rather embed it inline.

Relevance is rarely treated as a budget line, which is why it quietly becomes one. A search that returns nothing sends the user to a competitor or to a support ticket. A product-discovery page that buries the right item costs a sale nobody logs as lost. And in a RAG system, retrieval quality sets the ceiling on answer quality — a model asked to summarise the wrong three documents will do it fluently and confidently, and no amount of prompt work recovers from it. The retriever is the part of a RAG stack most teams tune last and should tune first.

Hybrid search — combining lexical (BM25) retrieval with dense vector retrieval — is the standard answer. But most writing about it stops at "combine both and you get the best of both," which turns out to be wrong in an interesting and specific way.

So I built it. A product-discovery search system on Elasticsearch 9.1 with a NestJS API, a 72-document corpus, and a 45-query evaluation set with graded relevance judgements. Then I measured BM25, pure vector search, two kinds of hybrid fusion, and a cross-encoder reranking stage against each other.

**The short version of what I found:**

- Dense vector retrieval beat BM25 decisively on this corpus (NDCG@10 **0.891 vs 0.680**, p < 0.0001). On natural-language queries BM25 scored **0.331** — a collapse, not a shortfall.
- **Equal-weight Reciprocal Rank Fusion made things worse than vector search alone** (0.799 vs 0.891). Fusing a strong retriever with a weak one at equal weight drags the strong one down. This is the single most consequential finding here, and it is the default configuration most tutorials hand you.
- Weighted fusion with query-adaptive weights recovered the loss and scored highest overall (**0.899**) — but a paired bootstrap says that is **not statistically separable** from pure vector search (p = 0.13). I am not going to claim a win I cannot defend.
- The honest case for hybrid is not a better average. It is **the absence of a catastrophic failure mode**: weighted hybrid was the only system that scored ≥ 0.948 on every query type *and* a perfect 1.000 on exact part-number lookups, where pure vector dropped to 0.956.
- Adding an off-the-shelf cross-encoder reranker made relevance **significantly worse** (−0.099 NDCG, 25 queries degraded vs 9 improved, p = 0.0001) and cost roughly 10× the latency.
- On a **basic** Elasticsearch licence, both the `rrf` and `linear` retrievers return HTTP 403. If you are not on an Enterprise tier or trial, you implement fusion in your application — so this article shows how.

Everything below is reproducible. Code, corpus, judgements and raw results are in the companion repository.

---

# Part 1 — The problem with keyword search

## 1. Where exact matching breaks

Consider three queries that express nearly the same intent:

- *"Affordable laptop for programming"*
- *"Laptop for running Docker and VS Code"*
- *"Machine for software development under ₹70,000"*

They share almost no vocabulary with each other, and — crucially — almost none with the product copy that should answer them. A good developer laptop's description talks about *"32 GB of soldered LPDDR5"*, *"large monorepo builds"* and *"a dozen running containers"*. It never says "affordable" and it never says "programming".

BM25 cannot bridge that gap, because BM25 has no notion that "containers" and "Docker" are related. It has term statistics.

Here is what that looks like in practice. This is real output from the companion repo, for the query **"block out office noise"**:

![BM25 ranks a laptop second for "block out office noise"](assets/figures/bm25-failure.gif)

Side by side with dense retrieval on the identical query:

![BM25 versus vector search on the same query](assets/figures/bm25-vs-vector.png)

BM25's second result is a **laptop**. Its fourth and sixth results are also laptops. The Nimbus Air 13 ARM Edition ranks second for "block out office noise" because its description contains the sentence *"no fan and no noise at all."* The word "noise" is there. The meaning is the exact opposite of what the user wants.

The vector retriever returns audio equipment all the way down.

## 2. But semantic search is not a replacement

The obvious conclusion — "use embeddings, delete BM25" — is also wrong, and the same corpus shows why. Query: **"AX-2200"**, a router part number.

![For a part number BM25 returns 5 results and stops; vector search returns 50](assets/figures/identifier-query.png)

Both find the router first. But BM25 **returns five results and stops** — nothing else in the catalogue contains that token. The vector retriever confidently returns fifty, because every document has *some* cosine similarity to the query, and "AX-2200" embedded as text lands in a nondescript region of the space that is weakly near everything.

For a part number, "I found one thing and nothing else matched" is the correct answer. Dense retrieval structurally cannot say that.

## 3. The three approaches

| Approach | What it matches on | Strongest on | Fails on |
|---|---|---|---|
| **Lexical (BM25)** | Term overlap, weighted by rarity and document length | Identifiers, model numbers, exact specs, rare tokens | Paraphrase, synonyms, described intent |
| **Semantic (dense vectors)** | Proximity in embedding space | Intent, paraphrase, typos, vocabulary mismatch | Exact identifiers; cannot return an empty set |
| **Hybrid** | Both, combined by a fusion rule | Mixed real-world traffic | Needs a fusion policy — and the wrong one is worse than either alone |

That last cell is the part this article is really about.

---

# Part 2 — The underlying machinery

## 4. How BM25 actually scores

BM25 ranks a document *D* against query *Q* as a sum over query terms:

```
                              f(qᵢ, D) · (k₁ + 1)
score(D, Q) =  Σ   IDF(qᵢ) · ─────────────────────────────────────────
              qᵢ∈Q            f(qᵢ, D) + k₁ · (1 − b + b · |D| / avgdl)

  f(qᵢ, D)  term frequency of qᵢ in D        k₁  saturation (default 1.2)
  |D|       document length                   b  length normalisation (0.75)
  avgdl     mean document length in corpus
```

Three ideas, and each one has a visible consequence:

**Term frequency, with diminishing returns.** `f(qᵢ, D)` is how often the term appears. The `k₁` saturation (default 1.2) means the tenth occurrence adds far less than the second. Without it, keyword stuffing would win every query.

**Inverse document frequency.** Rare terms carry more weight. In this catalogue, "laptop" appears in 22 of the 72 documents; "GaN" appears in exactly one. A match on "GaN" is therefore enormously more informative, and BM25 derives that automatically from the corpus statistics — no configuration required. This is why BM25 remains unbeaten on identifiers.

**Length normalisation.** `b` (default 0.75) discounts matches in long documents, on the reasoning that a term in a 40-word title is more central than the same term in a 400-word description.

What BM25 has no access to: that "containers" implies Docker, that "echoey" describes a reverberant room, or that a user asking about neck pain wants a monitor arm.

![What BM25 counts, and the one thing it cannot see](assets/figures/bm25-explained.gif)

**Field boosting** is how you inject the structure BM25 cannot infer. A term in a product's title means something different from the same term in a paragraph:

```ts
fields: ['title^3', 'description', 'tags^2', 'brand^2', 'sku.tokens^2']
```

## 5. Embeddings and vector retrieval

An embedding model maps text to a fixed-length vector — here, 384 floats from `all-MiniLM-L6-v2` — positioned so that texts with similar meanings land near each other. "Noise cancelling headphones" and "block out office noise" end up close despite sharing one word.

Three practical points that matter more than the geometry:

**Similarity metric must match how the model was trained.** MiniLM produces L2-normalised vectors, so cosine similarity and dot product give identical rankings. We use `cosine` because it stays correct if someone later swaps in a model that does not normalise.

**ANN is approximate, and that is a dial.** Elasticsearch uses HNSW. `k` is how many neighbours come back; `num_candidates` is how many nodes the graph walk inspects getting there. The gap between them trades recall against CPU.

Here is what that looks like for the corpus in this article — a PCA projection of the **real** 384-dimension vectors, with the query dropped into the same space:

![PCA projection of the real embedding space, with the query and its nearest neighbours](assets/figures/embedding-space.gif)

Nothing told the model what a product category was. It placed the audio equipment together from the product copy alone, and the query *"block out office noise"* lands among the headphones, the headset and the speakerphone — none of which share a useful word with it. (Two dimensions out of 384 is a very lossy view; treat the picture as indicative, not as the geometry the retriever actually uses.)

**The model is domain-dependent.** `all-MiniLM-L6-v2` is a general-purpose English model. It performed well on consumer product copy. It would do considerably worse on legal contracts, medical notes, or code — and nothing about the architecture would warn you. This is what the evaluation set is for.

**What gets embedded is a design decision, not a detail:**

```ts
export function buildEmbeddingText(doc): string {
  return [
    doc.title,
    `Category: ${doc.category}`,
    `Tags: ${doc.tags.join(', ')}`,
    doc.description,
  ].join('\n');
}
```

A field left out of this string is invisible to semantic retrieval no matter how well it is mapped. And changing this function invalidates every stored vector just as surely as changing the model does — which is why its output is hashed into `embeddingSourceHash` (more on that in §14).

---

# Part 3 — Building the system

## 6. Architecture

![The query-time retrieval pipeline, built up stage by stage](assets/figures/pipeline-build.gif)

And the same path with a request flowing through it:

![A request flowing through the pipeline](assets/figures/pipeline-flow.gif)

Two properties of this diagram are load-bearing:

**The filter set is compiled once and handed to both retrievers.** Not applied afterwards. §13 explains why this is a security property, not just a correctness one.

**Both retrievers run in a single `msearch` round trip.** They are independent; running them sequentially would add a full network round trip for nothing.

What is synchronous: query parsing, embedding, retrieval, fusion. What should be asynchronous: everything in the ingestion path — embedding generation for documents, indexing, reconciliation.

## 7. Index design

The mapping is where lexical and semantic retrieval are made to coexist on one document.

```ts
mappings: {
  dynamic: 'strict',
  properties: {
    // Three representations, because three query shapes hit this field
    sku: {
      type: 'keyword',
      fields: {
        normalized: { type: 'text', analyzer: 'identifier_analyzer' },
        tokens:     { type: 'text', analyzer: 'standard' },
      },
    },

    title: {
      type: 'text',
      analyzer: 'product_index_analyzer',
      search_analyzer: 'product_search_analyzer',  // synonyms at search time only
      fields: {
        exact:   { type: 'text', analyzer: 'standard' },   // un-stemmed, for phrases
        keyword: { type: 'keyword', ignore_above: 256 },   // sorting only, never relevance
      },
    },

    description: { type: 'text', /* ... */ },

    // Filter fields
    status: { type: 'keyword' },
    visibility: { type: 'keyword' },
    price: { type: 'integer' },

    embedding: {
      type: 'dense_vector',
      dims: 384,
      index: true,            // builds the HNSW graph; without it, brute force only
      similarity: 'cosine',
      index_options: { type: 'hnsw', m: 16, ef_construction: 100 },
    },

    // Without these you cannot tell a half-migrated index from a healthy one
    embeddingModel:      { type: 'keyword' },
    embeddingVersion:    { type: 'keyword' },
    embeddingSourceHash: { type: 'keyword' },
  },
}
```

Decisions worth defending:

**`dynamic: 'strict'`.** An unexpected field should be a loud error at index time, not a silently mapped field that quietly changes scoring six months later.

**Synonyms at search time, not index time.** `product_search_analyzer` applies `synonym_graph`; the index analyzer does not. Changing the synonym list then requires a close/open, not a full reindex.

**A keyword-tokenizer analyzer for identifiers.** `AX-2200` must survive as a matchable unit. Stemming and aggressive splitting destroy exactly the signal that makes part-number search work.

**`semantic_text` vs explicit `dense_vector`.** Elasticsearch can manage embedding generation for you via `semantic_text` and an inference endpoint. It is less code. We use explicit `dense_vector` with externally generated embeddings because it keeps the model an application concern: you can version it, cache query embeddings yourself, swap providers, and run the model on hardware you chose. Either is defensible; pin your Elasticsearch version before committing, because the available API surface differs between versions and deployment types.

## 8. BM25 retrieval

```ts
export function buildLexicalQuery(parsed, filterClauses, size) {
  return {
    size,
    query: {
      bool: {
        filter: filterClauses,        // no scoring, cacheable
        minimum_should_match: 1,
        should: [
          { multi_match: {
              query: parsed.text,
              type: 'best_fields',
              fields: ['title^3', 'description', 'tags^2', 'brand^2', 'sku.tokens^2'],
              fuzziness: 'AUTO',
              prefix_length: 2,       // never fuzz the first two chars
              max_expansions: 20,
          }},
          { multi_match: {
              query: parsed.text,
              type: 'phrase',
              fields: ['title.exact^4', 'description^2'],
              slop: 1, boost: 2,
          }},
          { match: { 'sku.normalized': { query: parsed.text.toLowerCase(), boost: 12 }}},
          { term:  { sku: { value: parsed.text.toUpperCase(), boost: 15 }}},
        ],
      },
    },
    _source: LEXICAL_SOURCE_FIELDS,
  };
}
```

The identifier clauses carry boosts of 12 and 15 deliberately. A user who types a SKU wants that SKU, and no amount of topical similarity should displace it.

Note that fuzziness is applied *only* to the general text clause, with `prefix_length: 2`. Fuzzy matching on a part number turns `AX-2200` into a match for `AX-2210` — a different product. That is not a relevance improvement; it is a wrong answer delivered confidently.

One more line that matters far more than it looks:

```ts
_source: LEXICAL_SOURCE_FIELDS  // never `true` on a vector-bearing index
```

Returning `_source: true` ships the 384-float array back with every hit. At ten hits that is roughly 15 KB of JSON per search that nothing reads. It is the most common avoidable cost in a vector-enabled index.

## 9. Vector retrieval

```ts
export function buildVectorQuery(queryVector, filterClauses, size) {
  return {
    size,
    knn: {
      field: 'embedding',
      query_vector: queryVector,
      k: size,
      num_candidates: Math.max(100, size * 2),
      filter: { bool: { filter: filterClauses } },   // applied DURING the graph walk
    },
    _source: LEXICAL_SOURCE_FIELDS,
  };
}
```

The `filter` inside the `knn` block is applied during the HNSW traversal, not afterwards. This is what keeps `k` meaningful under a restrictive filter — post-filtering would return `k` neighbours and then throw most of them away, leaving you with three results and no mechanism to go back for more.

And the query embedding needs a timeout and a fallback, because it is a network call on the hot path:

```ts
try {
  queryVector = await withTimeout(
    this.embeddings.embedQuery(parsed.text), 800
  );
} catch (error) {
  // BM25 alone is a worse search engine. It is an enormously
  // better outcome than a 500.
  degraded = true;
  degradedReason = 'embedding_provider_unavailable';
  mode = 'bm25';
}
```

The response carries `degraded: true` so that callers — and dashboards — can tell the difference between "search is fine" and "search is up but semantically blind."

## 10. Fusion, and the Reciprocal Rank Fusion trap

BM25 returns scores like `14.7`. Cosine similarity returns `0.83`. These are not comparable quantities and adding them is meaningless — BM25 scores are unbounded and corpus-dependent, cosine is bounded in [−1, 1].

**Reciprocal Rank Fusion** sidesteps calibration entirely by ignoring scores and reading only position:

```
RRF(d) = Σ   weight_r / (k + rank_r(d))
        r∈R
```

`k` (the rank constant, default 60) controls how sharply rank 1 dominates. Elasticsearch confirms the formula exactly: a document ranked first by both retrievers scores `1/61 + 1/61`, and the API returns `0.016393442` for a single first-place contribution — precisely 1/61.

### A worked example, with real numbers

Query: **"block out office noise"**, k = 60, equal weights. These are actual ranks from the companion repo:

| Document | BM25 rank | Vector rank | RRF score | |
|---|---|---|---|---|
| Hush 700 Noise Cancelling Headphones | 1 | 1 | `1/61 + 1/61` = **0.03279** | ✅ |
| Hush 700 Wired Studio Headphones | 3 | 4 | `1/63 + 1/64` = **0.03150** | ~ |
| **Nimbus Air 13 ARM Edition** | **2** | 9 | `1/62 + 1/69` = **0.03062** | ❌ |
| Clearvoice Boom Arm Desk Mount | 5 | 8 | `1/65 + 1/68` = **0.03009** | ❌ |
| Vertex Studio 15 Creator Laptop | 4 | 19 | `1/64 + 1/79` = **0.02828** | ❌ |

![The RRF arithmetic, and the laptop that survives it](assets/figures/rrf-worked-example.gif)

Read the third row carefully. **A laptop is the third result for "block out office noise"** — in the *fused* ranking, after we added semantic search specifically to fix this class of error.

It is there because BM25 ranked it second (the word "noise" appears in its description), and under equal-weight RRF, BM25's opinion is worth exactly as much as the vector retriever's. The vector retriever ranked it 9th. It did not matter enough.

This is the trap. **RRF's great virtue — that it needs no calibration — is also its blind spot: it has no way to know that one of its inputs is much better than the other.** Fusing a strong retriever with a weak one at equal weight is a downgrade, and the measurements in Part 5 show exactly how large a downgrade.

### The licence finding

Elasticsearch has a native `rrf` retriever that fuses inside the cluster. On this cluster — Elasticsearch 9.1.0, **basic** licence — it does not run:

```
POST /products/_search
{ "retriever": { "rrf": { "retrievers": [...] } } }

→ 403
{"error":{"type":"security_exception",
  "reason":"current license is non-compliant for [Reciprocal Rank Fusion (RRF)]"}}
```

The `linear` retriever returns the same 403. Both work after `POST /_license/start_trial`.

So: if you are on basic, fusion happens in your application. That is not a workaround — it has real advantages (per-query weights, inspectable arithmetic, portability across versions), and it costs one extra result list on the wire, not an extra round trip, because both retrievers already travel in one `msearch`.

**I validated the implementation against the real thing.** With a trial licence active, our application-side RRF and Elasticsearch's native `rrf` retriever agreed on **100% of top-10 results across all 45 queries**.

### Weighted score fusion

The alternative keeps the margin information RRF discards: normalise each list to [0, 1] and take a weighted sum.

```ts
const normalised = span === 0 ? 1 : (hit.score - min) / span;
existing.score += weight * normalised;
```

It has its own flaw, and it is worth stating plainly: min-max normalisation is **relative to the returned window**. A query where every result is poor gets its best poor result scaled to 1.0 exactly like a query where the top hit is perfect. Scores are therefore not comparable across queries, and a fixed relevance cut-off on top of them will not behave the way you expect.

## 11. Reranking

Retrieval should be fast and broad; reranking can be slow and narrow.

A **bi-encoder** (what we use for retrieval) embeds query and document separately and compares two fixed vectors — which is exactly what makes precomputing document embeddings possible. A **cross-encoder** feeds query and document through the network *together*, so every query token attends to every document token. Far more accurate in principle, and completely unindexable: nothing can be precomputed and cost is linear in documents scored.

Hence: rerank 25 candidates, not 25,000.

Whether you should rerank at all is an empirical question, and Part 5 answers it for this corpus in a way I did not expect.

---

# Part 4 — Production concerns

## 12. Query understanding

One rule governs this layer: **it may add structure and change how we retrieve, but it must never silently replace what the user asked for.**

```ts
// "ultrawide monitor under 40000"
//   → text: "ultrawide monitor", inferredFilters: { maxPrice: 40000 }
const maxMatch = text.match(/\b(?:under|below|less than|upto)\s*₹?\s*([\d,]+)\s*(k)?\b/i);
```

Everything inferred is returned in `appliedFilters.inferred` so the UI can show it and let the user remove it.

Notice what is deliberately *not* a hard filter. The parser detects a category hint from words like "mouse" or "desk", but never converts it into a `term` filter:

```ts
// A user typing "mouse" probably wants mice — but a hard category filter
// would hide the mouse pad and the graphics tablet, and would be flatly
// wrong for a polysemous word like "arm".
```

"arm" is in the evaluation set precisely for this: it matches a monitor arm, a microphone boom arm, and an ARM-based laptop. Any system confident enough to filter on it is wrong.

The highest-value decision this layer makes is **whether to embed at all**:

```ts
if (parsed.signals.looksLikeIdentifier) return 'lexical';
```

For a bare part number, the embedding call buys nothing — the answer is an exact string match. Skipping it is faster, cheaper, *and* more accurate. The measurements back this up.

## 13. Filters, permissions and multi-tenancy

Relevance is worthless if the system returns documents the user may not see.

```ts
// Derived from the authenticated principal. NOT accepted from query input.
const principal = req.user ?? { visibility: ['public'] };
```

Two rules:

**Compile filters once, apply to every retriever.** If you filter the lexical branch in Elasticsearch and the vector branch in application code afterwards, you get two failures at once: result counts collapse unpredictably, and for a moment your process held documents the user is not allowed to see. Only one of those is a relevance bug.

**Access control is a filter that cannot be overridden by relevance.** Category and price are negotiable; tenant and visibility are not. They belong in `filter` context — unscored and cacheable — never in `should`.

## 14. Keeping the index in sync

```
PostgreSQL ──► Transactional outbox ──► Queue ──► Indexing worker
  (source                (same commit)               │
   of truth)                                         ├── hash changed? ──► Embed
                                                     │
                                                     ▼
                                              Bulk index (_id = doc id)
                                                     │
                                       ┌─────────────┴──────────────┐
                                       ▼                            ▼
                                 Elasticsearch              Retry → DLQ
```

The pieces that matter:

**Idempotency comes free from stable IDs.** `_id` is the document id, so replaying an event is a no-op. Queues deliver at least once; assume duplicates.

**Skip unchanged embeddings.** Most updates touch price or stock, not prose:

```ts
const hash = sha1(`${config.embedding.version}:${buildEmbeddingText(doc)}`);
if (existing.get(doc.id) !== hash) { /* re-embed */ }
```

On a large catalogue this is the difference between a cheap pipeline and an expensive one. Note the model version is *inside* the hash — a model change invalidates everything automatically.

**Model changes are an alias swap.** The application reads `products`; physical indices are `products-v1`, `products-v2`. Build the new index alongside the old, run the evaluation set against it, then repoint atomically. Readers never see a half-populated index, and rollback is one call.

**Deletes must propagate**, and a nightly reconciliation job should diff the database against the index. A document deleted from the database but left in the index is a result that 404s — or one the user should no longer be permitted to see.

## 15. Failure handling

| Failure | Response |
|---|---|
| Embedding provider down or slow | Degrade to lexical-only, flag `degraded: true` |
| Elasticsearch unavailable | Controlled error — there is no meaningful fallback |
| Vector field missing on a document | Document stays lexically searchable; backfill job repairs |
| Indexing worker fails | Bounded exponential backoff, then DLQ |
| Duplicate indexing event | Stable `_id` makes it a no-op |
| Embedding model changes | New index version, verify, atomic alias swap |
| Index drifts from database | Nightly reconciliation |

The asymmetry worth internalising: **the embedding service is a degradable dependency; Elasticsearch is not.** Treat them differently in your health checks. A single boolean "healthy" flag hides exactly the distinction that matters:

```ts
return {
  elasticsearch: cluster,       // down = no search at all
  embedding: { model, cache },  // down = degraded search
};
```

## 16. Cost and performance

Hybrid search adds three costs on top of a lexical index.

**Query embedding latency.** A model call on every search. Mitigations: cache aggressively (real query traffic is extremely head-heavy), and skip embedding entirely for identifier queries.

**Document embedding cost.** Generate at ingestion, never at query time, in batches, and skip when the hashed text is unchanged.

**Vector index memory.** HNSW graphs want to live in the page cache. This is the cost that surprises teams at scale — the 72-document demo runs in a 512 MB heap, and that number tells you nothing about a 10-million-document index.

| Configuration | Relative complexity | Added infra | Mean latency here |
|---|---|---|---|
| BM25 only | Baseline | None | 15 ms |
| Vector only | Moderate | Embedding service, vector index | 10 ms |
| Hybrid + fusion | Moderate-high | Both, plus fusion + weight tuning | 18 ms |
| Hybrid + cross-encoder rerank | High | All of the above, plus a GPU-class reranker | 182 ms |

(Latencies are from the evaluation run: a 72-document index, local single-node Elasticsearch, CPU inference. Relevance metrics are deterministic and reproduce exactly between runs; wall-clock latency varies by a few milliseconds. They show *relative* shape, not production numbers.)

## 17. Observability

Measure these separately, because they fail separately: search API p50/p95/p99, embedding latency and cache hit rate, Elasticsearch query latency, lexical and vector candidate counts, fusion latency, rerank latency, zero-result rate, `degraded` rate, indexing lag, queue depth, DLQ size.

**Candidate counts deserve a dashboard of their own.** In our run, BM25 returned a mean of 16.8 candidates while the vector retriever returned the full 50 every time. Broken down by query type, the lexical count tells you what kind of traffic you have:

| Query type | Mean BM25 candidates |
|---|---|
| exact-identifier | 7.9 |
| typo | 8.7 |
| ambiguous | 8.0 |
| jargon-spec | 10.5 |
| semantic | 27.8 |
| mixed | 26.7 |

And when a result looks wrong, the debugging path has to be mechanical, not mystical. Every response can carry its own provenance:

```ts
"explanation": {
  "lexical": { "rank": 2, "score": 8.41, "contribution": 0.01613 },
  "vector":  { "rank": 9, "score": 0.52, "contribution": 0.01449 }
}
```

That is how we found the laptop in the headphones results: not by intuition, but by reading that BM25 ranked it 2nd. **A search result should be explainable and debuggable, not a number a model emitted.**

---

# Part 5 — Proving it actually works

## 18. Methodology

**Corpus.** 72 product documents across ten categories, written as realistic product copy — not engineered to make any retriever look good.

**Queries.** 45 queries with graded relevance judgements on a 0–3 scale, spanning seven types: exact-identifier (8), semantic (16), typo (6), jargon-spec (6), ambiguous (5), filtered (1), mixed (3).

**Metrics.** Binary relevance (grade ≥ 2) for Precision, Recall and MRR — a deliberately strict threshold, since an engine that fills page one with tangentially related items is not doing its job. NDCG@10 uses the full graded scale with exponential gain `2^g − 1`, and is the only metric here sensitive to *ordering among* relevant results.

**Environment.** Elasticsearch 9.1.0 (single node, local), `Xenova/all-MiniLM-L6-v2` (384-dim) for embeddings, `Xenova/ms-marco-MiniLM-L-6-v2` as cross-encoder reranker, retrieval depth 50, rerank depth 25, rank constant 60.

> **Read Precision@K with care.** Many queries here have only one or two relevant documents, which caps P@5 at 0.2–0.4 regardless of how perfect the ranking is. The absolute values look low for that structural reason. NDCG@10 and MRR are the meaningful comparisons.

## 19. Results

| System | P@5 | P@10 | R@10 | MRR | **NDCG@10** | Mean ms | p95 ms |
|---|---|---|---|---|---|---|---|
| BM25 only | 0.289 | 0.169 | 0.758 | 0.721 | **0.680** | 14.9 | 26 |
| Vector only | 0.387 | 0.233 | 0.960 | 0.921 | **0.891** | 9.6 | 15 |
| Hybrid — RRF, equal weights | 0.347 | 0.202 | 0.859 | 0.867 | **0.799** | 17.8 | 28 |
| Hybrid — RRF, routed weights | 0.391 | 0.222 | 0.931 | 0.926 | **0.875** | 17.2 | 28 |
| **Hybrid — weighted, routed** | 0.387 | 0.233 | 0.960 | **0.932** | **0.899** | 17.8 | 28 |
| Hybrid + cross-encoder rerank | 0.347 | 0.200 | 0.859 | 0.828 | **0.777** | 182.0 | 236 |
| Native ES `rrf` retriever | 0.347 | 0.202 | 0.859 | 0.867 | **0.799** | 42.2 | 74 |

![Relevance results, revealed row by row](assets/figures/results-reveal.gif)

And the breakdown that actually explains the system — NDCG@10 by query type:

| Query type | n | BM25 | Vector | RRF (equal) | RRF (routed) | **Weighted (routed)** | + Rerank |
|---|---|---|---|---|---|---|---|
| exact-identifier | 8 | 0.997 | 0.956 | 0.990 | 0.962 | **1.000** | 0.942 |
| semantic | 16 | **0.331** | 0.780 | 0.561 | 0.744 | **0.776** | 0.589 |
| typo | 6 | 0.843 | 0.940 | 0.924 | 0.948 | **0.948** | 0.852 |
| jargon-spec | 6 | 0.878 | 0.974 | 0.955 | 0.965 | **0.974** | 0.973 |
| ambiguous | 5 | 0.628 | 0.907 | 0.770 | 0.871 | **0.908** | 0.652 |
| mixed | 3 | 0.953 | 0.988 | 0.981 | 0.988 | **0.988** | 0.926 |

![NDCG@10 by query type](assets/figures/by-query-type.gif)

### Significance — because 0.008 is not a result

A paired bootstrap over per-query NDCG deltas, 20,000 resamples. The generator is seeded, so these numbers are reproducible rather than redrawn on every run:

| Comparison | Δ mean | Win / Loss / Tie | p | Verdict |
|---|---|---|---|---|
| Vector vs BM25 | +0.2113 | 28 / 7 / 10 | <0.0001 | **better** |
| Weighted hybrid vs BM25 | +0.2189 | 28 / 5 / 12 | <0.0001 | **better** |
| Weighted hybrid vs equal-weight RRF | +0.0994 | 23 / 5 / 17 | <0.0001 | **better** |
| Weighted hybrid vs Vector | +0.0076 | 8 / 7 / 30 | 0.1252 | **not separable** |
| Rerank vs no rerank | −0.0989 | 9 / 25 / 11 | 0.0001 | **WORSE** |

![Paired bootstrap results](assets/figures/significance.png)

## 20. What the data says

**1. Equal-weight RRF was worse than its own best input.** 0.799 against vector search's 0.891. It is the configuration every quickstart hands you, and on this corpus it threw away a tenth of a point of NDCG. Weighting the retrievers recovered it (+0.0994, p < 0.0001). If you take one operational thing from this article: **equal weights are a hypothesis, not a default.**

**2. The weight curve is monotonic overall — but not per type.** Sweeping α where lexical weight = (1−α) and vector weight = α:

| α | 0.0 | 0.2 | 0.4 | 0.5 | 0.6 | 0.8 | 0.9 | 1.0 |
|---|---|---|---|---|---|---|---|---|
| **NDCG@10 overall** | 0.680 | 0.722 | 0.778 | 0.799 | 0.813 | 0.848 | 0.875 | **0.891** |
| exact-identifier | 0.997 | 0.998 | **1.000** | 0.990 | 0.962 | 0.962 | 0.962 | 0.956 |
| semantic | 0.331 | 0.400 | 0.532 | 0.561 | 0.603 | 0.695 | 0.744 | **0.780** |

Overall NDCG climbs all the way to pure vector. But the exact-identifier row peaks at α = 0.4 and *declines* after. **There is no single global weight that is right for both rows.** That is the argument for query-adaptive routing, and it is why the production recommendation is not a number but a policy.

**3. The honest case for hybrid is failure-mode avoidance, not a better average.** Weighted hybrid scored highest overall, but p = 0.13 against pure vector — not separable on 45 queries, and I will not claim otherwise. The defensible claim is in the per-type table: weighted hybrid is the **only** system that never drops below 0.948 on any type while scoring a perfect 1.000 on identifiers. BM25 collapses to 0.331 on semantic queries. Pure vector gives up identifier precision and cannot return a small result set. Neither failure is acceptable in a product; hybrid is how you buy out of both.

**4. The rank constant is not sacred.** Lower k concentrated weight on top ranks and helped:

| k | 1 | 5 | 10 | 20 | 60 | 120 | 300 |
|---|---|---|---|---|---|---|---|
| NDCG@10 | **0.831** | 0.822 | 0.812 | 0.799 | 0.799 | 0.800 | 0.796 |

The default of 60 was the *worst* setting tested here. The reason is the same as finding #1: when one retriever is much weaker, a low k limits how far it can pull its own mistakes up.

**5. The cross-encoder reranker actively hurt.** −0.099 NDCG, 25 queries degraded against 9 improved, p = 0.0001, at roughly 10× the latency. It was not a close call. The failures are instructive:

| Δ NDCG | Query |
|---|---|
| −0.818 | "laptop that lasts a full day unplugged" |
| −0.472 | "budget setup" |
| −0.448 | "LF14-2200" |
| +0.307 | "Hush 700" |

![The reranker degraded 25 queries and improved 9](assets/figures/reranking.png)

`ms-marco-MiniLM-L-6-v2` is trained on web search passages. Product catalogue entries are out of domain, and it had no idea that endurance claims answer a question about being unplugged. **A reranker is a model you are adopting, with its own training distribution — not a generic quality multiplier.** Measure before you add one, and measure again before you reach for an LLM reranker that costs a hundred times more.

**6. Our RRF matched Elasticsearch's exactly.** 100% top-10 agreement across all 45 queries under a trial licence. Application-side fusion is not a compromise.

## 21. Common mistakes

- Assuming vector search is always better than BM25 — or that BM25 is a legacy fallback. Each wins decisively on different query types.
- **Fusing with equal weights and never revisiting it.** Measured here at −0.0994 NDCG.
- Adding raw BM25 and cosine scores together without normalisation.
- Treating `rank_constant: 60` as a constant of nature.
- Choosing an embedding model without testing it on your domain.
- Ignoring exact-match queries until a customer reports that their own SKU does not find their own product.
- Returning `_source: true` from a vector-bearing index.
- Generating document embeddings synchronously on the write path.
- Forgetting to version embeddings, then being unable to tell a half-migrated index from a broken one.
- Applying permissions after retrieval instead of inside both retrievers.
- Adding a reranker before measuring whether it helps. Measured here at −0.0989 NDCG (p = 0.0001) and roughly 10× latency.
- Treating RRF as a substitute for evaluation. It is a fusion rule. It has no opinion about whether your search is good.

## 22. When should you actually use hybrid search?

| Use case | Start with |
|---|---|
| Product codes, SKUs, identifiers | BM25 / exact matching |
| Logs and error messages | Lexical |
| Knowledge-base questions | Hybrid |
| Product discovery | Hybrid |
| "More like this" recommendations | Vector |
| Internal enterprise search | Hybrid + access-control filters |
| RAG retrieval | Hybrid, evaluated against your own dataset |
| Very small or highly structured datasets | Lexical — the complexity will not pay for itself |

![Where to start, by use case](assets/figures/decision-guide.png)

And the policy that follows from the measurements, rather than from enthusiasm:

> **Route by query type. Lexical-only for identifiers. Vector-dominant with a residual lexical weight for everything else. Tune the weights against an evaluation set, not against intuition. Add reranking only after you have measured that you need it.**

## 23. Limitations

These results come from one corpus and one afternoon, and several of them are properties of that setup rather than of hybrid search:

- **Synthetic corpus, single annotator.** I wrote both the documents and the relevance judgements. That is a real bias, and no amount of statistical machinery removes it. Production judgements should come from click logs or multiple independent annotators with an agreement score.
- **72 documents is tiny.** The vector retriever returned 50 of 72 documents on every query — roughly 69% of the corpus. Recall is trivially easy at that scale and ANN never has to approximate anything. On a million documents the lexical/semantic balance will shift, probably toward lexical.
- **45 queries is a small evaluation set.** It was able to resolve a 0.10 NDCG gap and could not resolve a 0.008 gap. That is exactly as expected, and it is why §19 reports p-values rather than just means.
- **The query mix is my construction.** 16 of 45 queries are semantic, which favours dense retrieval. A real query log from a parts catalogue would be far more identifier-heavy and would likely reverse the headline ordering.
- **One embedding model, one reranker, both general-purpose and English.** A domain-tuned model would change every number here.
- **Latencies are from a local single-node cluster with CPU inference** and a 512 MB heap. Treat them as relative shape only.
- **The licence behaviour is version-specific.** Verified on Elasticsearch 9.1.0; check your own version and deployment type.

The fix for all of this is the same, and it is the actual takeaway: **build the evaluation set for your corpus and your traffic.** Fifty to a hundred real queries with honest graded judgements will tell you more about your search system than any architecture diagram, including this one.

---

## 24. What it costs to build, and when it is worth it

Everything above is an engineering argument. This section is the one a team lead or an engineering manager actually has to make, because hybrid search is not free and the measurements say it is not always justified.

**What it costs.** Three things, in rough order of how much they surprise people:

| Cost | Shape |
|---|---|
| Vector index memory | HNSW graphs want to live in the page cache. This is the line item that scales and the one that surprises teams at ten million documents. |
| Embedding inference | A model call on every search, plus a backfill for the whole corpus. Cacheable, batchable, and skippable for identifier queries — but it is a new production dependency with its own uptime. |
| Engineering time | The retrieval is a week. The fusion is a day. **The evaluation set is the expensive part**, and it is the part that cannot be skipped. |

**What it buys.** On this corpus, hybrid did not raise the average — the weighted configuration was not statistically separable from pure vector search. What it bought was the removal of a failure mode: BM25 alone collapsed to 0.331 NDCG on natural-language queries, and pure vector gave up exact part-number lookup and could not return a small result set. Both of those are the kind of failure a customer reports rather than tolerates.

So the honest framing for a roadmap conversation is not "hybrid search improves relevance by X%." It is: **which of these two failure modes can the product survive?** If your traffic is part numbers and error codes, BM25 is correct and cheaper. If it is questions in sentences, dense retrieval is correct and cheaper. If it is genuinely both — product discovery, knowledge bases, internal search, RAG over mixed corpora — you are paying for hybrid whether you plan for it or not, and the only question is whether you tune the weights deliberately or ship the default and lose a tenth of a point of NDCG without noticing.

**Three decisions worth making explicitly:**

1. **Build the evaluation set before the retriever.** Fifty to a hundred real queries with honest graded judgements is a few days of work and it is the only thing that tells you whether any of the rest helped. Without it you cannot distinguish a real improvement from a reorganisation.
2. **Budget for the model being wrong for your domain.** The embedding model and any reranker are third-party models with their own training distributions. Ours cost −0.0989 NDCG and 10× latency before measurement caught it. That is a cheap lesson on a 72-document corpus and an expensive one in production.
3. **Decide who owns relevance.** Search relevance degrades silently — no alert fires when results get worse. If nobody owns the evaluation set and reruns it on model and index changes, the system regresses and the first signal is a complaint.

**Maintainability, plainly.** Hybrid adds an embedding service, a vector index, a fusion layer with tunable weights, and a reindex path for model changes. That is real operational surface. A team that cannot staff the evaluation loop should ship the single retriever that matches its traffic and revisit later — which is a legitimate outcome of this analysis, not a failure of it.

---

## Conclusion

Hybrid search is usually sold as addition: take keyword matching, add semantic understanding, get both. The measurements say it is a weighting problem, and that the weighting is where the entire result lives. Equal-weight fusion of a strong retriever and a weak one was measurably worse than using the strong one alone — worse than doing less work.

What survived scrutiny:

- BM25 and dense retrieval fail in **opposite, complementary, non-overlapping ways**. BM25 ranked a laptop second for "block out office noise". Vector search returned fifty results for a part number that matches exactly one product.
- Hybrid's value is not a higher average score. It is that **no query type falls off a cliff** — the weighted, routed configuration was the only one with no weak row in the table.
- **Query-adaptive weights beat a global weight**, because the retriever that deserves to win depends on what was asked, not on what was indexed.
- Every piece of added machinery has to earn its place against a measurement. A cross-encoder reranker, the most obviously sophisticated component here, made relevance significantly worse on this corpus at roughly ten times the cost.

Build the retrieval, build the fusion, and build the evaluation set in the same week. Without the third one, you are not engineering relevance — you are guessing with extra infrastructure.

---

### Watch it instead

A narrated six-minute walkthrough of the same experiment — the failure cases, the RRF trap, the results and the significance testing: **https://youtu.be/Kd13zdPqUfo**

### Reproducing this

```bash
git clone https://github.com/vasoyaprince14/hybrid-search.git && cd hybrid-search
npm install
npm run es:up        # Elasticsearch 9.1 via docker compose
npm run seed         # create index, embed and load 72 documents
npm run evaluate     # the comparison table in §19
npx tsx scripts/sweep-fusion.ts    # the weight and k sweeps in §20
npx tsx scripts/significance.ts    # the paired bootstrap
npx tsx scripts/compare-query.ts "block out office noise"   # §10 worked example
```

### References

- [Elasticsearch — RRF retriever](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/retrievers/rrf-retriever)
- [Elasticsearch — Reciprocal rank fusion](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/reciprocal-rank-fusion)
- [Elasticsearch — kNN retriever](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/retrievers/knn-retriever)
- [Elasticsearch — dense_vector field type](https://www.elastic.co/docs/reference/elasticsearch/mapping-reference/dense-vector)
- [Elasticsearch — Vector search](https://www.elastic.co/docs/solutions/search/vector)
- [Elastic Search Labs — Hybrid search overview](https://www.elastic.co/search-labs/blog/hybrid-search-elasticsearch)
- Cormack, Clarke & Büttcher (2009), *Reciprocal Rank Fusion outperforms Condorcet and individual Rank Learning Methods*
