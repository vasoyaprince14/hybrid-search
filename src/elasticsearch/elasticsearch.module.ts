import { Global, Module } from '@nestjs/common';
import { ES_CLIENT, createEsClient } from './es-client';
import { IndexManagerService } from './index-manager.service';

export { ES_CLIENT, createEsClient } from './es-client';

@Global()
@Module({
  providers: [{ provide: ES_CLIENT, useFactory: createEsClient }, IndexManagerService],
  exports: [ES_CLIENT, IndexManagerService],
})
export class ElasticsearchModule {}
