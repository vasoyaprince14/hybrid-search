import { Transform, Type } from 'class-transformer';
import {
  IsArray,
  IsBoolean,
  IsIn,
  IsInt,
  IsOptional,
  IsString,
  Length,
  Max,
  Min,
} from 'class-validator';

export class SearchQueryDto {
  /**
   * Bounded length. An unbounded query string is both an embedding-cost
   * amplifier and a cheap way to make Elasticsearch do a lot of work.
   */
  @IsString()
  @Length(1, 256)
  @Transform(({ value }) => String(value ?? '').trim())
  q: string;

  @IsOptional()
  @IsIn(['bm25', 'vector', 'hybrid', 'hybrid-weighted'])
  mode?: 'bm25' | 'vector' | 'hybrid' | 'hybrid-weighted';

  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(1)
  @Max(50)
  size?: number;

  /**
   * Deep pagination over a fused list is a trap: fusion only sees
   * `rank_window_size` documents, so page 40 does not exist in any meaningful
   * sense. Capped deliberately low. Use search_after for real deep paging.
   */
  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(0)
  @Max(200)
  from?: number;

  @IsOptional()
  @IsString()
  category?: string;

  @IsOptional()
  @IsString()
  brand?: string;

  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(0)
  minPrice?: number;

  @IsOptional()
  @Type(() => Number)
  @IsInt()
  @Min(0)
  maxPrice?: number;

  @IsOptional()
  @Transform(({ value }) => value === true || value === 'true')
  @IsBoolean()
  explain?: boolean;
}

export class IndexDocumentDto {
  @IsString() id: string;
  @IsString() sku: string;
  @IsString() title: string;
  @IsString() description: string;
  @IsString() brand: string;
  @IsString() category: string;
  @IsArray() tags: string[];
  @Type(() => Number) @IsInt() price: number;
  @IsString() currency: string;
  @IsString() status: string;
  @IsString() visibility: string;
  @IsOptional() @Type(() => Number) rating?: number;
  @IsOptional() @IsString() createdAt?: string;
}
