# Hybrid search evaluation results

Generated: 2026-12-03T07:55:07.474Z

## Environment

- **elasticsearch**: 9.1.0
- **embeddingModel**: Xenova/all-MiniLM-L6-v2
- **rerankModel**: Xenova/ms-marco-MiniLM-L-6-v2
- **documents**: 72
- **queries**: 45
- **relevanceThreshold**: 2
- **retrievalDepth**: 50
- **rerankDepth**: 25
- **rankConstant**: 60
- **nativeRrfAvailable**: true

## Overall

| System | P@5 | P@10 | R@10 | MRR | NDCG@10 | Mean ms | p95 ms |
|---|---|---|---|---|---|---|---|
| bm25 | 0.289 | 0.169 | 0.758 | 0.721 | 0.680 | 14.9 | 26 |
| vector | 0.387 | 0.233 | 0.960 | 0.921 | 0.891 | 9.6 | 15 |
| hybrid-rrf | 0.347 | 0.202 | 0.859 | 0.867 | 0.799 | 17.8 | 28 |
| hybrid-routed | 0.391 | 0.222 | 0.931 | 0.926 | 0.875 | 17.2 | 28 |
| hybrid-linear | 0.387 | 0.233 | 0.960 | 0.932 | 0.899 | 17.8 | 28 |
| hybrid-routed-reranked | 0.347 | 0.200 | 0.859 | 0.828 | 0.777 | 182 | 236 |
| native-rrf | 0.347 | 0.202 | 0.859 | 0.867 | 0.799 | 42.2 | 74 |

## NDCG@10 by query type

| Query type | n | bm25 | vector | hybrid-rrf | hybrid-routed | hybrid-linear | hybrid-routed-reranked | native-rrf |
|---|---|---|---|---|---|---|---|---|
| exact-identifier | 8 | 0.997 | 0.956 | 0.990 | 0.962 | 1.000 | 0.942 | 0.990 |
| semantic | 16 | 0.331 | 0.780 | 0.561 | 0.744 | 0.776 | 0.589 | 0.561 |
| typo | 6 | 0.843 | 0.940 | 0.924 | 0.948 | 0.948 | 0.852 | 0.924 |
| jargon-spec | 6 | 0.878 | 0.974 | 0.955 | 0.965 | 0.974 | 0.973 | 0.955 |
| ambiguous | 5 | 0.628 | 0.907 | 0.770 | 0.871 | 0.908 | 0.652 | 0.770 |
| filtered | 1 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| mixed | 3 | 0.953 | 0.988 | 0.981 | 0.988 | 0.988 | 0.926 | 0.981 |
