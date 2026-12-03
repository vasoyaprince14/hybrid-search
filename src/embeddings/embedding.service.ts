import { Injectable, Logger, OnModuleInit } from '@nestjs/common';
import { config } from '../config';

export class EmbeddingUnavailableError extends Error {
  constructor(cause: unknown) {
    super(`Embedding generation failed: ${(cause as Error)?.message ?? cause}`);
    this.name = 'EmbeddingUnavailableError';
  }
}

/**
 * Generates dense vectors.
 *
 * The demo runs the model in-process so the repository is reproducible with no
 * API key. In production this is almost always a separate service or a hosted
 * API, for three reasons: the model is a different scaling unit from the API,
 * GPU hosts are expensive to keep idle, and you want to swap models without
 * redeploying the search service.
 *
 * Whatever sits behind it, the contract that matters is this one:
 *   - `embedQuery` is on the hot path and must have a timeout and a fallback
 *   - `embedDocuments` is batch work and may be slow
 * Those are genuinely different availability requirements.
 */
@Injectable()
export class EmbeddingService implements OnModuleInit {
  private readonly logger = new Logger(EmbeddingService.name);
  private extractor: any;
  private ready: Promise<void> | null = null;

  /** Query embeddings are cached: real traffic is extremely head-heavy. */
  private readonly cache = new Map<string, number[]>();
  private hits = 0;
  private misses = 0;

  async onModuleInit(): Promise<void> {
    await this.init();
  }

  init(): Promise<void> {
    this.ready ??= (async () => {
      const t0 = Date.now();
      // Dynamic import: the library is ESM-only.
      const { pipeline, env } = await import('@huggingface/transformers');
      env.allowLocalModels = true;
      this.extractor = await pipeline('feature-extraction', config.embedding.model);
      this.logger.log(`Loaded ${config.embedding.model} in ${Date.now() - t0}ms`);
    })();
    return this.ready;
  }

  get modelId(): string {
    return config.embedding.model;
  }

  get version(): string {
    return config.embedding.version;
  }

  cacheStats() {
    return { size: this.cache.size, hits: this.hits, misses: this.misses };
  }

  /**
   * Embed a user query. Cached, and the caller is expected to catch
   * EmbeddingUnavailableError and fall back to lexical-only retrieval.
   */
  async embedQuery(text: string): Promise<number[]> {
    const key = text.trim().toLowerCase();
    const cached = this.cache.get(key);
    if (cached) {
      this.hits++;
      return cached;
    }
    this.misses++;

    const [vector] = await this.embed([key]);

    // Naive LRU: evict the oldest insertion. Map preserves insertion order.
    if (this.cache.size >= config.embedding.queryCacheSize) {
      const oldest = this.cache.keys().next().value;
      if (oldest !== undefined) this.cache.delete(oldest);
    }
    this.cache.set(key, vector);
    return vector;
  }

  /** Embed documents at ingestion time, in batches. Not latency sensitive. */
  async embedDocuments(texts: string[], batchSize = 16): Promise<number[][]> {
    const out: number[][] = [];
    for (let i = 0; i < texts.length; i += batchSize) {
      out.push(...(await this.embed(texts.slice(i, i + batchSize))));
    }
    return out;
  }

  private async embed(texts: string[]): Promise<number[][]> {
    await this.init();
    try {
      // Mean pooling over token embeddings, then L2 normalisation so that
      // cosine similarity and dot product agree.
      const output = await this.extractor(texts, { pooling: 'mean', normalize: true });
      return output.tolist() as number[][];
    } catch (error) {
      throw new EmbeddingUnavailableError(error);
    }
  }
}
