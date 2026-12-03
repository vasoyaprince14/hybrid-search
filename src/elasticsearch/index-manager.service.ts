import { Inject, Injectable, Logger } from '@nestjs/common';
import type { Client } from '@elastic/elasticsearch';
import { config } from '../config';
import { productIndexSettings } from './index-mapping';
import { ES_CLIENT } from './es-client';

/**
 * Index lifecycle, built around an alias.
 *
 * The application only ever talks to the alias `products`. Physical indices are
 * `products-v1`, `products-v2`, and so on. This indirection is what makes an
 * embedding model change survivable: build the new index alongside the old one,
 * verify it, then atomically repoint the alias. Readers never see a partially
 * populated index and there is a one-call rollback.
 */
@Injectable()
export class IndexManagerService {
  private readonly logger = new Logger(IndexManagerService.name);

  constructor(@Inject(ES_CLIENT) private readonly es: Client) {}

  async createIndex(version: string): Promise<string> {
    const name = `${config.elasticsearch.alias}-${version}`;
    const exists = await this.es.indices.exists({ index: name });
    if (exists) {
      this.logger.warn(`${name} already exists; leaving it alone`);
      return name;
    }
    await this.es.indices.create({ index: name, ...(productIndexSettings as any) });
    this.logger.log(`Created ${name}`);
    return name;
  }

  /** Atomically move the alias. Both actions apply or neither does. */
  async promote(indexName: string): Promise<void> {
    const alias = config.elasticsearch.alias;
    const current = await this.es.indices.getAlias({ name: alias }).catch(() => ({}));
    const actions: any[] = Object.keys(current)
      .filter((i) => i !== indexName)
      .map((i) => ({ remove: { index: i, alias } }));
    actions.push({ add: { index: indexName, alias } });

    await this.es.indices.updateAliases({ actions });
    this.logger.log(`Alias ${alias} -> ${indexName}`);
  }

  async refresh(index = config.elasticsearch.alias): Promise<void> {
    await this.es.indices.refresh({ index });
  }

  async deleteIndex(name: string): Promise<void> {
    await this.es.indices.delete({ index: name }, { ignore: [404] });
  }

  async count(index = config.elasticsearch.alias): Promise<number> {
    const res = await this.es.count({ index });
    return res.count;
  }
}
