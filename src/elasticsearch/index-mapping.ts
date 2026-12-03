import { config } from '../config';

/**
 * The index definition, with a note on why each field is shaped the way it is.
 *
 * The single most consequential decision in this file is that `title` and
 * `description` are analysed `text` fields AND the embedding lives on the same
 * document. One document, two representations. That is what makes it possible
 * to run lexical and vector retrieval over an identical candidate set with
 * identical filters.
 */
export const productIndexSettings = {
  settings: {
    number_of_shards: 1,
    number_of_replicas: 0,
    analysis: {
      filter: {
        // Domain vocabulary. Synonyms are applied at search time only: changing
        // this list then requires no reindex, just an index close/open.
        domain_synonyms: {
          type: 'synonym_graph',
          synonyms: [
            'laptop, notebook, machine',
            'display, monitor, screen',
            'headphones, headset, cans',
            'ssd, solid state drive',
            'ram, memory',
            'gpu, graphics card',
            'keyboard, keeb',
            'wifi, wi-fi, wireless network',
          ],
        },
        english_stemmer: { type: 'stemmer', language: 'english' },
        english_stop: { type: 'stop', stopwords: '_english_' },
      },
      analyzer: {
        // Indexing: fold case and accents, stem. No synonyms here.
        product_index_analyzer: {
          type: 'custom',
          tokenizer: 'standard',
          filter: ['lowercase', 'asciifolding', 'english_stop', 'english_stemmer'],
        },
        // Searching: same pipeline plus synonym expansion.
        product_search_analyzer: {
          type: 'custom',
          tokenizer: 'standard',
          filter: [
            'lowercase',
            'asciifolding',
            'domain_synonyms',
            'english_stop',
            'english_stemmer',
          ],
        },
        /**
         * SKUs and model numbers must NOT be stemmed or split on hyphens in a
         * way that loses the identifier. `AX-2200` has to survive as something
         * matchable. Keyword tokenizer + lowercase keeps it intact while still
         * being case-insensitive.
         */
        identifier_analyzer: {
          type: 'custom',
          tokenizer: 'keyword',
          filter: ['lowercase'],
        },
      },
    },
  },

  mappings: {
    // Reject documents with unexpected fields rather than silently mapping them.
    dynamic: 'strict' as const,
    properties: {
      id: { type: 'keyword' },

      /**
       * SKU gets three representations because three different query shapes hit it:
       *  - `sku`            exact term lookup and filtering
       *  - `sku.normalized` the whole identifier, case-insensitive ("ax-2200")
       *  - `sku.tokens`     split on hyphens so "AX 2200" and "2200" still match
       */
      sku: {
        type: 'keyword',
        fields: {
          normalized: { type: 'text', analyzer: 'identifier_analyzer' },
          tokens: { type: 'text', analyzer: 'standard' },
        },
      },

      title: {
        type: 'text',
        analyzer: 'product_index_analyzer',
        search_analyzer: 'product_search_analyzer',
        fields: {
          // Un-stemmed copy, used for phrase matching where exact wording matters.
          exact: { type: 'text', analyzer: 'standard' },
          // For sorting and aggregations, never for relevance.
          keyword: { type: 'keyword', ignore_above: 256 },
        },
      },

      description: {
        type: 'text',
        analyzer: 'product_index_analyzer',
        search_analyzer: 'product_search_analyzer',
      },

      brand: { type: 'keyword' },
      category: { type: 'keyword' },
      tags: { type: 'keyword' },

      price: { type: 'integer' },
      currency: { type: 'keyword' },
      rating: { type: 'half_float' },

      // Filter fields. Applied inside both retrievers, never after fusion.
      status: { type: 'keyword' },
      visibility: { type: 'keyword' },
      createdAt: { type: 'date' },

      /**
       * The dense vector. `index: true` builds the HNSW graph that makes ANN
       * search possible; without it you only get exact brute-force scoring.
       *
       * `similarity: cosine` matches how all-MiniLM-L6-v2 was trained. Because
       * that model already L2-normalises its output, `dot_product` would give
       * identical ranking and be marginally cheaper — cosine is kept here
       * because it stays correct if someone swaps in a non-normalised model.
       */
      embedding: {
        type: 'dense_vector',
        dims: config.embedding.dimensions,
        index: true,
        similarity: 'cosine',
        index_options: {
          type: 'hnsw',
          m: 16,
          ef_construction: 100,
        },
      },

      /**
       * Which model produced `embedding`. Without this field you cannot tell a
       * half-migrated index from a healthy one, and you cannot run a staged
       * model rollout at all.
       */
      embeddingModel: { type: 'keyword' },
      embeddingVersion: { type: 'keyword' },
      /** Hash of the text that was embedded, so re-embedding can be skipped. */
      embeddingSourceHash: { type: 'keyword' },
      indexedAt: { type: 'date' },
    },
  },
};

/**
 * The exact text that gets embedded.
 *
 * This matters more than most people expect. The embedding sees only what you
 * put here, so a field left out of this string is invisible to semantic
 * retrieval no matter how well it is mapped above. Keep it stable: changing
 * this function invalidates every stored vector just as surely as changing the
 * model does, which is why its output is hashed into `embeddingSourceHash`.
 */
export function buildEmbeddingText(doc: {
  title: string;
  category: string;
  tags: string[];
  description: string;
}): string {
  return [
    doc.title,
    `Category: ${doc.category}`,
    `Tags: ${doc.tags.join(', ')}`,
    doc.description,
  ].join('\n');
}
