import { Client } from '@elastic/elasticsearch';
import { config } from '../config';

/**
 * Injection token and factory, kept in their own file so that services can
 * depend on the token without importing the Nest module that provides it.
 * (Importing the module from a service it provides is a circular import.)
 */
export const ES_CLIENT = Symbol('ES_CLIENT');

export function createEsClient(): Client {
  return new Client({
    node: config.elasticsearch.node,
    /**
     * A search request that has already taken 1.5 seconds is not going to
     * produce a result anyone still wants. Fail fast and let the caller decide
     * whether to degrade or error.
     */
    requestTimeout: config.elasticsearch.requestTimeoutMs,
    maxRetries: config.elasticsearch.maxRetries,
    compression: true,
  });
}
