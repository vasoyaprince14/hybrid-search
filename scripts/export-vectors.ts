/**
 * Dumps the real document vectors and a few real query vectors so the article's
 * embedding-space diagram can be a projection of actual data rather than a
 * hand-drawn impression of one.
 *
 *   npx tsx scripts/export-vectors.ts
 */
import 'reflect-metadata';
import { writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { Client } from '@elastic/elasticsearch';
import { config } from '../src/config';
import { EmbeddingService } from '../src/embeddings/embedding.service';

const DEMO_QUERIES = [
  'block out office noise',
  'affordable laptop for programming',
  'my wrist hurts after a full day of typing',
  'AX-2200',
];

async function main() {
  const es = new Client({ node: config.elasticsearch.node, requestTimeout: 30_000 });
  const embeddings = new EmbeddingService();
  await embeddings.init();

  const res: any = await es.search({
    index: config.elasticsearch.alias,
    size: 200,
    query: { match_all: {} },
    _source: ['id', 'title', 'category', 'embedding'],
  });

  const docs = res.hits.hits.map((h: any) => ({
    id: h._source.id,
    title: h._source.title,
    category: h._source.category,
    embedding: h._source.embedding,
  }));

  const queries = [];
  for (const q of DEMO_QUERIES) {
    queries.push({ text: q, embedding: await embeddings.embedQuery(q) });
  }

  const out = join(__dirname, '../video/vectors.json');
  writeFileSync(out, JSON.stringify({ docs, queries }));
  console.log(`wrote ${out}`);
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
