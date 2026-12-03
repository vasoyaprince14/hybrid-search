/**
 * Rank fusion, implemented in the application layer.
 *
 * Elasticsearch has an `rrf` retriever that does this inside the cluster, and
 * where it is available it is the better choice: it fuses before the network
 * hop, so less data moves. This implementation exists because:
 *
 *   1. It makes the arithmetic inspectable, which is the whole point of the
 *      worked example in the article.
 *   2. It works on any licence tier and any Elasticsearch version.
 *   3. It lets you weight retrievers per query type, which is how you stop a
 *      SKU lookup from being dragged around by semantic neighbours.
 *
 * The two retrievers run as one `msearch` round trip, so running fusion here
 * rather than in the cluster costs one extra result list on the wire, not an
 * extra request.
 */

export interface RankedHit {
  id: string;
  score: number;
  source?: Record<string, unknown>;
}

export interface FusedHit {
  id: string;
  score: number;
  source?: Record<string, unknown>;
  /** Per-retriever provenance. Keep this: it is what makes bad results debuggable. */
  contributions: Record<string, { rank: number; score: number; contribution: number }>;
}

export interface RrfOptions {
  /**
   * The rank constant, k. Higher k flattens the curve, so deep results matter
   * more relative to the top ones; lower k makes rank 1 dominant.
   *
   * k = 60 comes from Cormack et al. (2009) and is Elasticsearch's default.
   */
  rankConstant?: number;
  /** How deep into each list to look before fusing. */
  rankWindowSize?: number;
  /** Per-retriever multipliers. Defaults to 1 for any retriever not listed. */
  weights?: Record<string, number>;
}

/**
 * Reciprocal Rank Fusion.
 *
 *   score(d) = Σ_r  weight_r / (k + rank_r(d))
 *
 * Note what is absent: the retrievers' own scores. RRF reads only position.
 * That is precisely why it works without calibration — a BM25 score of 14.7 and
 * a cosine similarity of 0.83 are not comparable quantities, but "ranked 3rd"
 * and "ranked 3rd" are.
 *
 * The same property is its main weakness. A document that one retriever is
 * certain about and another has never heard of still only contributes one
 * reciprocal term, and the size of the gap between rank 1 and rank 2 is thrown
 * away entirely.
 */
export function reciprocalRankFusion(
  lists: Record<string, RankedHit[]>,
  options: RrfOptions = {},
): FusedHit[] {
  const k = options.rankConstant ?? 60;
  const window = options.rankWindowSize ?? 50;
  const weights = options.weights ?? {};

  const fused = new Map<string, FusedHit>();

  for (const [retriever, hits] of Object.entries(lists)) {
    const weight = weights[retriever] ?? 1;
    if (weight === 0) continue;

    hits.slice(0, window).forEach((hit, index) => {
      const rank = index + 1;
      const contribution = weight / (k + rank);

      const existing = fused.get(hit.id);
      if (existing) {
        existing.score += contribution;
        existing.source ??= hit.source;
        existing.contributions[retriever] = { rank, score: hit.score, contribution };
      } else {
        fused.set(hit.id, {
          id: hit.id,
          score: contribution,
          source: hit.source,
          contributions: { [retriever]: { rank, score: hit.score, contribution } },
        });
      }
    });
  }

  return [...fused.values()].sort(
    // Tie-break on id so that equal scores produce a stable order across runs.
    (a, b) => b.score - a.score || a.id.localeCompare(b.id),
  );
}

/**
 * Weighted score fusion, for comparison.
 *
 * Normalises each list's raw scores to [0, 1] and takes a weighted sum. This
 * keeps the margin information RRF discards, so when one retriever is genuinely
 * much more confident, that shows up in the final order.
 *
 * The catch is in the normalisation. Min-max over the returned window is
 * relative to that window, so a query where every result is poor gets its best
 * poor result scaled to 1.0 exactly like a query where the top hit is perfect.
 * Scores therefore are not comparable across queries, and a fixed relevance
 * cut-off on top of them will not behave the way you expect.
 */
export function weightedScoreFusion(
  lists: Record<string, RankedHit[]>,
  options: { weights?: Record<string, number>; rankWindowSize?: number } = {},
): FusedHit[] {
  const window = options.rankWindowSize ?? 50;
  const weights = options.weights ?? {};
  const fused = new Map<string, FusedHit>();

  for (const [retriever, hits] of Object.entries(lists)) {
    const weight = weights[retriever] ?? 1;
    if (weight === 0) continue;

    const windowed = hits.slice(0, window);
    const scores = windowed.map((h) => h.score);
    const min = Math.min(...scores);
    const max = Math.max(...scores);
    const span = max - min;

    windowed.forEach((hit, index) => {
      // A flat list (span 0) would divide by zero; treat every hit as equal.
      const normalised = span === 0 ? 1 : (hit.score - min) / span;
      const contribution = weight * normalised;

      const existing = fused.get(hit.id);
      if (existing) {
        existing.score += contribution;
        existing.source ??= hit.source;
        existing.contributions[retriever] = { rank: index + 1, score: hit.score, contribution };
      } else {
        fused.set(hit.id, {
          id: hit.id,
          score: contribution,
          source: hit.source,
          contributions: {
            [retriever]: { rank: index + 1, score: hit.score, contribution },
          },
        });
      }
    });
  }

  return [...fused.values()].sort((a, b) => b.score - a.score || a.id.localeCompare(b.id));
}
