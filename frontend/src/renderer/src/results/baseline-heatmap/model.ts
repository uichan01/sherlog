export interface HeatmapItem { key: string; label: string; unit: string; category: 'duration' | 'parameter'; occurrence: number }
export interface Measurement { value: number | null; unit: string; evidence: string }
export interface HeatmapRun { id: string; label: string; complete: boolean; values: Record<string, Measurement | undefined> }
export interface HeatmapData { source: 'mock'; context: string; scopeLabel: string; name: string; version: number; training: HeatmapRun[]; targets: HeatmapRun[]; items: HeatmapItem[] }
export interface HeatmapAdapter { load(context: string, signal: AbortSignal): Promise<HeatmapData> }
export function stats(training: HeatmapRun[], ids: string[], item: HeatmapItem) {
  const selected = training.filter(run => ids.includes(run.id) && run.complete)
  const values = selected.flatMap(run => { const m = run.values[item.key]; return m && m.unit === item.unit && m.value !== null && Number.isFinite(m.value) && (item.category !== 'duration' || m.value >= 0) ? [m.value] : [] })
  const mean = values.length ? values.reduce((avg, value, index) => avg + (value - avg) / (index + 1), 0) : null
  const sigma = mean === null ? null : Math.hypot(...values.map(value => (value - mean) / Math.sqrt(values.length)))
  return { mean, sigma, count: values.length, missing: selected.length - values.length }
}
export function heatCell(measurement: Measurement | undefined, item: HeatmapItem, reference: ReturnType<typeof stats>) {
  const value = measurement?.value ?? null
  let reason = !measurement || value === null || !Number.isFinite(value) ? '항목 결측' : measurement.unit !== item.unit ? '단위 불일치 · 자동 환산하지 않아요' : item.category === 'duration' && value < 0 ? '유효하지 않은 수행 시간' : reference.mean === null || reference.sigma === null ? '학습 표본 없음' : reference.sigma === 0 ? 'σ가 0이라 편차를 계산할 수 없어요' : ''
  const raw = reason ? null : (value! - reference.mean!) / reference.sigma!
  if (raw !== null && !Number.isFinite(raw)) reason = '계산 가능한 숫자 범위 초과'
  const sigma = reason ? null : Math.abs(raw!) < 1e-12 ? 0 : raw
  return { value, sigma, reason, tone: sigma === null ? 'missing' : sigma < 0 ? 'low' : sigma >= 3 ? 'high' : sigma > 0 ? 'warm' : 'neutral', outside: sigma !== null && Math.abs(sigma) > 3 }
}
export function trainingProblem(data: HeatmapData, ids: string[], name: string) {
  if (!name.trim() || name.trim().length > 60) return '기준 이름을 1~60자로 입력해 주세요.'
  if (!ids.length || new Set(ids).size !== ids.length || ids.some(id => !data.training.some(run => run.id === id && run.complete))) return '완료 학습 실행을 1개 이상 골라 주세요.'
  if (data.items.some(item => stats(data.training, ids, item).count === 0)) return '모든 항목에 유효한 학습 표본이 필요해요.'
  return ''
}
