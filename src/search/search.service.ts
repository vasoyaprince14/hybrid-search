import { Inject, Injectable, Logger } from '@nestjs/common';
import type { Client } from '@elastic/elasticsearch';
import { config } from '../config';
import { ES_CLIENT } from '../elasticsearch/es-client';
import { EmbeddingService, EmbeddingUnavailableError } from '../embeddings/embedding.service';
import { parseQuery, weightsFor, type ParsedQuery } from './query-understanding';
import {
  buildFilters,
  buildLexicalQuery,
  buildVectorQuery,
  type SearchFilters,
} from './retrievers';
import { reciprocalRankFusion, weightedScoreFusion, type RankedHit, type FusedHit } from './fusion';

export type SearchMode = 'bm25' | 'vector' | 'hybrid' | 'hybrid-weighted';

export interface SearchRequest {
  q: string;
  mode?: SearchMode;
  size?: number;
  from?: number;
  filters: SearchFilters;
  /** Returns per-retriever ranks and contributions on every hit. */
  explain?: boolean;
}

export interface SearchResponse {
  query: { original: string; normalised: string; strategy: string };
  appliedFilters: Record<string, unknown>;
  mode: SearchMode;
  total: number;
  /** True when the vector branch failed and results are lexical-only. */
  degraded: boolean;
  degradedReason?: string;
  timings: Record<string, number>;
  hits: Array<{
    id: string;
    score: number;
    source?: Record<string, unknown>;
    explanation?: FusedHit['contributions'];
  }>;
}

@Injectable()
export class SearchService {
  private readonly logger = new Logger(SearchService.name);

  constructor(
    @Inject(ES_CLIENT) private readonly es: Client,
    @Inject(EmbeddingService) private readonly embeddings: EmbeddingService,
  ) {}

  async search(request: SearchRequest): Promise<SearchResponse> {
    const started = Date.now();
    const timings: Record<string, number> = {};

    const size = Math.min(request.size ?? config.search.defaultSize, config.search.maxSize);
    const from = request.from ?? 0;
    const parsed = parseQuery(request.q);

    // One compiled filter set, used by every retriever. See retrievers.ts.
    const filterClauses = buildFilters(request.filters, parsed.inferredFilters);

    let mode = request.mode ?? 'hybrid';
    // A bare SKU gets lexical retrieval regardless of the requested mode.
    if (parsed.strategy === 'lexical' && mode === 'hybrid') mode = 'bm25';

    let degraded = false;
    let degradedReason: string | undefined;

    // ---- Query embedding, with a fallback that keeps search working --------
    let queryVector: number[] | null = null;
    if (mode !== 'bm25') {
      const t0 = Date.now();
      try {
        queryVector = await withTimeout(
          this.embeddings.embedQuery(parsed.text),
          config.embedding.timeoutMs,
        );
      } catch (error) {
        /**
         * The embedding provider being down must not take search down with it.
         * BM25 alone is a worse search engine; it is an enormously better
         * outcome than a 500.
         */
        degraded = true;
        degradedReason =
          error instanceof EmbeddingUnavailableError
            ? 'embedding_provider_unavailable'
            : 'embedding_timeout';
        this.logger.warn(`Falling back to lexical-only: ${degradedReason}`);
        mode = 'bm25';
      }
      timings.embedMs = Date.now() - t0;
    }

    // ---- Retrieval ---------------------------------------------------------
    const window = Math.max(config.search.rankWindowSize, from + size);
    const t1 = Date.now();

    const lists: Record<string, RankedHit[]> = {};

    if (mode === 'bm25') {
      lists.lexical = await this.runSearch(buildLexicalQuery(parsed, filterClauses, window));
    } else if (mode === 'vector') {
      lists.vector = await this.runSearch(buildVectorQuery(queryVector!, filterClauses, window));
    } else {
      /**
       * Both retrievers in a single msearch. They are independent, so running
       * them sequentially would add one full round trip of latency for nothing.
       */
      const [lexical, vector] = await this.runMultiSearch([
        buildLexicalQuery(parsed, filterClauses, window),
        buildVectorQuery(queryVector!, filterClauses, window),
      ]);
      lists.lexical = lexical;
      lists.vector = vector;
    }
    timings.retrievalMs = Date.now() - t1;

    // ---- Fusion ------------------------------------------------------------
    const t2 = Date.now();
    let fused: FusedHit[];

    if (mode === 'hybrid') {
      fused = reciprocalRankFusion(lists, {
        rankConstant: config.search.rankConstant,
        rankWindowSize: config.search.rankWindowSize,
      });
    } else if (mode === 'hybrid-weighted') {
      fused = weightedScoreFusion(lists, {
        weights: weightsFor(parsed),
        rankWindowSize: config.search.rankWindowSize,
      });
    } else {
      // Single retriever: nothing to fuse, keep the native ordering and scores.
      const only = Object.entries(lists)[0];
      fused = (only?.[1] ?? []).map((hit, i) => ({
        id: hit.id,
        score: hit.score,
        source: hit.source,
        contributions: { [only[0]]: { rank: i + 1, score: hit.score, contribution: hit.score } },
      }));
    }
    timings.fusionMs = Date.now() - t2;
    timings.totalMs = Date.now() - started;

    const page = fused.slice(from, from + size);

    return {
      query: { original: parsed.original, normalised: parsed.text, strategy: parsed.strategy },
      appliedFilters: {
        ...request.filters,
        inferred: parsed.inferredFilters,
      },
      mode,
      total: fused.length,
      degraded,
      degradedReason,
      timings,
      hits: page.map((hit) => ({
        id: hit.id,
        score: Number(hit.score.toFixed(6)),
        source: hit.source,
        ...(request.explain ? { explanation: hit.contributions } : {}),
      })),
    };
  }

  private async runSearch(body: object): Promise<RankedHit[]> {
    const res: any = await this.es.search({
      index: config.elasticsearch.alias,
      ...(body as any),
    });
    return toRankedHits(res.hits?.hits ?? []);
  }

  private async runMultiSearch(bodies: object[]): Promise<RankedHit[][]> {
    const searches: any[] = [];
    for (const body of bodies) {
      searches.push({ index: config.elasticsearch.alias });
      searches.push(body);
    }
    const res: any = await this.es.msearch({ searches });
    return (res.responses ?? []).map((r: any) => {
      if (r.error) {
        this.logger.error(`msearch branch failed: ${JSON.stringify(r.error?.type)}`);
        return [];
      }
      return toRankedHits(r.hits?.hits ?? []);
    });
  }
}

function toRankedHits(hits: any[]): RankedHit[] {
  return hits.map((h) => ({
    id: h._source?.id ?? h._id,
    score: h._score ?? 0,
    source: h._source,
  }));
}

function withTimeout<T>(promise: Promise<T>, ms: number): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error(`timeout after ${ms}ms`)), ms);
    promise.then(
      (value) => {
        clearTimeout(timer);
        resolve(value);
      },
      (error) => {
        clearTimeout(timer);
        reject(error);
      },
    );
  });
}
