/**
 * Builds the index from scratch: create a versioned index, embed and bulk-load
 * every document, then point the alias at it.
 *
 *   npm run seed
 */
import 'reflect-metadata';
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { Client } from '@elastic/elasticsearch';
import { config } from '../src/config';
import { productIndexSettings } from '../src/elasticsearch/index-mapping';
import { EmbeddingService } from '../src/embeddings/embedding.service';
import { IndexingService, type SourceDocument } from '../src/indexing/indexing.service';

async function main() {
  const version = process.env.INDEX_VERSION ?? 'v1';
  const indexName = `${config.elasticsearch.alias}-${version}`;

  const es = new Client({ node: config.elasticsearch.node, requestTimeout: 60_000 });
  const embeddings = new EmbeddingService();
  const indexing = new IndexingService(es as any, embeddings);

  const docs: SourceDocument[] = JSON.parse(
    readFileSync(join(__dirname, '../datasets/documents.json'), 'utf8'),
  );
  console.log(`Loaded ${docs.length} documents`);

  console.log(`Loading embedding model ${config.embedding.model} ...`);
  await embeddings.init();

  await es.indices.delete({ index: indexName }, { ignore: [404] });
  await es.indices.create({ index: indexName, ...(productIndexSettings as any) });
  console.log(`Created index ${indexName}`);

  const result = await indexing.indexDocuments(docs, { index: indexName, force: true });
  console.log(
    `Indexed ${result.indexed}, skipped ${result.skipped}, failed ${result.failed.length}` +
      ` | embed ${result.embedMs}ms, bulk ${result.bulkMs}ms`,
  );
  if (result.failed.length) console.error(result.failed.slice(0, 5));

  await es.indices.refresh({ index: indexName });

  // Repoint the alias atomically.
  const current: any = await es.indices.getAlias({ name: config.elasticsearch.alias }).catch(() => ({}));
  const actions: any[] = Object.keys(current)
    .filter((i) => i !== indexName)
    .map((i) => ({ remove: { index: i, alias: config.elasticsearch.alias } }));
  actions.push({ add: { index: indexName, alias: config.elasticsearch.alias } });
  await es.indices.updateAliases({ actions });

  const count = await es.count({ index: config.elasticsearch.alias });
  console.log(`Alias '${config.elasticsearch.alias}' -> ${indexName} (${count.count} docs)`);
}

main().catch((error) => {
  console.error(error);
  process.exit(1);
});
