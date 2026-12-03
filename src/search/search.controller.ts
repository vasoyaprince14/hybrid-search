import { Controller, Get, Inject, Query, Req, ValidationPipe } from '@nestjs/common';
import type { Request } from 'express';
import { SearchService, type SearchResponse } from './search.service';
import { SearchQueryDto } from './search.dto';

@Controller('search')
export class SearchController {
  // Explicit @Inject rather than relying on reflected parameter types: this
  // repository runs under tsx/esbuild, which does not emit decorator metadata.
  constructor(@Inject(SearchService) private readonly search: SearchService) {}

  @Get()
  async handle(
    // `expectedType` is required for the same reason as @Inject above — without
    // emitted metadata the pipe cannot infer the DTO class, and would pass
    // query input through completely unvalidated.
    @Query(
      new ValidationPipe({
        expectedType: SearchQueryDto,
        transform: true,
        whitelist: true,
        forbidNonWhitelisted: true,
      }),
    )
    dto: SearchQueryDto,
    @Req() req: Request,
  ): Promise<SearchResponse> {
    /**
     * Visibility is derived from the authenticated principal and is NOT
     * accepted from query input. This is the line between a filter and an
     * access control; the two look identical in Elasticsearch and are entirely
     * different in consequence.
     *
     * A real implementation reads this from a verified token.
     */
    const principal = (req as any).user ?? { visibility: ['public'] };

    return this.search.search({
      q: dto.q,
      mode: dto.mode,
      size: dto.size,
      from: dto.from,
      explain: dto.explain,
      filters: {
        category: dto.category,
        brand: dto.brand,
        minPrice: dto.minPrice,
        maxPrice: dto.maxPrice,
        visibility: principal.visibility,
        status: ['active'],
      },
    });
  }
}
