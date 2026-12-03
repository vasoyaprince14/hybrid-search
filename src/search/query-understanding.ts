/**
 * Query understanding.
 *
 * The governing rule here: this layer may *add* structure, and it may change
 * how we retrieve, but it must never quietly replace what the user asked for.
 * Anything it infers is returned alongside the original text so the API can
 * show the user what was applied and let them undo it.
 */

export type RetrievalStrategy = 'lexical' | 'semantic' | 'hybrid';

export interface ParsedQuery {
  /** Exactly what the user typed, untouched. */
  original: string;
  /** Whitespace-normalised text with recognised filter phrases removed. */
  text: string;
  strategy: RetrievalStrategy;
  /** Filters the system inferred. Always surfaced back to the user. */
  inferredFilters: InferredFilters;
  signals: {
    looksLikeIdentifier: boolean;
    tokenCount: number;
    isNaturalLanguage: boolean;
  };
}

export interface InferredFilters {
  maxPrice?: number;
  minPrice?: number;
  category?: string;
}

/**
 * Identifier shapes: AX-2200, LF14-2200R, TK87-BR, DK-TB-14.
 * Two or more character classes mixed, or an explicit hyphenated code.
 */
const IDENTIFIER_PATTERN = /^[a-z]{1,6}[-_]?\d{1,6}[a-z0-9-]*$|^[a-z]{1,4}-[a-z0-9]{1,6}-?\d*$/i;

/** Tokens that signal the user is describing a need rather than naming a thing. */
const NATURAL_LANGUAGE_MARKERS = new Set([
  'for', 'my', 'me', 'i', 'that', 'which', 'with', 'without', 'under', 'over',
  'something', 'anything', 'best', 'good', 'help', 'need', 'want', 'can',
  'how', 'what', 'why', 'to', 'from', 'all', 'day', 'at', 'in', 'on',
]);

const CATEGORY_HINTS: Record<string, string> = {
  laptop: 'laptops', laptops: 'laptops', notebook: 'laptops',
  monitor: 'monitors', monitors: 'monitors', display: 'monitors', screen: 'monitors',
  keyboard: 'keyboards', keyboards: 'keyboards',
  mouse: 'mice', mice: 'mice',
  headphones: 'audio', headset: 'audio', microphone: 'audio', mic: 'audio',
  ssd: 'storage', drive: 'storage', nas: 'storage',
  router: 'networking', wifi: 'networking',
  chair: 'furniture', desk: 'furniture',
};

export function parseQuery(raw: string): ParsedQuery {
  const original = raw;
  let text = raw.trim().replace(/\s+/g, ' ');

  const inferredFilters: InferredFilters = {};

  // "under 40000", "below ₹3,000", "less than 50k"
  const maxPrice = /\b(?:under|below|less than|upto|up to|cheaper than)\s*₹?\s*([\d,]+)\s*(k)?\b/i;
  const maxMatch = text.match(maxPrice);
  if (maxMatch) {
    const value = Number(maxMatch[1].replace(/,/g, ''));
    inferredFilters.maxPrice = maxMatch[2] ? value * 1000 : value;
    text = text.replace(maxMatch[0], ' ').trim();
  }

  const minPrice = /\b(?:over|above|more than|at least)\s*₹?\s*([\d,]+)\s*(k)?\b/i;
  const minMatch = text.match(minPrice);
  if (minMatch) {
    const value = Number(minMatch[1].replace(/,/g, ''));
    inferredFilters.minPrice = minMatch[2] ? value * 1000 : value;
    text = text.replace(minMatch[0], ' ').trim();
  }

  text = text.replace(/\s+/g, ' ').trim();

  const tokens = text.toLowerCase().split(/\s+/).filter(Boolean);
  const tokenCount = tokens.length;

  // A single token that looks like a part number is treated as an identifier.
  const looksLikeIdentifier =
    tokenCount <= 2 && tokens.some((t) => IDENTIFIER_PATTERN.test(t) && /\d/.test(t));

  const naturalMarkers = tokens.filter((t) => NATURAL_LANGUAGE_MARKERS.has(t)).length;
  const isNaturalLanguage = tokenCount >= 4 && naturalMarkers >= 1;

  /**
   * Category inference is deliberately NOT turned into a hard filter. A user
   * typing "mouse" probably wants mice, but a hard category filter would hide
   * the mouse pad and the graphics tablet, and would be flatly wrong for a
   * polysemous word like "arm". It is exposed as a hint for optional boosting.
   */
  for (const token of tokens) {
    if (CATEGORY_HINTS[token]) {
      inferredFilters.category = CATEGORY_HINTS[token];
      break;
    }
  }

  return {
    original,
    text,
    strategy: chooseStrategy({ looksLikeIdentifier, isNaturalLanguage, tokenCount }),
    inferredFilters,
    signals: { looksLikeIdentifier, tokenCount, isNaturalLanguage },
  };
}

/**
 * Picking a retrieval strategy per query.
 *
 * Running an embedding model costs latency and money on every single search.
 * For a bare part number it buys nothing — the answer is an exact string match
 * and the nearest semantic neighbours of a random alphanumeric token are noise.
 * Skipping it there is both faster and more accurate.
 */
function chooseStrategy(signals: {
  looksLikeIdentifier: boolean;
  isNaturalLanguage: boolean;
  tokenCount: number;
}): RetrievalStrategy {
  if (signals.looksLikeIdentifier) return 'lexical';
  return 'hybrid';
}

/**
 * Per-query fusion weights.
 *
 * These numbers are NOT defaults to copy. They were read off a weight sweep
 * against this repository's evaluation set (`npx tsx scripts/sweep-fusion.ts`),
 * where NDCG@10 rose monotonically with the vector weight on every query type
 * except exact identifiers — on which it peaked and then fell away.
 *
 * Your corpus will produce a different curve. The transferable part is the
 * method and the shape of the answer: one global weight is the wrong knob,
 * because the retriever that should win depends on the kind of query being
 * asked, not on the index.
 */
export function weightsFor(parsed: ParsedQuery): Record<string, number> {
  // A part number is a string-matching problem. Semantic neighbours of an
  // alphanumeric token are noise, and the sweep agrees: letting the vector
  // retriever vote at all on these queries made them worse.
  if (parsed.signals.looksLikeIdentifier) return { lexical: 1, vector: 0 };

  // Everywhere else the dense retriever is the stronger signal on this corpus.
  // The residual lexical weight is what keeps an exact model name or spec
  // string from being washed out by topical similarity.
  return { lexical: 0.1, vector: 0.9 };
}
