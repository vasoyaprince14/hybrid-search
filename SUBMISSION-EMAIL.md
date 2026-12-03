# Content Program — abstract submission email

**TO:** content-submission@geekyants.com
**CC:** Sarika Gautam (Program Lead), Pranav Trivedi
**SUBJECT:** Technical Blog — Hybrid Search Relevance: BM25 vs Vectors vs Fusion, Measured

> Attach the Tech Blog GPT approval screenshot before sending (Step 02 → Step 03).
> If you don't have a ChatGPT business account, the deck says the content team will run the evaluation for you — say so in the email.

---

Hi Content Team,

I'd like to submit a topic for the GeekyAnts Content Program (technical blog).

**Topic / Title**

Beyond Keyword Search: Building a Hybrid Search Engine with Elasticsearch, BM25, and Vector Embeddings

**Short Summary**

Every team adding AI search right now reaches the same fork: keep BM25, move to vector search, or run both and fuse the results. The standard advice is to run both — "you get the best of both." I tested whether that is true, and on my corpus it is not, in a way that costs real relevance if you ship the default configuration.

I built a product-discovery search system on Elasticsearch 9.1 with a NestJS API, a 72-document corpus, and a 45-query evaluation set with graded relevance judgements across seven query types — exact identifiers, natural language, typos, spec jargon, ambiguous, filtered and mixed. I then measured seven retrieval configurations over an identical corpus, query set and filter set: BM25 alone, dense vectors alone, Reciprocal Rank Fusion at equal weights, RRF with query-adaptive weights, weighted score fusion, a cross-encoder reranking stage, and Elasticsearch's own native `rrf` retriever as a control.

The headline finding is a negative one, and it is not in anyone's documentation: **equal-weight Reciprocal Rank Fusion — the configuration most quickstarts hand you — scored below pure vector search** (NDCG@10 0.799 vs 0.891). Fusing a strong retriever with a weak one at equal weight is a downgrade. Weighting the retrievers per query type recovers it (+0.0994, p < 0.0001). Two further results engineers cannot get from the docs: an off-the-shelf cross-encoder reranker made relevance **significantly worse** (−0.0989 NDCG, 25 queries degraded against 9 improved, p = 0.0001) at roughly 10× the latency; and on a **basic** Elasticsearch licence both the `rrf` and `linear` retrievers return HTTP 403, so fusion has to be implemented in the application layer — which I did, and validated at 100% top-10 agreement against Elasticsearch's native implementation under a trial licence.

The article also reports where the evidence runs out. The weighted hybrid's edge over pure vector is **not statistically separable** on 45 queries (p = 0.1252; 8 wins, 7 losses, 30 ties), so the piece says so rather than claiming a win. The defensible case for hybrid turns out not to be a better average at all — it is that no query type falls off a cliff, where BM25 collapses to 0.331 NDCG on natural-language queries and pure vector gives up exact part-number lookup entirely.

It closes on the decision a lead actually has to make: what hybrid costs in vector-index memory, embedding inference and engineering time; which of the two failure modes a given product can survive; and why the evaluation set — not the retriever — is the part worth funding first. This matters directly for RAG work, where retrieval quality sets the ceiling on answer quality and no amount of prompt engineering recovers from fetching the wrong documents.

**How this differs from existing GeekyAnts content:** *Taming Elasticsearch at Scale* already covers performance — shard sizing, bulk ingestion, query vs filter context, pagination. This article deliberately does not overlap. That one asks how to return results *faster*; this one asks whether the results are *right*, and how to prove it. The topic has not been covered in GeekSpeaks or AI Thought Makers.

**Deliverables (all complete):**

- A working implementation with measured results — Elasticsearch 9.1.0, `all-MiniLM-L6-v2`, NestJS
- Public GitHub repository: https://github.com/vasoyaprince14/hybrid-search
- README covering the problem, approach, setup, how to run it, and findings
- A demo video of the implementation — a 2:31 captioned cut for embedding, plus a ~6 minute narrated cut
- 20 diagrams and animated figures, generated from the same code as the experiment so they cannot drift from the measurements

**On rigour:** the significance bootstrap is seeded, so the p-values are reproducible rather than redrawn each run. A clean clone of the repository was confirmed to reproduce every relevance metric exactly. The repo also ships `npm run verify`, which re-derives all 139 quantitative claims in the article from the raw result files and fails on any mismatch — it caught three factual errors during drafting, which were corrected. Limitations are stated in a dedicated section rather than glossed: single-annotator corpus, 72 documents, a constructed query mix.

Since the experiment and the draft are already finished, I can submit the completed article on this thread immediately on approval rather than using the full 10-day window.

--
Best regards,
Prince Vasoya
Software Engineer
GeekyAnts | www.geekyants.com

---

## Why this should clear the 80/100 bar

| Criterion | Pts | How the abstract addresses it |
|---|---|---|
| **GTM Alignment** | 30 | Framed as the build decision every team adding AI search faces; explicit cost/failure-mode framing for leads; direct line to RAG, which is core AI-engineering work |
| **Technical Depth** | 20 | Seven controlled configurations, fusion internals, licence-tier constraint, index design, latency and memory trade-offs |
| **Thought Leadership** | 20 | A counterintuitive, evidence-backed negative result that contradicts the common recommendation — plus the discipline to report a non-significant difference as non-significant |
| **Market Traction** | 20 | Hybrid retrieval and RAG are peak-interest right now; Elasticsearch's `rrf`/`linear` retrievers are recent additions |
| **Practitioner Credibility** | 10 | Built, measured, debugged and verified; public repo; reproducible from a clean clone |

**Reward category:** Tech Article **Type 1** — INR 5,000 (self-initiated, original experimentation, minimal Content Team involvement). Needs Department Head / ADoE approval per the deck.

**Weakest point, if pushed:** single-annotator synthetic corpus with no public IR baseline (BEIR / MS MARCO). The article states this plainly. The fix, if the reviewer asks, is running the same harness against a public dataset.
