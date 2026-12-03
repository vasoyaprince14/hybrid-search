import { Injectable, Logger } from '@nestjs/common';

/**
 * Cross-encoder reranking.
 *
 * The difference from the bi-encoder used for retrieval is structural, not a
 * matter of degree. A bi-encoder embeds the query and the document separately
 * and compares two fixed vectors — which is what makes precomputing document
 * embeddings possible at all. A cross-encoder feeds the query and the document
 * through the network *together*, so every query token can attend to every
 * document token. It is far more accurate and completely unindexable: you
 * cannot precompute anything, and cost is linear in the number of documents
 * scored.
 *
 * That is the whole reason for the two-stage shape. Retrieval is cheap and
 * broad; reranking is expensive and narrow. Rerank 25 candidates, not 25,000.
 */
@Injectable()
export class RerankerService {
  private readonly logger = new Logger(RerankerService.name);
  private tokenizer: any;
  private model: any;
  private ready: Promise<void> | null = null;

  constructor(private readonly modelId = 'Xenova/ms-marco-MiniLM-L-6-v2') {}

  init(): Promise<void> {
    this.ready ??= (async () => {
      const t0 = Date.now();
      const { AutoTokenizer, AutoModelForSequenceClassification } = await import(
        '@huggingface/transformers'
      );
      this.tokenizer = await AutoTokenizer.from_pretrained(this.modelId);
      this.model = await AutoModelForSequenceClassification.from_pretrained(this.modelId);
      this.logger.log(`Loaded reranker ${this.modelId} in ${Date.now() - t0}ms`);
    })();
    return this.ready;
  }

  /**
   * Scores every (query, document) pair and returns them in descending order.
   * `documents` should already be the top-N from retrieval.
   */
  async rerank<T extends { id: string }>(
    query: string,
    documents: Array<T & { text: string }>,
    topN = 25,
  ): Promise<Array<T & { rerankScore: number }>> {
    await this.init();
    if (!documents.length) return [];

    const candidates = documents.slice(0, topN);

    const inputs = await this.tokenizer(
      candidates.map(() => query),
      {
        text_pair: candidates.map((d) => d.text),
        padding: true,
        truncation: true,
        max_length: 512,
      },
    );

    const { logits } = await this.model(inputs);
    const raw: number[] = logits.tolist().map((row: number[]) => row[0]);

    return candidates
      .map((doc, i) => ({ ...doc, rerankScore: raw[i] }))
      .sort((a, b) => b.rerankScore - a.rerankScore);
  }
}
