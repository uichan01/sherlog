import test from 'node:test'
import assert from 'node:assert/strict'
import { comparisonBand, defaultComparisonLimits } from '../src/renderer/src/results/comparisonBands.ts'

test('duration bands use inclusive absolute thresholds and keep missing comparisons unavailable', () => {
  assert.deepEqual([4.9, -5, 9.99, 10, null].map(x => comparisonBand(x, defaultComparisonLimits)),
    ['none', 'orange', 'orange', 'red', 'unavailable'])
  assert.deepEqual([2.9, -5, 19.99, -20].map(x => comparisonBand(x, { orange: 3, red: 20 })),
    ['none', 'orange', 'orange', 'red'])
})
