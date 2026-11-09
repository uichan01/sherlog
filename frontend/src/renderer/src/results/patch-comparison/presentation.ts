import type { ApiPatchStepRow } from '../../../../shared/api-types.ts'

export const patchChanges = { added: '새로 생김', removed: '사라짐', increased: '증가', decreased: '감소', same: '변화 없음' }
export type PatchChange = keyof typeof patchChanges
export type PatchBand = 'none' | 'orange' | 'red' | 'unavailable'
export const patchBands: Record<PatchBand, string> = { none: '차이 작음', orange: '주의', red: '큰 차이', unavailable: '비교 불가' }

export function patchWarning(value: string): string {
  if (value === 'profile_changed') return 'A·B 파싱 프로파일 다름 · 로그 형식 차이가 결과에 영향 가능'
  const unobserved = /^alarm_unobserved:(before|after)$/.exec(value)
  if (unobserved) return `${unobserved[1] === 'before' ? 'A' : 'B'} 날 알람 파일 미관측 · 알람 비교 불완전`
  const match = /^(incidents|alarms|events)_truncated:([0-9]+)$/.exec(value)
  if (!match) return value
  const names: Record<string, string> = { incidents: '사건', alarms: '알람', events: 'WARN·ERROR 로그 패턴' }
  return `${names[match[1]]} ${Number(match[2]).toLocaleString('ko-KR')}종류 중 변화 큰 500종류만 표시 · 요약도 표시 목록 기준`
}

// 새로 생김·사라짐을 먼저, 그다음 증가·감소, 같은 것은 마지막. 같은 변화 안에서는 서버 순서(공정당 차이 큰 순)를 유지한다
const rank: Record<PatchChange, number> = { added: 0, removed: 1, increased: 2, decreased: 2, same: 3 }
export const byChange = <T extends { change: PatchChange }>(rows: T[]) => rows.map((row, i) => ({ row, i })).sort((a, b) => rank[a.row.change] - rank[b.row.change] || a.i - b.i).map(x => x.row)

// 결과를 받은 뒤 사용자가 고친 경계로 다시 칠한다(재분석 없음). 서버가 비교하지 못한 칸(%가 null)은 그대로 비교 불가
export function patchBand(row: Pick<ApiPatchStepRow, 'delta_percent'>, orange: number, red: number): PatchBand {
  if (row.delta_percent === null) return 'unavailable'
  const size = Math.abs(row.delta_percent)
  return size >= red ? 'red' : size >= orange ? 'orange' : 'none'
}
// 공정 전체를 먼저, Step 번호와 반복 회차를 숫자 오름차순으로 표시한다.
// 번호가 없는 항목은 끝에 두고, 같은 순위의 항목은 응답 순서를 유지한다.
export const byStepOrder = (rows: ApiPatchStepRow[]) => {
  const number = (row: ApiPatchStepRow) => row.key === 'process' ? -1 : Number(/^step:([0-9]+):/.exec(row.key)?.[1] ?? Infinity)
  return [...rows].sort((a, b) => number(a) - number(b) || a.occurrence - b.occurrence)
}

const reasons: Record<string, string> = { not_in_before: 'A에 없음', not_in_after: 'B에 없음', zero_reference: 'A 값 0', missing_item: '관측 항목 없음', reference_unavailable: '기준 항목 없음', unit_mismatch: '단위 불일치' }
export const patchReason = (value: string) => reasons[value] ?? value

export function stepLabel(row: Pick<ApiPatchStepRow, 'key' | 'occurrence'>): string {
  const step = /^step:([0-9]+):(.*)$/.exec(row.key)
  const name = row.key === 'process' ? '공정 전체' : step ? `Step ${step[1]} · ${step[2]}` : row.key
  return row.occurrence > 1 ? `${name} (#${row.occurrence})` : name
}
// -410: a tiny change rounds to 0; never show '-0' or '+0'
const signed = (value: number, digits: number) => { const text = value.toLocaleString('ko-KR', { maximumFractionDigits: digits }); return text === '0' || text === '-0' ? '0' : `${value > 0 ? '+' : ''}${text}` }
export const patchSeconds = (ms: number | null, sign = false) => ms === null ? '—' : `${sign ? signed(ms / 1000, 1) : (ms / 1000).toLocaleString('ko-KR', { maximumFractionDigits: 1 })}초`
export const patchPercent = (value: number | null) => value === null ? '—' : `${signed(value, 1)}%`
