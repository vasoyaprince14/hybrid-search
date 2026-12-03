import { config } from '../config';
import type { ParsedQuery, InferredFilters } from './query-understanding';

/**
 * Search-time filters. These come from two places — what the caller asked for
 * and what the system is obliged to enforce — and the distinction matters.
 */
export interface SearchFilters {
  category?: string;
  brand?: string;
  minPrice?: number;
  maxPrice?: number;
  /**
   * Non-negotiable. Set by the API from the authenticated principal, never
   * from request input.
   */
  visibility: string[];
  status?: string[];
}

/**
 * Filters are compiled once and handed to BOTH retrievers.
 *
 * This is the part that is easy to get wrong. If you filter the lexical branch
 * in Elasticsearch but filter the vector branch in application code after the
 * fact, you get two failures at once: result counts collapse unpredictably
 * (ANN returned k documents, you then threw half of them away, and there is no
 * mechanism to go back for more), and for a moment the application held
 * documents the user is not allowed to see. Only one of those is a relevance
 * bug. The other is a data leak.
 */
export function buildFilters(filters: SearchFilters, inferred: InferredFilters = {}): object[] {
  const clauses: object[] = [
    { terms: { visibility: filters.visibility } },
    { terms: { status: filters.status ?? ['active'] } },
  ];

  const category = filters.category;
  if (category) clauses.push({ term: { category } });
  if (filters.brand) clauses.push({ term: { brand: filters.brand } });

  const min = filters.minPrice ?? inferred.minPrice;
  const max = filters.maxPrice ?? inferred.maxPrice;
  if (min !== undefined || max !== undefined) {
    clauses.push({
      range: {
        price: {
          ...(min !== undefined ? { gte: min } : {}),
          ...(max !== undefined ? { lte: max } : {}),
        },
      },
    });
  }

  return clauses;
}

/**
 * BM25 retrieval.
 *
 * Three ideas are stacked here, in increasing order of specificity:
 *
 *  1. `multi_match` with `best_fields` and field boosts. Title is worth more
 *     than description because a term appearing in a product's name is a much
 *     stronger signal of aboutness than the same term buried in a paragraph.
 *
 *  2. A phrase clause on the un-stemmed `title.exact` subfield. "Clarity 34
 *     ultrawide" matching as a contiguous phrase deserves more credit than the
 *     same three words scattered across a document.
 *
 *  3. Identifier clauses. These carry a deliberately large boost. A user who
 *     types a SKU wants that SKU, and no amount of semantic similarity should
 *     be able to displace it.
 *
 * Fuzziness is applied only to the general text clause, and only via AUTO, so
 * short tokens are matched exactly. Fuzzy matching on a part number turns
 * `AX-2200` into a match for `AX-2210`, which is a different product.
 */
export function buildLexicalQuery(parsed: ParsedQuery, filterClauses: object[], size: number) {
  const text = parsed.text;

  return {
    size,
    query: {
      bool: {
        // `filter` is query context's cheaper sibling: no scoring, and cacheable.
        filter: filterClauses,
        minimum_should_match: 1,
        should: [
          {
            multi_match: {
              query: text,
              type: 'best_fields' as const,
              fields: ['title^3', 'description', 'tags^2', 'brand^2', 'sku.tokens^2'],
              fuzziness: 'AUTO',
              prefix_length: 2,
              max_expansions: 20,
            },
          },
          {
            multi_match: {
              query: text,
              type: 'phrase' as const,
              fields: ['title.exact^4', 'description^2'],
              slop: 1,
              boost: 2,
            },
          },
          // Whole-string identifier match: "ax-2200" -> AX-2200.
          {
            match: {
              'sku.normalized': { query: text.toLowerCase(), boost: 12 },
            },
          },
          // Exact keyword hit on an uppercased SKU.
          {
            term: { sku: { value: text.toUpperCase(), boost: 15 } },
          },
        ],
      },
    },
    _source: LEXICAL_SOURCE_FIELDS,
  };
}

/**
 * Vector retrieval.
 *
 * `k` is how many neighbours come back; `num_candidates` is how many the HNSW
 * graph inspects on the way there. The gap between them is the recall/latency
 * dial: candidates well above k means the approximate search is less likely to
 * miss a true neighbour, at the cost of visiting more nodes.
 *
 * The `filter` here is applied *during* the graph walk, not after it, which is
 * what keeps k meaningful under a restrictive filter.
 */
export function buildVectorQuery(queryVector: number[], filterClauses: object[], size: number) {
  return {
    size,
    knn: {
      field: 'embedding',
      query_vector: queryVector,
      k: size,
      num_candidates: Math.max(config.search.numCandidates, size * 2),
      filter: { bool: { filter: filterClauses } },
    },
    _source: LEXICAL_SOURCE_FIELDS,
  };
}

/**
 * Both retrievers in one `rrf` retriever, fused inside Elasticsearch.
 *
 * Kept alongside the application-side implementation so the repository can run
 * both and compare. Availability of the `rrf` retriever depends on your
 * Elasticsearch version and licence tier — see the article.
 */
export function buildNativeRrfQuery(
  parsed: ParsedQuery,
  queryVector: number[],
  filterClauses: object[],
  size: number,
) {
  return {
    size,
    retriever: {
      rrf: {
        retrievers: [
          { standard: { query: buildLexicalQuery(parsed, filterClauses, size).query } },
          {
            knn: {
              field: 'embedding',
              query_vector: queryVector,
              k: config.search.rankWindowSize,
              num_candidates: config.search.numCandidates,
              filter: { bool: { filter: filterClauses } },
            },
          },
        ],
        rank_constant: config.search.rankConstant,
        rank_window_size: config.search.rankWindowSize,
      },
    },
    _source: LEXICAL_SOURCE_FIELDS,
  };
}

/**
 * Never `_source: true` on an index with a dense_vector field. Returning a 384
 * float array per hit for 10 hits is ~15 KB of JSON that nothing reads, and it
 * is the single most common avoidable cost in a vector-enabled index.
 */
export const LEXICAL_SOURCE_FIELDS = [
  'id',
  'sku',
  'title',
  'description',
  'brand',
  'category',
  'tags',
  'price',
  'currency',
  'rating',
];
