/**
 * The relevance experiment.
 *
 * Runs every retrieval strategy over the same graded query set against the same
 * index, and reports Precision@K, Recall@K, MRR and NDCG@K for each, overall
 * and broken down by query type.
 *
 *   npm run evaluate
 *
 * Writes results/evaluation.json and results/evaluation.md.
 */
import 'reflect-metadata';
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { Client } from '@elastic/elasticsearch';
import { config } from '../src/config';
import { EmbeddingService } from '../src/embeddings/embedding.service';
import { RerankerService } from '../src/search/reranker.service';
import { parseQuery, weightsFor } from '../src/search/query-understanding';
import {
  buildFilters,
  buildLexicalQuery,
  buildVectorQuery,
  buildNativeRrfQuery,
} from '../src/search/retrievers';
import { reciprocalRankFusion, weightedScoreFusion, type RankedHit } from '../src/search/fusion';
import {
  precisionAtK,
  recallAtK,
  reciprocalRank,
  ndcgAtK,
  mean,
  percentile,
  RELEVANCE_THRESHOLD,
} from './metrics';

const RESULTS_DIR = join(__dirname, '../results');
const K_DEEP = 50; // retrieval depth before fusion
const RERANK_N = 25; // how many candidates the cross-encoder sees

interface EvalQuery {
  id: string;
  query: string;
  type: string;
  notes: string;
  relevance: Record<string, number>;
}

type SystemName =
  | 'bm25'
  | 'vector'
  | 'hybrid-rrf'
  | 'hybrid-routed'
  | 'hybrid-linear'
  | 'hybrid-routed-reranked'
  | 'native-rrf';

async function main() {
  const es = new Client({ node: config.elasticsearch.node, requestTimeout: 30_000 });
  const embeddings = new EmbeddingService();
  const reranker = new RerankerService();

  const dataset = JSON.parse(readFileSync(join(__dirname, '../datasets/queries.json'), 'utf8'));
  const queries: EvalQuery[] = dataset.queries;

  console.log(`Loading models ...`);
  await embeddings.init();
  await reranker.init();

  // Does this cluster allow the native rrf retriever?
  const nativeRrfAvailable = await probeNativeRrf(es);
  console.log(`native rrf retriever available: ${nativeRrfAvailable}`);

  const filterClauses = buildFilters({ visibility: ['public'], status: ['active'] });

  const perQuery: any[] = [];
  const latency: Record<string, number[]> = {};

  for (const q of queries) {
    const parsed = parseQuery(q.query);

    // --- query embedding (shared by every vector-using system) -------------
    const tEmbed = Date.now();
    const vector = await embeddings.embedQuery(parsed.text);
    const embedMs = Date.now() - tEmbed;

    // --- the two base retrievers, run once and reused ----------------------
    const tLex = Date.now();
    const lexical = await runSearch(es, buildLexicalQuery(parsed, filterClauses, K_DEEP));
    const lexicalMs = Date.now() - tLex;

    const tVec = Date.now();
    const dense = await runSearch(es, buildVectorQuery(vector, filterClauses, K_DEEP));
    const vectorMs = Date.now() - tVec;

    const lists = { lexical, vector: dense };

    // --- the systems under test --------------------------------------------
    const rankings: Partial<Record<SystemName, string[]>> = {};
    const timings: Partial<Record<SystemName, number>> = {};

    rankings['bm25'] = lexical.map((h) => h.id);
    timings['bm25'] = lexicalMs;

    rankings['vector'] = dense.map((h) => h.id);
    timings['vector'] = embedMs + vectorMs;

    const tRrf = Date.now();
    const rrf = reciprocalRankFusion(lists, {
      rankConstant: config.search.rankConstant,
      rankWindowSize: config.search.rankWindowSize,
    });
    rankings['hybrid-rrf'] = rrf.map((h) => h.id);
    // Retrievers run concurrently in production, so charge the slower of the two.
    timings['hybrid-rrf'] = embedMs + Math.max(lexicalMs, vectorMs) + (Date.now() - tRrf);

    /**
     * Query-adaptive routing: the weights come from weightsFor(), which was
     * derived from the sweep rather than guessed.
     */
    const routed = reciprocalRankFusion(lists, {
      rankConstant: config.search.rankConstant,
      rankWindowSize: config.search.rankWindowSize,
      weights: weightsFor(parsed),
    });
    rankings['hybrid-routed'] = routed.map((h) => h.id);
    // An identifier query skips the embedding call entirely.
    timings['hybrid-routed'] = parsed.signals.looksLikeIdentifier
      ? lexicalMs
      : timings['hybrid-rrf'];

    const linear = weightedScoreFusion(lists, {
      weights: weightsFor(parsed),
      rankWindowSize: config.search.rankWindowSize,
    });
    rankings['hybrid-linear'] = linear.map((h) => h.id);
    timings['hybrid-linear'] = timings['hybrid-rrf'];

    // --- cross-encoder reranking over the fused candidates -----------------
    const tRerank = Date.now();
    const candidates = routed.slice(0, RERANK_N).map((hit) => ({
      id: hit.id,
      text: `${hit.source?.title ?? ''}\n${hit.source?.description ?? ''}`,
    }));
    const reranked = await reranker.rerank(parsed.text, candidates, RERANK_N);
    const rerankMs = Date.now() - tRerank;
    // Anything beyond the reranked window keeps its fused order.
    rankings['hybrid-routed-reranked'] = [
      ...reranked.map((h) => h.id),
      ...routed.slice(RERANK_N).map((h) => h.id),
    ];
    timings['hybrid-routed-reranked'] = (timings['hybrid-routed'] ?? 0) + rerankMs;

    // --- Elasticsearch's own RRF, for cross-validation ---------------------
    if (nativeRrfAvailable) {
      const tNative = Date.now();
      const native = await runSearch(
        es,
        buildNativeRrfQuery(parsed, vector, filterClauses, K_DEEP),
      );
      rankings['native-rrf'] = native.map((h) => h.id);
      timings['native-rrf'] = embedMs + (Date.now() - tNative);
    }

    for (const [system, ranked] of Object.entries(rankings) as [SystemName, string[]][]) {
      (latency[system] ??= []).push(timings[system] ?? 0);
    }

    perQuery.push({
      id: q.id,
      query: q.query,
      type: q.type,
      relevantCount: Object.values(q.relevance).filter((g) => g >= RELEVANCE_THRESHOLD).length,
      rankings,
      metrics: Object.fromEntries(
        (Object.entries(rankings) as [SystemName, string[]][]).map(([system, ranked]) => [
          system,
          scoreRanking(ranked, q.relevance),
        ]),
      ),
    });

    process.stdout.write('.');
  }
  console.log('\n');

  // ---- aggregate ----------------------------------------------------------
  const systems = Object.keys(perQuery[0].metrics) as SystemName[];
  const overall = systems.map((system) => ({
    system,
    ...aggregate(perQuery.map((r) => r.metrics[system])),
    meanLatencyMs: Number(mean(latency[system] ?? []).toFixed(1)),
    p95LatencyMs: Number(percentile(latency[system] ?? [], 95).toFixed(1)),
  }));

  const types = [...new Set(queries.map((q) => q.type))];
  const byType = types.map((type) => {
    const subset = perQuery.filter((r) => r.type === type);
    return {
      type,
      queries: subset.length,
      systems: Object.fromEntries(
        systems.map((s) => [s, aggregate(subset.map((r) => r.metrics[s]))]),
      ),
    };
  });

  // Agreement between our RRF and Elasticsearch's, as an implementation check.
  const rrfAgreement = nativeRrfAvailable
    ? mean(
        perQuery.map((r) =>
          topKOverlap(r.rankings['hybrid-rrf'] ?? [], r.rankings['native-rrf'] ?? [], 10),
        ),
      )
    : null;

  mkdirSync(RESULTS_DIR, { recursive: true });
  const output = {
    generatedAt: new Date().toISOString(),
    environment: {
      elasticsearch: (await es.info()).version.number,
      embeddingModel: config.embedding.model,
      rerankModel: 'Xenova/ms-marco-MiniLM-L-6-v2',
      documents: (await es.count({ index: config.elasticsearch.alias })).count,
      queries: queries.length,
      relevanceThreshold: RELEVANCE_THRESHOLD,
      retrievalDepth: K_DEEP,
      rerankDepth: RERANK_N,
      rankConstant: config.search.rankConstant,
      nativeRrfAvailable,
    },
    overall,
    byType,
    rrfAgreementTop10: rrfAgreement,
    perQuery,
  };

  writeFileSync(join(RESULTS_DIR, 'evaluation.json'), JSON.stringify(output, null, 2));
  writeFileSync(join(RESULTS_DIR, 'evaluation.md'), renderMarkdown(output));

  printTable(overall);
  if (rrfAgreement !== null) {
    console.log(`\nApp-side RRF vs Elasticsearch rrf retriever, top-10 overlap: ${(rrfAgreement * 100).toFixed(1)}%`);
  }
  console.log(`\nWrote ${join(RESULTS_DIR, 'evaluation.json')}`);
}

function scoreRanking(ranked: string[], judgements: Record<string, number>) {
  return {
    'p@5': precisionAtK(ranked, judgements, 5),
    'p@10': precisionAtK(ranked, judgements, 10),
    'r@10': recallAtK(ranked, judgements, 10),
    mrr: reciprocalRank(ranked, judgements, 10),
    'ndcg@10': ndcgAtK(ranked, judgements, 10),
    zeroResults: ranked.length === 0 ? 1 : 0,
    noRelevantInTop10: reciprocalRank(ranked, judgements, 10) === 0 ? 1 : 0,
  };
}

function aggregate(rows: Array<Record<string, number>>) {
  const keys = Object.keys(rows[0] ?? {});
  return Object.fromEntries(
    keys.map((k) => [k, Number(mean(rows.map((r) => r[k])).toFixed(4))]),
  ) as Record<string, number>;
}

function topKOverlap(a: string[], b: string[], k: number): number {
  const setB = new Set(b.slice(0, k));
  const common = a.slice(0, k).filter((id) => setB.has(id)).length;
  return k === 0 ? 0 : common / Math.min(k, Math.max(a.length, b.length) || k);
}

async function runSearch(es: Client, body: object): Promise<RankedHit[]> {
  const res: any = await es.search({ index: config.elasticsearch.alias, ...(body as any) });
  return (res.hits?.hits ?? []).map((h: any) => ({
    id: h._source?.id ?? h._id,
    score: h._score ?? 0,
    source: h._source,
  }));
}

async function probeNativeRrf(es: Client): Promise<boolean> {
  try {
    await es.search({
      index: config.elasticsearch.alias,
      size: 1,
      retriever: {
        rrf: {
          retrievers: [
            { standard: { query: { match_all: {} } } },
            { standard: { query: { match_all: {} } } },
          ],
        },
      },
    } as any);
    return true;
  } catch (error: any) {
    const reason = error?.meta?.body?.error?.reason ?? error.message;
    console.log(`  (native rrf unavailable: ${reason})`);
    return false;
  }
}

function printTable(rows: any[]) {
  const cols = ['system', 'p@5', 'p@10', 'r@10', 'mrr', 'ndcg@10', 'meanLatencyMs', 'p95LatencyMs'];
  const widths = cols.map((c) => Math.max(c.length, ...rows.map((r) => String(fmt(r[c])).length)));
  console.log(cols.map((c, i) => c.padEnd(widths[i])).join('  '));
  console.log(widths.map((w) => '-'.repeat(w)).join('  '));
  for (const row of rows) {
    console.log(cols.map((c, i) => String(fmt(row[c])).padEnd(widths[i])).join('  '));
  }
}

function fmt(value: unknown): string {
  return typeof value === 'number' ? value.toFixed(3) : String(value);
}

function renderMarkdown(output: any): string {
  const lines: string[] = [];
  lines.push('# Hybrid search evaluation results\n');
  lines.push(`Generated: ${output.generatedAt}\n`);
  lines.push('## Environment\n');
  for (const [k, v] of Object.entries(output.environment)) lines.push(`- **${k}**: ${v}`);
  lines.push('\n## Overall\n');
  lines.push('| System | P@5 | P@10 | R@10 | MRR | NDCG@10 | Mean ms | p95 ms |');
  lines.push('|---|---|---|---|---|---|---|---|');
  for (const r of output.overall) {
    lines.push(
      `| ${r.system} | ${r['p@5'].toFixed(3)} | ${r['p@10'].toFixed(3)} | ${r['r@10'].toFixed(3)} | ${r.mrr.toFixed(3)} | ${r['ndcg@10'].toFixed(3)} | ${r.meanLatencyMs} | ${r.p95LatencyMs} |`,
    );
  }
  lines.push('\n## NDCG@10 by query type\n');
  const systems = output.overall.map((r: any) => r.system);
  lines.push(`| Query type | n | ${systems.join(' | ')} |`);
  lines.push(`|---|---|${systems.map(() => '---').join('|')}|`);
  for (const t of output.byType) {
    lines.push(
      `| ${t.type} | ${t.queries} | ${systems
        .map((s: string) => t.systems[s]['ndcg@10'].toFixed(3))
        .join(' | ')} |`,
    );
  }
  return lines.join('\n') + '\n';
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
