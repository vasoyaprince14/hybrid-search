# Demo video — shot-by-shot script

**A rendered video already exists** — see `video/`. This script is here for two reasons: if you want a **human voiceover** recorded over the silent cut (`video/hybrid-search-demo.mp4`), or if you'd rather **screen-record the real terminal** instead of using the rendered frames. Every command below has been run and produces the output quoted.

**Target length:** 6–7 minutes
**Format:** screen recording, terminal + split-screen tables, voiceover
**Tone:** match the article — measured, specific, willing to report a negative result

---

## Shot 1 — Cold open: the failure (0:00–0:45)

**Screen:** terminal, clean. Type the command live.

```bash
npx tsx scripts/compare-query.ts "block out office noise"
```

**Freeze on the BM25 column. Highlight row 2 in red.**

> "This is a keyword search for *block out office noise*. The second result is a laptop.
>
> It's there because its description says 'no fan and no noise at all.' The word 'noise' is present. The meaning is the exact opposite of what the user wants.
>
> That's the problem hybrid search is supposed to fix. Today I'm going to build it, measure it, and show you the configuration everybody recommends — which made things worse."

---

## Shot 2 — The two failure modes (0:45–1:45)

**Screen:** split view, BM25 column vs Vector column from the same output.

> "Switch to vector search and the audio products come back correctly, all the way down. So — delete BM25?"

**Screen:** run the second query.

```bash
npx tsx scripts/compare-query.ts "AX-2200"
```

> "This is a router part number. Both find the router first. But look at the result *counts*.
>
> BM25 returns five results and stops — nothing else in the catalogue contains that token. Vector search confidently returns fifty, because every document has some cosine similarity to the query.
>
> For a part number, 'I found one thing and nothing else matched' is the correct answer. Dense retrieval structurally cannot say that."

**On-screen text:** `BM25: 5 results · Vector: 50 results`

---

## Shot 3 — The architecture (1:45–2:45)

**Screen:** `diagrams/query-pipeline.mmd` rendered.

Walk the path, pausing on three nodes:

> "Query understanding decides whether to embed at all — a bare part number skips the model entirely. Faster, cheaper, *and* more accurate.
>
> Both retrievers run in one msearch round trip, and they get an identical compiled filter set. Not filtered afterwards — if you filter the lexical branch in Elasticsearch and the vector branch in application code, your result counts collapse and for a moment your process is holding documents the user isn't allowed to see.
>
> Then fusion. Which is where this gets interesting."

---

## Shot 4 — RRF and the trap (2:45–4:00)

**Screen:** the RRF formula, then the worked example table from the compare-query output.

> "Reciprocal Rank Fusion ignores scores entirely and reads only position. That's its virtue — a BM25 score of 14.7 and a cosine similarity of 0.83 aren't comparable, but 'ranked third' and 'ranked third' are."

**Screen:** scroll to the RRF arithmetic block. Highlight the Nimbus Air row.

```
Hush 700 Noise Cancelling Headphones   BM25 1   Vec 1    0.03279
Hush 700 Wired Studio Headphones       BM25 3   Vec 4    0.03150
Nimbus Air 13 ARM Edition              BM25 2   Vec 9    0.03062   ← laptop
```

> "That's the laptop again. Third place — in the *fused* ranking, after we added semantic search specifically to fix this.
>
> BM25 ranked it second. Under equal-weight RRF, BM25's opinion is worth exactly as much as the vector retriever's. The vector retriever ranked it ninth. It didn't matter enough.
>
> RRF's great virtue is that it needs no calibration. Its blind spot is that it has no way to know one of its inputs is much better than the other."

---

## Shot 5 — The licence finding (4:00–4:30)

**Screen:** curl against a basic-licence cluster.

```bash
curl -X POST localhost:9200/products/_search -H 'Content-Type: application/json' \
  -d '{"retriever":{"rrf":{"retrievers":[...]}}}'
```

**Output on screen, highlighted:**

```json
{"error":{"type":"security_exception",
  "reason":"current license is non-compliant for [Reciprocal Rank Fusion (RRF)]"},
 "status":403}
```

> "Elasticsearch has a native RRF retriever. On a basic licence it's a 403. So is the linear retriever. If you're not on Enterprise or a trial, fusion happens in your application.
>
> That's not a workaround. It gives you per-query weights, which is about to matter a lot. And I verified it against the real thing under a trial licence — a hundred percent top-ten agreement across all forty-five queries."

---

## Shot 6 — The evaluation (4:30–5:45)

**Screen:** run it live.

```bash
npm run evaluate
```

**Let the dots scroll, then freeze on the table.**

> "Seventy-two documents, forty-five queries with graded relevance judgements, seven query types."

**Highlight rows in this order:**

> "BM25 alone: NDCG of 0.680.
>
> Vector alone: 0.891.
>
> Equal-weight RRF — the standard recipe — **0.799**. That's *below* vector search on its own. We added a retriever and a fusion step and made it worse.
>
> Weighted fusion with per-query-type weights: 0.899. That recovers it."

**Screen:** run the significance script.

```bash
npx tsx scripts/significance.ts
```

> "And here's the part most benchmark posts skip. Weighted hybrid versus pure vector: p equals 0.13. Eight wins, seven losses, thirty ties. On forty-five queries that is *not separable*. I'm not going to call that a win."

---

## Shot 7 — Where hybrid actually earns it (5:45–6:30)

**Screen:** the by-query-type table, one row revealed at a time.

> "The real case for hybrid is in this table, not in the average.
>
> BM25 on semantic queries: **0.331**. That's a collapse, not a shortfall.
>
> Pure vector on exact identifiers: 0.956, and it can't return a small result set.
>
> Weighted hybrid is the only row that never drops below 0.948 on any query type, and it's the only system that scores a perfect 1.000 on part numbers.
>
> Hybrid doesn't buy you a better average. It buys you the absence of a cliff."

---

## Shot 8 — The negative result (6:30–7:00)

**Screen:** the reranker rows.

> "One more. I added a cross-encoder reranker — the sophisticated thing, the one everybody reaches for next.
>
> It made relevance significantly *worse*. Minus 0.099 NDCG. Twenty-five queries degraded, nine improved, at roughly ten times the latency.
>
> It's trained on web search passages. Product copy is out of domain, and it had no idea that battery endurance claims answer a question about working unplugged.
>
> A reranker is a model you're adopting, with its own training distribution. Not a generic quality multiplier."

**Closing card:**

> "Build the retrieval, build the fusion, and build the evaluation set in the same week. Without the third one you're not engineering relevance — you're guessing with extra infrastructure."

`github.com/vasoyaprince14/hybrid-search`

---

## Production notes

- **Terminal:** 16pt minimum, light background for compression. The side-by-side tables need ~140 columns — set the window before recording.
- **Pre-warm the models.** First run downloads ~120 MB and takes 30–80 s. Run every command once off-camera so the recording shows real latency, not cold-start.
- **Pre-seed the index** before Shot 1. `npm run seed` is not interesting footage.
- **Shot 6 runs for ~40 s.** Either speed-ramp the dots 4× or cut to the table.
- **Colour-code consistently throughout:** BM25 amber, vector blue, hybrid green, the bad result red.
- **Do not animate the numbers.** Freeze frames and highlights only — the credibility of this piece is that the figures are real terminal output.
- **Caveat card before the credits** (3–4 s, readable): *72-document synthetic corpus, single annotator, 45 queries. Results on your corpus will differ.*
