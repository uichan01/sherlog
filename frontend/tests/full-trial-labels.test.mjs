import test from 'node:test'
import assert from 'node:assert/strict'
import { captureSummary, exampleRows, failedRows, missingSummary, pairSummary } from '../src/renderer/src/parsing-profile/backend/fullTrial.ts'

// -477: the full-trial block showed DATA keys (paired, hour_present, ...) and a JSON dump
const trial = {
  files: 370, checked_files: 369, lines: 10732, unparsed_lines: 0, partial_lines: 0, can_approve: false,
  pair_statuses: { range_cut: 2, paired: 3412, leading_orphan_end: 1, brand_new_status: 4 },
  missing_metadata: { wafer: 3, recipe: 1 },
  file_captures: { hour_present: 369, hour_absent: 1, submodule_present: 345 },
  examples: { partial: ['PM1/20261006/PM1/Submodule3_10.log:6'], range_cut: ['PM1/20261006/PM1/FUNC_FNC_PROC_23.log:40'] },
  failed_files: { '20261006/PM1/Heater_32.log': 'unknown_log_type', '20261006/PM1/locked.log': 'PermissionError' },
}

test('full-trial counts read with the names other screens use, paired first', () => {
  assert.equal(pairSummary(trial), '완료 3,412 · 관측 범위 밖 2 · 시작 기록 없음(전날 시작한 공정) 1 · brand_new_status 4')
  assert.equal(missingSummary(trial), '웨이퍼 3건 · 레시피 1건')
  assert.equal(captureSummary(trial), '시간 369 / 370개 파일 · Submodule 이름 345 / 345개 파일')
})

test('examples and failed files are rows, not a JSON dump; empty sections say so', () => {
  assert.deepEqual(exampleRows(trial).map(row => [row.label, row.ids.length]), [['부분 파싱', 1], ['관측 범위 밖', 1]])
  assert.deepEqual(failedRows(trial), [
    { file: '20261006/PM1/Heater_32.log', reason: '프로파일에 없는 로그 종류' },
    { file: '20261006/PM1/locked.log', reason: 'PermissionError' }])
  const empty = { ...trial, pair_statuses: {}, missing_metadata: {}, file_captures: {}, examples: {}, failed_files: {} }
  assert.deepEqual([pairSummary(empty), missingSummary(empty), captureSummary(empty)], ['기록 없음', '없음', '없음'])
})
