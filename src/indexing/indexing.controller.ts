import { Body, Controller, Delete, Inject, Param, Post } from '@nestjs/common';
import { IndexingService, type SourceDocument } from './indexing.service';
import { IndexManagerService } from '../elasticsearch/index-manager.service';

/**
 * In a real system these are called by an indexing worker consuming a queue,
 * not by the public API. They are exposed here so the demo is driveable
 * with curl.
 */
@Controller('admin/index')
export class IndexingController {
  constructor(
    @Inject(IndexingService) private readonly indexing: IndexingService,
    @Inject(IndexManagerService) private readonly indices: IndexManagerService,
  ) {}

  @Post('documents')
  async index(@Body() body: { documents: SourceDocument[] }) {
    const result = await this.indexing.indexDocuments(body.documents);
    await this.indices.refresh();
    return result;
  }

  @Delete('documents/:id')
  async remove(@Param('id') id: string) {
    await this.indexing.deleteDocument(id);
    await this.indices.refresh();
    return { deleted: id };
  }
}
