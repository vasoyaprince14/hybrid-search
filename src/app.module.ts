import { Module } from '@nestjs/common';
import { ElasticsearchModule } from './elasticsearch/elasticsearch.module';
import { EmbeddingsModule } from './embeddings/embeddings.module';
import { SearchModule } from './search/search.module';
import { IndexingModule } from './indexing/indexing.module';
import { HealthController } from './common/health.controller';

@Module({
  imports: [ElasticsearchModule, EmbeddingsModule, SearchModule, IndexingModule],
  controllers: [HealthController],
})
export class AppModule {}
