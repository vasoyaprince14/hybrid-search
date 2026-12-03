/**
 * Information retrieval metrics.
 *
 * Two conventions are fixed here and used consistently everywhere:
 *
 *  - **Binary relevance** (Precision, Recall, MRR) treats a document as
 *    relevant when its graded judgement is >= 2, i.e. "strong alternative" or
 *    "ideal". Grade-1 "marginal" documents count as non-relevant. This is a
 *    deliberately strict threshold: a search engine that fills page one with
 *    tangentially related items is not doing its job, and a looser threshold
 *    would hide that.
 *
 *  - **Graded relevance** (NDCG) uses the full 0-3 scale with an exponential
 *    gain, so the difference between an ideal result and a merely acceptable
 *    one actually registers.
 */

export const RELEVANCE_THRESHOLD = 2;

export type Judgements = Record<string, number>;

export function precisionAtK(ranked: string[], judgements: Judgements, k: number): number {
  const top = ranked.slice(0, k);
  if (!top.length) return 0;
  const hits = top.filter((id) => (judgements[id] ?? 0) >= RELEVANCE_THRESHOLD).length;
  return hits / k;
}

export function recallAtK(ranked: string[], judgements: Judgements, k: number): number {
  const relevant = Object.values(judgements).filter((g) => g >= RELEVANCE_THRESHOLD).length;
  if (relevant === 0) return 0;
  const hits = ranked
    .slice(0, k)
    .filter((id) => (judgements[id] ?? 0) >= RELEVANCE_THRESHOLD).length;
  return hits / relevant;
}

/**
 * Reciprocal rank of the first relevant result. Answers "how far down did the
 * user have to look?", which is often what they actually feel.
 */
export function reciprocalRank(ranked: string[], judgements: Judgements, k = 10): number {
  for (let i = 0; i < Math.min(ranked.length, k); i++) {
    if ((judgements[ranked[i]] ?? 0) >= RELEVANCE_THRESHOLD) return 1 / (i + 1);
  }
  return 0;
}

/** Exponential gain: an ideal (3) result is worth far more than a marginal (1). */
function gain(grade: number): number {
  return Math.pow(2, grade) - 1;
}

/**
 * Normalised Discounted Cumulative Gain.
 *
 * The one metric here that is sensitive to *ordering among relevant results*,
 * not just membership of the top K. Two systems can have identical Precision@10
 * and very different NDCG if one puts the best answer first and the other puts
 * it ninth.
 */
export function ndcgAtK(ranked: string[], judgements: Judgements, k: number): number {
  const dcg = ranked
    .slice(0, k)
    .reduce((sum, id, i) => sum + gain(judgements[id] ?? 0) / Math.log2(i + 2), 0);

  const ideal = Object.values(judgements)
    .sort((a, b) => b - a)
    .slice(0, k)
    .reduce((sum, grade, i) => sum + gain(grade) / Math.log2(i + 2), 0);

  return ideal === 0 ? 0 : dcg / ideal;
}

export function mean(values: number[]): number {
  return values.length ? values.reduce((a, b) => a + b, 0) / values.length : 0;
}

export function percentile(values: number[], p: number): number {
  if (!values.length) return 0;
  const sorted = [...values].sort((a, b) => a - b);
  const index = Math.min(sorted.length - 1, Math.ceil((p / 100) * sorted.length) - 1);
  return sorted[Math.max(0, index)];
}
