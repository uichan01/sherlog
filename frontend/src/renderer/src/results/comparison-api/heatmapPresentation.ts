// 셀과 범례가 같은 양 끝 색을 사용한다. ±3σ 밖은 끝 색으로 표시한다.
export function heatmapBackground(sigma: number | null): string | undefined {
  if (sigma === null) return undefined
  const strength = Math.min(3, Math.abs(sigma)) / 3 * 100
  return `color-mix(in srgb, var(${sigma < 0 ? '--heatmap-low' : '--heatmap-high'}) ${strength}%, var(--surface))`
}

// -494: 칸은 색만 칠한다. 맞춤(배율 1)은 모든 열이 가로로 들어오고, 행은 보이는 높이에 들어오면 모두 보인다(넘치면 세로 스크롤).
// 칸이 너무 크거나 작아지지 않게 맞춤 칸은 6~72px × 8~28px, 확대해도 160px × 56px까지다
export const HEAT_ZOOMS = [1, 1.5, 2, 3, 4] as const
export const zoomName = (index: number) => index ? `${HEAT_ZOOMS[index]}배` : '맞춤'
const clamp = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value))

export function heatCellSize(box: { width: number; height: number; rows: number; columns: number; label: number; zoom: number }) {
  // 칸 사이 1px 선도 폭에 넣는다(빠뜨리면 맞춤 화면에 1px 가로 스크롤이 생긴다)
  const width = clamp(Math.floor((box.width - box.label - box.columns - 1) / Math.max(1, box.columns)), 6, 72)
  const height = clamp(Math.floor((box.height - box.rows) / Math.max(1, box.rows)), 8, 28)
  return { width: Math.min(Math.round(width * box.zoom), 160), height: Math.min(Math.round(height * box.zoom), 56) }
}

// 칸이 이름보다 좁으면 이름을 몇 칸마다 하나만 쓴다(축 눈금처럼). 나머지 이름은 hover·오른쪽 상세에 있다
export const labelEvery = (size: number, need: number) => Math.max(1, Math.ceil(need / Math.max(1, size)))

// 공정 ID 열 폭: 가장 긴 ID가 굵게 표시돼도 들어가게, 96~260px
export const rowLabelWidth = (labels: string[]) => clamp(Math.max(0, ...labels.map(label => label.length)) * 8 + 20, 96, 260)

// 열 머리는 짧게: 공정 전체 → 전체, Step 3 → S3, 같은 Step이 다시 나오면 S3#2. 전체 이름(Step 3 · 이름)은 hover·상세에서 보인다
export function shortStepLabel(column: { key: string; occurrence: number }) {
  const step = /^step:([0-9]+):/.exec(column.key)
  const name = column.key === 'process' ? '전체' : step ? `S${step[1]}` : (column.key.split(':').pop() ?? column.key).slice(0, 6)
  return column.occurrence > 1 ? `${name}#${column.occurrence}` : name
}
