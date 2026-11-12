import type { ApiTobyCauseCandidate, ApiTobyDeviationExplanation, ApiTobyExplanation } from '../../../../shared/api-types.ts'

const strengthRank = { high: 0, medium: 1, low: 2 }

// -562: the strongest stated log link leads; ties keep the AI's order.
export function leadCandidate(t: ApiTobyExplanation) {
  return t.cause_candidates.reduce<ApiTobyCauseCandidate | undefined>((best, item) =>
    !best || strengthRank[item.evidence_strength] < strengthRank[best.evidence_strength] ? item : best, undefined)
}

// The headline only repeats validated AI text. It never writes a cause of its own.
export function causeHeadline(t: ApiTobyExplanation) {
  if (t.result_quality === 'facts_only') return 'AI 판단을 검증하지 못해 원인 요약 없음'
  return leadCandidate(t)?.description || t.findings.find(item => item.event_id === t.anchor_event_id)?.description
    || '로그에서 원인 후보를 찾지 못함'
}

export const logTime = (ts: string | null) => ts?.split('T').at(-1)?.replace('Z', '') || '시각 미상'

export const unfinishedIncident = (t: ApiTobyExplanation) => ['OPEN_AT_CAPTURE_END', 'END_NOT_RECORDED'].includes(t.incident_kind)

// Combine identical locations, not their meanings. Missing roles stay separate.
export function investigationLocations(t: ApiTobyExplanation) {
  const roles = [
    { label: '우선 조사 위치', id: t.primary_event_id, empty: '우선 조사 위치 미확인' },
    { label: '최초 관측 신호', id: t.first_observed_signal_id, empty: '사건과 연결된 첫 신호 미확인' },
    ...(unfinishedIncident(t) ? [{ label: '마지막 관측 위치', id: t.last_observed_event_id, empty: '마지막 실행 위치 미확인' }] : []),
  ]
  const groups: { labels: string[]; id: string | null; empty: string }[] = []
  for (const role of roles) {
    const group = role.id ? groups.find(item => item.id === role.id) : undefined
    if (group) group.labels.push(role.label)
    else groups.push({ labels: [role.label], id: role.id, empty: role.empty })
  }
  return groups
}

export function evidenceOrder(t: ApiTobyExplanation) {
  return [...new Set([
    ...investigationLocations(t).flatMap(item => item.id ? [item.id] : []),
    ...t.sources.map(source => source.event_id), t.anchor_event_id,
  ])]
}

// Only identical text AND judgments AND evidence can share an explanation.
// Similar-looking narratives with different certainty/roles remain inspectable.
export function deviationExplanationGroups(explanations: ApiTobyDeviationExplanation[]) {
  const groups: { itemIds: string[]; explanation: ApiTobyDeviationExplanation }[] = []
  const keys = new Map<string, number>()
  for (const item of explanations) {
    const key = JSON.stringify([item.review_status ?? 'reviewed', item.status, item.deviation_role, item.explanation,
      [...new Set(item.supporting_event_ids)].sort(), [...new Set(item.counter_event_ids)].sort()])
    const index = keys.get(key)
    if (index === undefined) {
      keys.set(key, groups.length)
      groups.push({ itemIds: [item.item_id], explanation: item })
    } else groups[index].itemIds.push(item.item_id)
  }
  return groups
}

export function deviationReviewLabel(item: ApiTobyDeviationExplanation) {
  if (item.review_status === 'not_reviewed') return 'AI 미검토'
  if (item.review_status === 'failed') return 'AI 응답 확인 실패'
  return { log_supported: '로그에 설명 근거 있음', possible: '가능한 설명', unknown: '이유 확인 불가' }[item.status]
}

export function analysisWarning(parsingIncomplete: boolean, quality?: ApiTobyExplanation['result_quality']) {
  const parsing = parsingIncomplete ? '일부 로그 읽기 실패 · ' : ''
  if (quality === 'facts_only') return `${parsing}AI 판단 검증 실패, 사건 원문만 표시`
  if (quality === 'limited') return `${parsing}검증된 항목만 표시`
  return parsing.replace(/ · $/, '')
}

export function metricNumber(value: number | null, unit = '') {
  return value === null ? '미제공' : `${value.toLocaleString('ko-KR', { maximumFractionDigits: 6 })}${unit ? ` ${unit}` : ''}`
}
