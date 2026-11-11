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

// -545: 정상 기준 표본 공정에는 없고 고른 공정 안에서 나온 알람·WARN/ERROR 로그. 알람과 로그를 한 목록에 횟수 많은 순으로
type NewAlarm = { pm: string | null; alarm_id: string | null; count: number; processes: number; job_id: string; event_id: string }
type NewEvent = { pm: string | null; submodule: string | null; level: 'WARN' | 'ERROR'; template: string; count: number; processes: number; job_id: string; event_id: string }
export type NewFinding = { kind: '알람' | 'WARN' | 'ERROR'; title: string; context: string; count: number; processes: number; job_id: string; event_id: string }
export function newFindings(heat: { new_alarms: NewAlarm[]; new_events: NewEvent[] }): NewFinding[] {
  const { new_alarms: alarms = [], new_events: events = [] } = heat  // 옛 응답(-545 전)에는 없다
  return [
    ...alarms.map(x => ({ kind: '알람' as const, title: `알람 ${x.alarm_id ?? 'ID 미기록'}`, context: x.pm ?? 'PM 미기록', count: x.count, processes: x.processes, job_id: x.job_id, event_id: x.event_id })),
    ...events.map(x => ({ kind: x.level, title: x.template, context: [x.pm, x.submodule].filter(Boolean).join(' / '), count: x.count, processes: x.processes, job_id: x.job_id, event_id: x.event_id })),
  ].sort((a, b) => b.count - a.count)  // 안정 정렬: 횟수가 같으면 알람 먼저, 그다음 서버 순서
}

// -545 경고만 문장으로. 기준 자체의 경고(low_sample_count 등)는 고른 칸 상세에 있으니 null
export function newFindingWarning(value: string): string | null {
  const [code, n] = value.split(':')
  if (code === 'samples_deleted') return `학습 분석 ${n}개가 삭제돼 남은 표본 공정만 정상으로 봤어요`
  if (code === 'samples_unavailable') return '학습 분석이 모두 삭제돼 정상 기준 표본과 비교하지 못했어요'
  if (value === 'alarm_unobserved:baseline') return '정상 기준 표본 쪽 알람 파일을 다 읽지 못해, 이미 있던 알람이 새로 뜬 것처럼 보일 수 있어요'
  if (value === 'alarm_unobserved:compared') return '고른 공정 쪽 알람 파일을 다 읽지 못해, 새로 뜬 알람을 놓쳤을 수 있어요'
  if (code === 'new_alarms_truncated') return `알람 ${n}종 중 500종만 보여요`
  if (code === 'new_events_truncated') return `로그 ${n}종 중 500종만 보여요`
  return null
}
