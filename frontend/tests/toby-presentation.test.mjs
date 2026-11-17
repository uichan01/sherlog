import test from 'node:test'
import assert from 'node:assert/strict'
import { analysisWarning, causeHeadline, deviationExplanationGroups, deviationReviewLabel, evidenceOrder, investigationLocations, leadCandidate, logTime, metricNumber } from '../src/renderer/src/results/backend/tobyPresentation.ts'

const input = (extra = {}) => ({ incident_kind: 'EXPLICIT_ERROR', primary_event_id: 'a', first_observed_signal_id: 'a', last_observed_event_id: null,
  anchor_event_id: 'b', sources: [{ event_id: 'b' }, { event_id: 'a' }], ...extra })

test('same location keeps both roles, while distinct and missing roles stay separate', () => {
  assert.deepEqual(investigationLocations(input())[0].labels, ['우선 조사 위치', '최초 관측 신호'])
  assert.equal(investigationLocations(input({ first_observed_signal_id: 'b' })).length, 2)
  assert.equal(investigationLocations(input({ primary_event_id: null, first_observed_signal_id: null })).length, 2)
  assert.equal(investigationLocations(input({ incident_kind: 'END_NOT_RECORDED', last_observed_event_id: 'b' })).length, 2)
  assert.deepEqual(evidenceOrder(input()), ['a', 'b'])
})

test('explanations never merge different certainty, cause direction or evidence', () => {
  const item = { item_id: 'a', status: 'possible', deviation_role: 'possible_consequence', explanation: '공통 설명', supporting_event_ids: ['e1', 'e2'], counter_event_ids: [] }
  const groups = deviationExplanationGroups([item, { ...item, item_id: 'b', supporting_event_ids: ['e2', 'e1'] },
    { ...item, item_id: 'c', status: 'log_supported' }, { ...item, item_id: 'd', deviation_role: 'possible_cause' },
    { ...item, item_id: 'e', counter_event_ids: ['e3'] }])
  assert.equal(groups.length, 4)
  assert.deepEqual(groups[0].itemIds, ['a', 'b'])
})

test('AI validation notices stay independent of log processing warnings', () => {
  assert.equal(analysisWarning('limited'), '검증된 항목만 표시')
  assert.equal(analysisWarning('facts_only'), 'AI 판단 검증 실패, 사건 원문만 표시')
  assert.equal(analysisWarning('validated'), '')
  assert.equal(analysisWarning(undefined), '')
})

test('zero and negative deviation values remain numbers; only null is missing', () => {
  assert.equal(metricNumber(0, 'ms'), '0 ms')
  assert.equal(metricNumber(-90.003774, '%'), '-90.003774 %')
  assert.equal(metricNumber(null), '미제공')
})

test('unreviewed and failed items cannot look like reviewed unknown explanations', () => {
  const item = { item_id: 'a', status: 'unknown', deviation_role: 'undetermined', explanation: '원인 미확인', supporting_event_ids: [], counter_event_ids: [] }
  const pending = { ...item, item_id: 'b', review_status: 'not_reviewed' }
  const failed = { ...item, item_id: 'c', review_status: 'failed' }
  assert.equal(deviationExplanationGroups([item, pending, failed]).length, 3)
  assert.equal(deviationReviewLabel(pending), 'AI 미검토')
  assert.equal(deviationReviewLabel(failed), 'AI 응답 확인 실패')
})

test('headline repeats the strongest candidate text, then the outcome, and never invents a cause', () => {
  const candidate = (description, evidence_strength) => ({ description, evidence_strength })
  const base = input({ findings: [{ event_id: 'b', description: '중단 경과' }], cause_candidates: [] })
  assert.equal(causeHeadline(base), '중단 경과')
  assert.equal(causeHeadline({ ...base, findings: [] }), '로그에서 원인 후보를 찾지 못함')
  const ranked = { ...base, cause_candidates: [candidate('약한 후보', 'low'), candidate('첫 강한 후보', 'high'), candidate('둘째 강한 후보', 'high')] }
  assert.equal(leadCandidate(ranked).description, '첫 강한 후보')
  assert.equal(causeHeadline(ranked), '첫 강한 후보')
  assert.equal(causeHeadline({ ...ranked, result_quality: 'facts_only' }), 'AI 판단을 검증하지 못해 원인 요약 없음')
  assert.equal(leadCandidate(base), undefined)
})

test('log time keeps the clock part and marks a missing time', () => {
  assert.equal(logTime('2026-10-06T11:08:18.991'), '11:08:18.991')
  assert.equal(logTime('2026-10-06T11:08:18.991Z'), '11:08:18.991')
  assert.equal(logTime(null), '시각 미상')
})
