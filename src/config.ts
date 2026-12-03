/**
 * Central configuration. Everything that differs between the demo and a real
 * deployment lives here so the rest of the code has no magic numbers in it.
 */
export const config = {
  elasticsearch: {
    node: process.env.ES_NODE ?? 'http://localhost:9200',
    /**
     * The alias the application reads and writes through. Physical indices are
     * named `products-v1`, `products-v2`, ... and the alias is repointed on
     * reindex, so a model change never requires an application deploy.
     */
    alias: process.env.ES_ALIAS ?? 'products',
    requestTimeoutMs: 1_500,
    maxRetries: 2,
  },

  embedding: {
    /**
     * all-MiniLM-L6-v2 produces 384-dimension, L2-normalised vectors. It is a
     * general-purpose English model: fast, small, and a reasonable default when
     * you have no labelled in-domain data to fine-tune on.
     */
    model: process.env.EMBEDDING_MODEL ?? 'Xenova/all-MiniLM-L6-v2',
    dimensions: 384,
    /**
     * Stamped onto every document. When this changes, documents embedded with
     * the old model are no longer comparable and must be reindexed.
     */
    version: process.env.EMBEDDING_VERSION ?? 'minilm-l6-v2@1',
    queryCacheSize: 1_000,
    timeoutMs: 800,
  },

  search: {
    defaultSize: 10,
    maxSize: 50,
    /** How deep each retriever goes before fusion. */
    rankWindowSize: 50,
    /** RRF's k. 60 is the value from the original paper and Elasticsearch's default. */
    rankConstant: 60,
    /** ANN breadth. Higher = better recall, more CPU. */
    numCandidates: 100,
  },
} as const;

export type AppConfig = typeof config;
