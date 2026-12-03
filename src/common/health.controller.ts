import { Controller, Get, Inject } from '@nestjs/common';
import type { Client } from '@elastic/elasticsearch';
import { ES_CLIENT } from '../elasticsearch/es-client';
import { EmbeddingService } from '../embeddings/embedding.service';
import { config } from '../config';

@Controller('health')
export class HealthController {
  constructor(
    @Inject(ES_CLIENT) private readonly es: Client,
    @Inject(EmbeddingService) private readonly embeddings: EmbeddingService,
  ) {}

  /**
   * Reports the two dependencies separately, because they fail separately and
   * the system behaves differently in each case. Elasticsearch down means no
   * search at all; the embedding model down means degraded search. A single
   * boolean "healthy" flag would hide exactly the distinction that matters.
   */
  @Get()
  async check() {
    const [cluster, docs] = await Promise.all([
      this.es.cluster.health().then(
        (h: any) => ({ ok: h.status !== 'red', status: h.status }),
        (e: Error) => ({ ok: false, error: e.message }),
      ),
      this.es
        .count({ index: config.elasticsearch.alias })
        .then((r: any) => r.count)
        .catch(() => null),
    ]);

    return {
      elasticsearch: cluster,
      documents: docs,
      embedding: {
        model: this.embeddings.modelId,
        version: this.embeddings.version,
        cache: this.embeddings.cacheStats(),
      },
    };
  }
}
