# Hybrid Search: BM25 + vector embeddings on Elasticsearch

A runnable hybrid search system — and the evaluation that tests whether hybrid was actually worth doing.

Companion code for **[Beyond Keyword Search](BLOG.md)**. Every number in the article is produced by the scripts here. Nothing is hand-written into a table.

![BM25 ranks a laptop second for "block out office noise"](assets/figures/bm25-failure.gif)

> Searching for *"block out office noise"*, BM25's second result is a **laptop** — because its description says *"no fan and no noise at all."* The word matches. The meaning is the exact opposite.

---

## The headline result

72 documents · 45 queries with graded relevance judgements · Elasticsearch 9.1.0 · `all-MiniLM-L6-v2`

| System | MRR | **NDCG@10** | Mean ms |
|---|---|---|---|
| BM25 only | 0.721 | **0.680** | 14.9 |
| Vector only | 0.921 | **0.891** | 9.6 |
| Hybrid — RRF, equal weights | 0.867 | **0.799** | 17.8 |
| **Hybrid — weighted, routed** | **0.932** | **0.899** | 17.8 |
| Hybrid + cross-encoder rerank | 0.828 | **0.777** | 182.0 |

**Equal-weight Reciprocal Rank Fusion scored below its own best input.** It is the configuration most tutorials hand you, and here it was worse than just using vector search. Weighting the retrievers per query type recovered it (+0.0994 NDCG, p < 0.0001).

Three more findings that survived significance testing:

- **The weighted hybrid's edge over pure vector is _not_ statistically separable** (+0.0076, p = 0.1252, 8 wins / 7 losses / 30 ties). The article says so rather than claiming a win. The real case for hybrid is the per-query-type table — it is the only system with no collapsing row.
- **A cross-encoder reranker made relevance significantly worse** (−0.0989, 25 queries degraded vs 9 improved, p = 0.0001) at roughly 10× the latency. An out-of-domain model is not a generic quality multiplier.
- **The native `rrf` and `linear` retrievers return HTTP 403 on a basic Elasticsearch licence.** So fusion is implemented in the application layer here — verified at **100% top-10 agreement** with Elasticsearch's own implementation under a trial licence.

![NDCG@10 by query type](assets/figures/by-query-type.gif)

---

## Quick start

Requires **Node 22+**, **Docker**, and ~2 GB free for the Elasticsearch container.

```bash
git clone https://github.com/vasoyaprince14/hybrid-search.git
cd hybrid-search
npm install

npm run es:up      # Elasticsearch 9.1, single node, security off
npm run seed       # create index, embed and load 72 documents (~30 s first run)
npm run evaluate   # the comparison table above
```

Then dig in:

```bash
npx tsx scripts/compare-query.ts "block out office noise"   # side-by-side + RRF arithmetic
npx tsx scripts/compare-query.ts "AX-2200"                  # why vector search can't say "no"
npx tsx scripts/sweep-fusion.ts                             # weight and rank-constant sweeps
npx tsx scripts/significance.ts                             # paired bootstrap
```

Run the API:

```bash
npm start
curl 'localhost:3000/search?q=block+out+office+noise&explain=true' | jq
curl 'localhost:3000/search?q=ultrawide+monitor+under+40000' | jq .appliedFilters
curl 'localhost:3000/health' | jq
```

`explain=true` returns per-retriever provenance on every hit — which retriever put a document where, and what it contributed:

```json
"explanation": {
  "lexical": { "rank": 2, "score": 6.25, "contribution": 0.01613 },
  "vector":  { "rank": 9, "score": 0.64, "contribution": 0.01449 }
}
```

### If Elasticsearch won't start

The container needs ~1 GB. If your Docker VM is small (Colima defaults to 2 GB):

```bash
colima stop && colima start --memory 8
```

Or run Elasticsearch natively — download the tarball, set `discovery.type: single-node` and `xpack.security.enabled: false` in `config/elasticsearch.yml`, start with `ES_JAVA_OPTS="-Xms1g -Xmx1g"`. The article's measurements were taken that way.

---

## How it works

![The query-time retrieval pipeline](assets/figures/pipeline-build.gif)

Two properties of this pipeline are load-bearing:

**One compiled filter set, handed to both retrievers.** Not applied afterwards. Filtering the lexical branch in Elasticsearch and the vector branch in application code gives you two failures at once: result counts collapse unpredictably, and for a moment your process holds documents the user may not be allowed to see. Only one of those is a relevance bug.

**Both retrievers travel in a single `msearch`.** They are independent; running them sequentially adds a full round trip for nothing.

And the layer that decides the outcome:

![The RRF arithmetic, and the laptop that survives it](assets/figures/rrf-worked-example.gif)

RRF reads only *position*, never score — which is why it needs no calibration, and also why it cannot tell that one of its inputs is much better than the other.

---

## Layout

```
src/
├── config.ts                       every tunable in one place
├── elasticsearch/
│   ├── index-mapping.ts            mapping, analyzers, and what gets embedded
│   ├── index-manager.service.ts    versioned indices behind an alias
│   └── es-client.ts
├── embeddings/
│   └── embedding.service.ts        query cache, batch doc embedding, timeouts
├── search/
│   ├── query-understanding.ts      filter extraction, intent routing, weights
│   ├── retrievers.ts               BM25 / kNN / native-RRF query builders
│   ├── fusion.ts                   RRF + weighted score fusion
│   ├── reranker.service.ts         cross-encoder stage
│   ├── search.service.ts           orchestration + graceful degradation
│   └── search.controller.ts
└── indexing/
    └── indexing.service.ts         idempotent bulk indexing, embedding skip

scripts/
├── seed-data.ts          build index, embed, load, swap alias
├── evaluate-search.ts    the headline comparison
├── sweep-fusion.ts       weight (alpha) and rank-constant sweeps
├── significance.ts       paired bootstrap over per-query deltas
├── compare-query.ts      side-by-side + RRF arithmetic for one query
├── export-vectors.ts     dump real vectors for the PCA figure
└── metrics.ts            P@K, R@K, MRR, NDCG@K

datasets/
├── documents.json        72 products across 10 categories
└── queries.json          45 queries with graded (0–3) judgements

assets/figures/           20 diagrams (8 animated GIFs + 12 PNGs)
video/                    rendered demo videos + the renderer that makes them
```

---

## The article and the video

- **[BLOG.md](BLOG.md)** — the full write-up (~7,300 words).
- **`BLOG.docx`** — for Google Docs, with all 14 figures already embedded. Upload it to Drive, then right-click → **Open with → Google Docs**. (Docs has no File → Import; that is a Sheets feature. A .docx is the route that works.) Rebuild with `bash tools/make-docx.sh`.
- **`BLOG.html`** — plain HTML export, if you want it for a CMS rather than Docs.
- **`video/hybrid-search-demo.mp4`** — 2:31, silent with burned-in captions. Built for autoplay-muted blog embed.
- **Watch it:** https://youtu.be/Kd13zdPqUfo — ~6 min, narrated. (Source file: `video/hybrid-search-demo-narrated.mp4`.)
- **[VIDEO-SCRIPT.md](VIDEO-SCRIPT.md)** — the voiceover script, if you want a human recording over the silent cut.

Figures and video come from the same scene code (`video/scenes.py`), so they cannot drift apart from each other — or from the experiment. The embedding-space figure is a PCA of the **real** stored vectors, exported by `scripts/export-vectors.ts`.

---

## Verification

Nothing in the article is typed in by hand. `npm run verify` re-derives every
quantitative claim in [BLOG.md](BLOG.md) from the raw artifacts and fails on any
mismatch:

```bash
npm run verify     # 139 checks
```

It does four things:

1. **Recomputes** NDCG@10 and MRR for every system from the stored per-query
   rankings, and compares them to the summary table — so the headline numbers
   cannot drift from the rankings that produced them.
2. **Parses the article's own tables** and checks each cell against
   `results/evaluation.json`, `results/sweep.json` and
   `results/significance.json`.
3. **Checks prose claims** that contain numbers — corpus size, category count,
   per-type query counts, term document frequencies, candidate counts.
4. **Checks the significance table**, including win/loss/tie counts and verdicts.

The bootstrap in `scripts/significance.ts` is **seeded** (`SEED=20260101`), so the
p-values are reproducible rather than redrawn on every run. Change the seed to
confirm a verdict is not an artefact of one draw.

A clean clone reproduces every relevance metric exactly:

```bash
git clone https://github.com/vasoyaprince14/hybrid-search.git
cd hybrid-search && npm install
npm run seed && npm run evaluate
```

Latency figures will differ — they are wall-clock on whatever machine you run
them on. Relevance metrics are deterministic.

---

## Caveats

Stated plainly, because they bound every number above:

- **Synthetic corpus, single annotator.** The documents and the relevance judgements were written by the same person. No amount of statistical machinery removes that bias.
- **72 documents is tiny.** The vector retriever returns ~69% of the corpus on every query; ANN never has to approximate anything. At a million documents the balance will shift, probably toward lexical.
- **45 queries** resolved a 0.10 NDCG gap and could not resolve a 0.008 one. That is why p-values are reported, not just means.
- **The query mix is constructed** — 16 of 45 are natural-language, which favours dense retrieval. A real parts-catalogue query log would likely reverse the headline ordering.
- **Latencies** come from a local single-node cluster with CPU inference. Relative shape only.

The point of this repository is the method, not the numbers. Build the evaluation set for *your* corpus and *your* traffic.

## Licence

MIT — see [LICENSE](LICENSE).
