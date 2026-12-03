/**
 * Parameter sweep for the fusion layer.
 *
 * Answers two questions the headline evaluation raises but cannot settle:
 *
 *   1. How much should each retriever be worth? Sweeps a convex weighting
 *      alpha, where lexical weight = (1 - alpha) and vector weight = alpha.
 *      alpha = 0 is BM25-only ordering, alpha = 1 is vector-only.
 *
 *   2. Does the rank constant k matter in practice? Sweeps it over two orders
 *      of magnitude.
 *
 * Also reports how many candidates each retriever actually returns, which is
 * the diagnostic that explains most surprising fusion results.
 *
 *   npx tsx scripts/sweep-fusion.ts
 */
import 'reflect-metadata';
import { readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { Client } from '@elastic/elasticsearch';
import { config } from '../src/config';
import { EmbeddingService } from '../src/embeddings/embedding.service';
import { parseQuery } from '../src/search/query-understanding';
import { buildFilters, buildLexicalQuery, buildVectorQuery } from '../src/search/retrievers';
import { reciprocalRankFusion, type RankedHit } from '../src/search/fusion';
import { ndcgAtK, reciprocalRank, mean } from './metrics';

const K_DEEP = 50;
const ALPHAS = [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0];
const RANK_CONSTANTS = [1, 5, 10, 20, 60, 120, 300];

async function main() {
  const es = new Client({ node: config.elasticsearch.node, requestTimeout: 30_000 });
  const embeddings = new EmbeddingService();
  await embeddings.init();

  const dataset = JSON.parse(readFileSync(join(__dirname, '../datasets/queries.json'), 'utf8'));
  const queries = dataset.queries as Array<{
    id: string;
    query: string;
    type: string;
    relevance: Record<string, number>;
  }>;

  const filterClauses = buildFilters({ visibility: ['public'], status: ['active'] });

  // Retrieve once per query, then fuse many times. Retrieval is the expensive part.
  const cached: Array<{
    type: string;
    query: string;
    lists: Record<string, RankedHit[]>;
    relevance: Record<string, number>;
  }> = [];

  for (const q of queries) {
    const parsed = parseQuery(q.query);
    const vector = await embeddings.embedQuery(parsed.text);
    const [lexical, dense] = await Promise.all([
      runSearch(es, buildLexicalQuery(parsed, filterClauses, K_DEEP)),
      runSearch(es, buildVectorQuery(vector, filterClauses, K_DEEP)),
    ]);
    cached.push({
      type: q.type,
      query: q.query,
      lists: { lexical, vector: dense },
      relevance: q.relevance,
    });
  }

  // ---- candidate counts ---------------------------------------------------
  const candidateStats = {
    lexicalMean: mean(cached.map((c) => c.lists.lexical.length)),
    vectorMean: mean(cached.map((c) => c.lists.vector.length)),
    lexicalZero: cached.filter((c) => c.lists.lexical.length === 0).length,
    lexicalByType: Object.fromEntries(
      [...new Set(cached.map((c) => c.type))].map((t) => [
        t,
        Number(
          mean(cached.filter((c) => c.type === t).map((c) => c.lists.lexical.length)).toFixed(1),
        ),
      ]),
    ),
  };

  console.log('Candidate counts (depth 50, corpus 72 docs)');
  console.log(`  lexical mean: ${candidateStats.lexicalMean.toFixed(1)}`);
  console.log(`  vector  mean: ${candidateStats.vectorMean.toFixed(1)}`);
  console.log(`  queries where BM25 returned nothing: ${candidateStats.lexicalZero}`);
  console.log(`  lexical by type: ${JSON.stringify(candidateStats.lexicalByType)}\n`);

  // ---- alpha sweep --------------------------------------------------------
  const types = [...new Set(cached.map((c) => c.type))];
  const alphaRows = ALPHAS.map((alpha) => {
    const scored = cached.map((c) => {
      const fused = reciprocalRankFusion(c.lists, {
        rankConstant: config.search.rankConstant,
        rankWindowSize: K_DEEP,
        weights: { lexical: 1 - alpha, vector: alpha },
      }).map((h) => h.id);
      return { type: c.type, ndcg: ndcgAtK(fused, c.relevance, 10), mrr: reciprocalRank(fused, c.relevance, 10) };
    });
    return {
      alpha,
      ndcg: Number(mean(scored.map((s) => s.ndcg)).toFixed(4)),
      mrr: Number(mean(scored.map((s) => s.mrr)).toFixed(4)),
      byType: Object.fromEntries(
        types.map((t) => [
          t,
          Number(mean(scored.filter((s) => s.type === t).map((s) => s.ndcg)).toFixed(4)),
        ]),
      ),
    };
  });

  console.log('Vector weight sweep  (lexical = 1 - alpha, vector = alpha, k = 60)');
  const header = ['alpha', 'NDCG@10', 'MRR', ...types];
  console.log(header.map((h) => h.padEnd(17)).join(''));
  for (const row of alphaRows) {
    console.log(
      [
        row.alpha.toFixed(1),
        row.ndcg.toFixed(3),
        row.mrr.toFixed(3),
        ...types.map((t) => row.byType[t].toFixed(3)),
      ]
        .map((c) => String(c).padEnd(17))
        .join(''),
    );
  }

  const best = [...alphaRows].sort((a, b) => b.ndcg - a.ndcg)[0];
  console.log(`\nBest alpha by NDCG@10: ${best.alpha} (${best.ndcg})\n`);

  // ---- rank constant sweep ------------------------------------------------
  const kRows = RANK_CONSTANTS.map((k) => {
    const scored = cached.map((c) =>
      ndcgAtK(
        reciprocalRankFusion(c.lists, { rankConstant: k, rankWindowSize: K_DEEP }).map((h) => h.id),
        c.relevance,
        10,
      ),
    );
    return { rankConstant: k, ndcg: Number(mean(scored).toFixed(4)) };
  });

  console.log('Rank constant sweep  (equal weights)');
  console.log('k'.padEnd(8) + 'NDCG@10');
  for (const row of kRows) console.log(String(row.rankConstant).padEnd(8) + row.ndcg.toFixed(4));

  mkdirSync(join(__dirname, '../results'), { recursive: true });
  writeFileSync(
    join(__dirname, '../results/sweep.json'),
    JSON.stringify({ generatedAt: new Date().toISOString(), candidateStats, alphaRows, kRows }, null, 2),
  );
  console.log(`\nWrote results/sweep.json`);
}

async function runSearch(es: Client, body: object): Promise<RankedHit[]> {
  const res: any = await es.search({ index: config.elasticsearch.alias, ...(body as any) });
  return (res.hits?.hits ?? []).map((h: any) => ({
    id: h._source?.id ?? h._id,
    score: h._score ?? 0,
    source: h._source,
  }));
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
