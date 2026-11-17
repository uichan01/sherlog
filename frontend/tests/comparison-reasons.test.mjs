import test from 'node:test'
import assert from 'node:assert/strict'
import { reasonLabel } from '../src/renderer/src/results/comparison-api/reasons.ts'

test('-602: comparison cell reasons are shown as text, never as the internal code', () => {
  // every reason analysis/baseline.py and analysis/ordering.py can put on a comparison cell
  for (const code of ['zero_stddev', 'missing_item', 'missing_value', 'unit_mismatch', 'zero_reference', 'reference_unavailable',
    'end_not_recorded', 'unknown_time', 'negative_duration']) {
    const label = reasonLabel(code)
    assert.ok(label && label !== code && !/[a-z]_[a-z]/.test(label), code)
  }
  assert.equal(reasonLabel('end_not_recorded'), '끝 기록 없음')
  assert.equal(reasonLabel('some_new_code'), '기타 사유')
  assert.equal(reasonLabel(null), '')
})
