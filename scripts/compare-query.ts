/**
 * Side-by-side comparison of a single query across retrieval strategies,
 * including the arithmetic behind the fused ranking.
 *
 *   npx tsx scripts/compare-query.ts "affordable laptop for programming"
 *
 * This is also the debugging tool referenced in the observability section: when
 * a result looks wrong, the first question is always "which retriever put it
 * there, and at what rank?"
 */
import 'reflect-metadata';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { Client } from '@elastic/elasticsearch';
import { config } from '../src/config';
import { EmbeddingService } from '../src/embeddings/embedding.service';
import { parseQuery, weightsFor } from '../src/search/query-understanding';
import { buildFilters, buildLexicalQuery, buildVectorQuery } from '../src/search/retrievers';
import { reciprocalRankFusion, weightedScoreFusion, type RankedHit } from '../src/search/fusion';

const TOP = Number(process.env.TOP ?? 8);

async function main() {
  const queryText = process.argv[2] ?? 'affordable laptop for programming';

  const es = new Client({ node: config.elasticsearch.node, requestTimeout: 30_000 });
  const embeddings = new EmbeddingService();
  await embeddings.init();

  // Load judgements, if this query happens to be in the evaluation set.
  const dataset = JSON.parse(readFileSync(join(__dirname, '../datasets/queries.json'), 'utf8'));
  const judged = dataset.queries.find(
    (q: any) => q.query.toLowerCase() === queryText.toLowerCase(),
  );
  const grades: Record<string, number> = judged?.relevance ?? {};

  const parsed = parseQuery(queryText);
  const filters = buildFilters({ visibility: ['public'], status: ['active'] }, parsed.inferredFilters);
  const vector = await embeddings.embedQuery(parsed.text);

  const [lexical, dense] = await Promise.all([
    runSearch(es, buildLexicalQuery(parsed, filters, 50)),
    runSearch(es, buildVectorQuery(vector, filters, 50)),
  ]);

  const lists = { lexical, vector: dense };
  const weights = weightsFor(parsed);

  const rrf = reciprocalRankFusion(lists, {
    rankConstant: config.search.rankConstant,
    rankWindowSize: 50,
  });
  const routed = reciprocalRankFusion(lists, {
    rankConstant: config.search.rankConstant,
    rankWindowSize: 50,
    weights,
  });
  const linear = weightedScoreFusion(lists, { weights, rankWindowSize: 50 });

  console.log(`\nQuery: "${parsed.original}"`);
  console.log(`Normalised: "${parsed.text}"   strategy: ${parsed.strategy}`);
  console.log(`Inferred filters: ${JSON.stringify(parsed.inferredFilters)}`);
  console.log(`Fusion weights: ${JSON.stringify(weights)}`);
  if (judged) console.log(`Judged query ${judged.id} (${judged.type})`);

  console.log('\n--- Top results, side by side ---\n');
  const columns = [
    ['BM25', lexical.map((h) => h.id)],
    ['Vector', dense.map((h) => h.id)],
    ['RRF (equal)', rrf.map((h) => h.id)],
    ['Linear (routed)', linear.map((h) => h.id)],
  ] as const;

  const titles = new Map<string, string>();
  for (const hit of [...lexical, ...dense]) {
    titles.set(hit.id, String(hit.source?.title ?? hit.id));
  }

  const width = 34;
  console.log(columns.map(([name]) => `#  ${name}`.padEnd(width)).join(''));
  console.log(columns.map(() => '-'.repeat(width - 2).padEnd(width)).join(''));
  for (let i = 0; i < TOP; i++) {
    console.log(
      columns
        .map(([, ids]) => {
          const id = ids[i];
          if (!id) return ''.padEnd(width);
          const grade = grades[id];
          const mark = grade === undefined ? ' ' : grade >= 2 ? '*' : '~';
          return `${String(i + 1).padStart(2)} ${mark}${truncate(titles.get(id) ?? id, width - 6)}`.padEnd(
            width,
          );
        })
        .join(''),
    );
  }
  if (judged) console.log('\n  * = relevant (grade >= 2)   ~ = marginal (grade 1)   blank = not relevant');

  // ---- the RRF arithmetic, spelled out ----------------------------------
  console.log(`\n--- RRF arithmetic, k = ${config.search.rankConstant}, equal weights ---\n`);
  console.log(
    'Document'.padEnd(42) + 'BM25 rank'.padEnd(12) + 'Vec rank'.padEnd(11) + 'RRF score',
  );
  console.log('-'.repeat(42 + 12 + 11 + 10));
  for (const hit of rrf.slice(0, TOP)) {
    const lexRank = hit.contributions.lexical?.rank;
    const vecRank = hit.contributions.vector?.rank;
    const parts: string[] = [];
    if (lexRank) parts.push(`1/(60+${lexRank})`);
    if (vecRank) parts.push(`1/(60+${vecRank})`);
    console.log(
      truncate(titles.get(hit.id) ?? hit.id, 40).padEnd(42) +
        String(lexRank ?? '--').padEnd(12) +
        String(vecRank ?? '--').padEnd(11) +
        `${hit.score.toFixed(5)}  = ${parts.join(' + ')}`,
    );
  }

  console.log(`\nCandidates returned: BM25 ${lexical.length}, vector ${dense.length}`);
}

function truncate(text: string, max: number): string {
  return text.length <= max ? text : text.slice(0, max - 1) + '…';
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
