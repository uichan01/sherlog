import type { ApiPatchEventRow } from '../../../../shared/api-types.ts'

export const patchChanges = { added: '새로 생김', removed: '사라짐', increased: '증가', decreased: '감소', same: '변화 없음' }

export function patchWarning(value: string): string {
  if (value === 'profile_changed') return 'A와 B의 파싱 프로파일이 달라요. 로그 형식 차이가 결과에 영향을 줄 수 있어요.'
  if (value === 'alarm_unobserved:before') return 'A 분석에서 알람 로그를 완전히 관측하지 못해 알람 변화를 확정할 수 없어요.'
  if (value === 'alarm_unobserved:after') return 'B 분석에서 알람 로그를 완전히 관측하지 못해 알람 변화를 확정할 수 없어요.'
  const match = /^(incidents|alarms|events)_truncated:([0-9]+)$/.exec(value)
  if (!match) return value
  const names: Record<string, string> = { incidents: '사건', alarms: '알람', events: 'WARN·ERROR 로그 패턴' }
  return `${names[match[1]]}이 ${Number(match[2]).toLocaleString('ko-KR')}종류라 변화가 큰 순서로 최대 500종류만 표시해요. 요약은 반환된 목록 기준이에요.`
}

export function eventSummary(rows: ApiPatchEventRow[]): string {
  return `변화 있는 패턴 ${rows.filter(row => row.change !== 'same').length.toLocaleString('ko-KR')}종류 / 반환된 목록 ${rows.length.toLocaleString('ko-KR')}종류`
}
