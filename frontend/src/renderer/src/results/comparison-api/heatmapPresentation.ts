// 셀과 범례가 같은 양 끝 색을 사용한다. ±3σ 밖은 끝 색으로 표시한다.
export function heatmapBackground(sigma: number | null): string | undefined {
  if (sigma === null) return undefined
  const strength = Math.min(3, Math.abs(sigma)) / 3 * 100
  // 가운데 색은 --heatmap-mid(라이트는 흰 화면, 다크는 배경보다 밝은 회색: 기준 근처 칸이 검은 구멍처럼 보이지 않게)
  return `color-mix(in srgb, var(${sigma < 0 ? '--heatmap-low' : '--heatmap-high'}) ${strength}%, var(--heatmap-mid, var(--surface)))`
}

// -494: 칸은 색만 칠하고 늘 화면에 맞춘다: 모든 열이 가로로 들어오고, 행은 보이는 높이에 들어오면 모두 보인다(넘치면 세로 스크롤).
// 칸이 너무 크거나 작아지지 않게 6~72px × 8~40px
const clamp = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value))

export function heatCellSize(box: { width: number; height: number; rows: number; columns: number; label: number }) {
  // 칸 사이 1px 선도 폭에 넣는다(빠뜨리면 1px 가로 스크롤이 생긴다)
  const width = clamp(Math.floor((box.width - box.label - box.columns - 1) / Math.max(1, box.columns)), 6, 72)
  const height = clamp(Math.floor((box.height - box.rows) / Math.max(1, box.rows)), 8, 40)
  return { width, height }
}

// 칸이 이름보다 좁으면 이름을 몇 칸마다 하나만 쓴다(축 눈금처럼). 나머지 이름은 hover·오른쪽 상세에 있다
export const labelEvery = (size: number, need: number) => Math.max(1, Math.ceil(need / Math.max(1, size)))

// 공정 ID 열 폭: 가장 긴 ID가 굵게 표시돼도 들어가게, 96~260px
export const rowLabelWidth = (labels: string[]) => clamp(Math.max(0, ...labels.map(label => label.length)) * 8 + 20, 96, 260)

// 열 머리는 두 줄: 위는 묶음 이름(공정 · Step · 센서 이름), 아래는 칸마다 번호(전체, 3, 같은 Step이 다시 나오면 3·2, 센서는 공정 안 관측 회차).
// 전체 이름(Step 3 · 이름, submodule2 temp #3)은 hover·상세에서 보인다
export function shortStepLabel(column: { key: string; occurrence: number }) {
  const step = /^step:([0-9]+):/.exec(column.key)
  if (column.key.startsWith('param:')) return `${column.occurrence}`
  const name = column.key === 'process' ? '전체' : step ? step[1] : column.key.slice(0, 6)
  return column.occurrence > 1 ? `${name}·${column.occurrence}` : name
}

export const columnGroup = (column: { key: string }) =>
  column.key.startsWith('param:') ? column.key.slice(6).split(':').join(' ') : column.key === 'process' ? '공정' : column.key.startsWith('step:') ? 'Step' : column.key

export function heatColumnLabel(column: { key: string; occurrence: number }) {
  const step = /^step:([0-9]+):(.*)$/.exec(column.key)
  if (column.key.startsWith('param:')) return `${column.key.slice(6).split(':').join(' ')} #${column.occurrence}`
  const name = column.key === 'process' ? '공정 전체' : step ? `Step ${step[1]} · ${step[2]}` : column.key
  return column.occurrence > 1 ? `${name} (#${column.occurrence})` : name
}

// -545: 정상 기준 표본 공정에는 없고 고른 공정 안에서 나온 로그·알람. 로그와 알람을 따로 접는 목록으로, 서버 순서(횟수 많은 순) 그대로
type NewAlarm = { pm: string | null; alarm_id: string | null; count: number; processes: number; job_id: string; event_id: string; execution_id?: string; severity?: string | null; message?: string | null }
type NewEvent = { pm: string | null; submodule: string | null; level: 'WARN' | 'ERROR'; template: string; count: number; processes: number; job_id: string; event_id: string; execution_id?: string }
// badge: 앞에 두는 뱃지(로그는 수준, 알람은 원문 [Severity:N] 값 — 단계 의미는 해석하지 않는다), tone: 뱃지 색
// process: 그 줄이 든 비교 공정(공정별 이상 분석으로 갈 때). -545 초기 응답에는 없다
export type NewFinding = { badge: string; tone: 'error' | 'warn' | 'alarm'; title: string; context: string; count: number; processes: number; job_id: string; event_id: string; process?: string }
export type FindingGroup = { key: 'events' | 'alarms'; title: string; rows: NewFinding[] }
export function findingGroups(heat: { new_alarms?: NewAlarm[]; new_events?: NewEvent[] }): FindingGroup[] {
  const { new_alarms: alarms = [], new_events: events = [] } = heat  // 옛 응답(-545 전)에는 없다
  return [
    { key: 'events', title: '정상 기준에 없던 로그', rows: events.map(x => ({ badge: x.level, tone: x.level === 'ERROR' ? 'error' as const : 'warn' as const, title: x.template, context: [x.pm, x.submodule].filter(Boolean).join(' / '), count: x.count, processes: x.processes, job_id: x.job_id, event_id: x.event_id, process: x.execution_id })) },
    { key: 'alarms', title: '정상 기준에 없던 알람', rows: alarms.map(x => ({ badge: x.severity ? `Severity ${x.severity}` : '알람', tone: 'alarm' as const, title: [x.alarm_id ?? 'ID 미기록', x.message].filter(Boolean).join(' · '), context: x.pm ?? 'PM 미기록', count: x.count, processes: x.processes, job_id: x.job_id, event_id: x.event_id, process: x.execution_id })) },
  ]
}

// -545 경고만 짧게. 기준 자체의 경고(low_sample_count 등)는 고른 칸 상세에, 표본 없음(samples_unavailable)은 빈 목록 문구에 있으니 null
export function newFindingWarning(value: string): string | null {
  const [code, n] = value.split(':')
  if (code === 'samples_deleted') return `학습 분석 ${n}개 삭제됨`
  if (value === 'alarm_unobserved:baseline') return '정상 표본 알람 일부 미확인'
  if (value === 'alarm_unobserved:compared') return '고른 공정 알람 일부 미확인'
  if (code === 'new_alarms_truncated') return `알람 ${n}종 중 500종 표시`
  if (code === 'new_events_truncated') return `로그 ${n}종 중 500종 표시`
  return null
}
