import { Inject, Injectable, Logger } from '@nestjs/common';
import { createHash } from 'node:crypto';
import type { Client } from '@elastic/elasticsearch';
import { config } from '../config';
import { ES_CLIENT } from '../elasticsearch/es-client';
import { buildEmbeddingText } from '../elasticsearch/index-mapping';
import { EmbeddingService } from '../embeddings/embedding.service';

export interface SourceDocument {
  id: string;
  sku: string;
  title: string;
  description: string;
  brand: string;
  category: string;
  tags: string[];
  price: number;
  currency: string;
  status: string;
  visibility: string;
  rating?: number;
  createdAt?: string;
}

export interface BulkResult {
  indexed: number;
  skipped: number;
  failed: Array<{ id: string; reason: string }>;
  embedMs: number;
  bulkMs: number;
}

@Injectable()
export class IndexingService {
  private readonly logger = new Logger(IndexingService.name);

  constructor(
    @Inject(ES_CLIENT) private readonly es: Client,
    @Inject(EmbeddingService) private readonly embeddings: EmbeddingService,
  ) {}

  /**
   * Index a batch of documents.
   *
   * Two properties matter more than throughput here:
   *
   *  - **Idempotency.** The document id is the Elasticsearch `_id`, so
   *    replaying the same event twice produces the same index state. Queues
   *    deliver at least once; assume you will see duplicates.
   *
   *  - **Skipping unchanged embeddings.** Most updates touch price or stock,
   *    not prose. Hashing the embedded text means a price change costs an
   *    index write and zero GPU seconds, which on a large catalogue is the
   *    difference between a cheap pipeline and an expensive one.
   */
  async indexDocuments(
    docs: SourceDocument[],
    options: { index?: string; force?: boolean } = {},
  ): Promise<BulkResult> {
    const index = options.index ?? config.elasticsearch.alias;
    const failed: BulkResult['failed'] = [];

    const existing = options.force ? new Map() : await this.fetchEmbeddingHashes(index, docs);

    const needsEmbedding: SourceDocument[] = [];
    const texts: string[] = [];
    const hashes = new Map<string, string>();

    for (const doc of docs) {
      const text = buildEmbeddingText(doc);
      const hash = sha1(`${config.embedding.version}:${text}`);
      hashes.set(doc.id, hash);

      if (existing.get(doc.id) !== hash) {
        needsEmbedding.push(doc);
        texts.push(text);
      }
    }

    const t0 = Date.now();
    const vectors = texts.length ? await this.embeddings.embedDocuments(texts) : [];
    const embedMs = Date.now() - t0;

    const vectorById = new Map<string, number[]>();
    needsEmbedding.forEach((doc, i) => vectorById.set(doc.id, vectors[i]));

    const operations: any[] = [];
    for (const doc of docs) {
      const vector = vectorById.get(doc.id);
      // Unchanged prose: leave the stored vector alone, update everything else.
      const body: Record<string, unknown> = {
        ...doc,
        rating: doc.rating ?? null,
        createdAt: doc.createdAt ?? new Date().toISOString().slice(0, 10),
        embeddingModel: config.embedding.model,
        embeddingVersion: config.embedding.version,
        embeddingSourceHash: hashes.get(doc.id),
        indexedAt: new Date().toISOString(),
      };
      if (vector) body.embedding = vector;

      operations.push({ index: { _index: index, _id: doc.id } });
      operations.push(body);
    }

    const t1 = Date.now();
    const res: any = await this.es.bulk({ operations, refresh: false });
    const bulkMs = Date.now() - t1;

    if (res.errors) {
      for (const item of res.items ?? []) {
        const op = item.index ?? item.update ?? item.create;
        if (op?.error) failed.push({ id: op._id, reason: op.error.reason ?? op.error.type });
      }
    }

    return {
      indexed: docs.length - failed.length,
      skipped: docs.length - needsEmbedding.length,
      failed,
      embedMs,
      bulkMs,
    };
  }

  /**
   * Deletes must propagate. A document removed from the database but left in
   * the index is worse than a missing one: it is a result the user can click
   * and that 404s, or worse, one they should no longer be allowed to see.
   */
  async deleteDocument(id: string, index = config.elasticsearch.alias): Promise<void> {
    await this.es.delete({ index, id }, { ignore: [404] });
  }

  private async fetchEmbeddingHashes(
    index: string,
    docs: SourceDocument[],
  ): Promise<Map<string, string>> {
    const map = new Map<string, string>();
    if (!docs.length) return map;

    try {
      const res: any = await this.es.mget({
        index,
        ids: docs.map((d) => d.id),
        _source: ['embeddingSourceHash'],
      });
      for (const doc of res.docs ?? []) {
        if (doc.found) map.set(doc._id, doc._source?.embeddingSourceHash);
      }
    } catch {
      // Index does not exist yet, or is unreachable. Embed everything.
    }
    return map;
  }
}

function sha1(text: string): string {
  return createHash('sha1').update(text).digest('hex');
}
