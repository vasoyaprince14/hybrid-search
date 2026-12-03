/**
 * Paired significance testing over the evaluation results.
 *
 * Why this exists: a difference of 0.008 NDCG between two systems on 45
 * queries is not a result, it is noise with a decimal point. Reporting it as
 * an improvement is how search teams end up shipping complexity that does
 * nothing. Run this before you believe your own table.
 *
 * Uses a paired bootstrap over per-query deltas, which makes no assumption
 * that the per-query scores are normally distributed (they are not — NDCG is
 * bounded, heavily tied, and lumpy).
 *
 *   npx tsx scripts/significance.ts
 */
import { readFileSync } from 'node:fs';
import { join } from 'node:path';

const B = 20_000;
const METRIC = process.env.METRIC ?? 'ndcg@10';

const PAIRS: Array<[string, string]> = [
  ['vector', 'bm25'],
  ['hybrid-rrf', 'bm25'],
  ['hybrid-linear', 'bm25'],
  ['hybrid-linear', 'vector'],
  ['hybrid-routed', 'vector'],
  ['hybrid-linear', 'hybrid-rrf'],
  ['hybrid-routed-reranked', 'hybrid-routed'],
];

function main() {
  const data = JSON.parse(
    readFileSync(join(__dirname, '../results/evaluation.json'), 'utf8'),
  );

  console.log(`Paired bootstrap on ${METRIC}, ${data.perQuery.length} queries, ${B} resamples\n`);
  console.log(
    'comparison'.padEnd(42) +
      'Δ mean'.padEnd(10) +
      'win'.padEnd(6) +
      'loss'.padEnd(6) +
      'tie'.padEnd(6) +
      'p'.padEnd(9) +
      'verdict',
  );
  console.log('-'.repeat(95));

  for (const [a, b] of PAIRS) {
    const deltas: number[] = data.perQuery.map(
      (q: any) => q.metrics[a]?.[METRIC] - q.metrics[b]?.[METRIC],
    );
    if (deltas.some((d) => Number.isNaN(d))) continue;

    const n = deltas.length;
    const meanDelta = deltas.reduce((x, y) => x + y, 0) / n;
    const sign = Math.sign(meanDelta) || 1;

    // Fraction of resampled means that fail to reproduce the observed direction.
    let crossings = 0;
    for (let i = 0; i < B; i++) {
      let sum = 0;
      for (let j = 0; j < n; j++) sum += deltas[Math.floor(Math.random() * n)];
      if ((sum / n) * sign <= 0) crossings++;
    }
    const p = crossings / B;

    const wins = deltas.filter((d) => d > 1e-9).length;
    const losses = deltas.filter((d) => d < -1e-9).length;
    const ties = n - wins - losses;

    const verdict =
      p < 0.01 ? (meanDelta > 0 ? 'better' : 'WORSE') : p < 0.05 ? 'weak' : 'not separable';

    console.log(
      `${a} vs ${b}`.padEnd(42) +
        (meanDelta >= 0 ? '+' : '') +
        meanDelta.toFixed(4).padEnd(9) +
        String(wins).padEnd(6) +
        String(losses).padEnd(6) +
        String(ties).padEnd(6) +
        p.toFixed(4).padEnd(9) +
        verdict,
    );
  }

  console.log(
    '\n"not separable" means the evaluation set cannot tell these two systems apart.\n' +
      'It does not mean they are equivalent — it means you need more queries to find out.',
  );
}

main();
