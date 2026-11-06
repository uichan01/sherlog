import { defaultRange, type BaselineDraft, type CreationScope, type RangePreview, type TrainingData, type TrainingItem, type TrainingRun } from './types.ts'

export function eligible(run: TrainingRun, scope: CreationScope): boolean {
  return run.status === 'completed' && run.moduleId === scope.reading.logs.moduleId && run.profileId === scope.reading.profile.id && run.recipe === scope.recipe && run.processType === scope.processType
}
function numeric(text: string): number | null { return /^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(text.trim()) && Number.isFinite(Number(text)) ? Number(text) : null }
export function previewRange(item: TrainingItem, runs: TrainingRun[], input = defaultRange()): RangePreview {
  const values = runs.map(run => run.values[item.id]).filter((value): value is number => typeof value === 'number' && Number.isFinite(value))
  const empty: RangePreview = { item, count: values.length, mean: null, sigma: null, automatic: null, applied: null, adjusted: false, error: '' }
  if (!runs.length || values.length !== runs.length) return { ...empty, error: '선택한 모든 실행에 유효한 값 필요' }
  const mean = values.reduce((sum, value) => sum + value / values.length, 0)
  const sigma = Math.sqrt(values.reduce((sum, value) => sum + (value - mean) ** 2 / values.length, 0))
  const automatic: [number, number] = input.automatic === 'sigma' ? [mean - 3 * sigma, mean + 3 * sigma] : [Math.min(...values), Math.max(...values)]
  const result: RangePreview = { ...empty, mean, sigma, automatic, applied: automatic }
  if (![mean, sigma, ...automatic].every(Number.isFinite)) return { ...empty, error: '계산 가능한 수치 범위 벗어남' }
  if (input.mode === 'percent') {
    const percent = numeric(input.percent)
    if (percent === null || percent <= 0 || percent > 50) return { ...result, error: '비율은 0 초과 50 이하 · 자동 범위 유지' }
    if (mean === 0) return { ...result, error: '평균이 0이면 ±% 적용 불가 · 자동 범위 유지' }
    const delta = Math.abs(mean) * percent / 100
    if (![mean - delta, mean + delta].every(Number.isFinite)) return { ...result, error: '조정 범위가 계산 한계 벗어남 · 자동 범위 유지' }
    return { ...result, adjusted: true, applied: [mean - delta, mean + delta] }
  }
  if (input.mode === 'manual') {
    const lower = numeric(input.lower), upper = numeric(input.upper)
    if (lower === null || upper === null || lower >= upper) return { ...result, error: '유한한 하한 < 상한 필요 · 자동 범위 유지' }
    return { ...result, adjusted: true, applied: [lower, upper] }
  }
  return result
}
export function previews(data: TrainingData, scope: CreationScope, draft: BaselineDraft): RangePreview[] {
  const runs = data.runs.filter(run => draft.runIds.includes(run.id) && eligible(run, scope))
  return data.items.filter(item => draft.ranges[item.id]).map(item => previewRange(item, runs, draft.ranges[item.id]))
}
export function draftProblem(data: TrainingData, scope: CreationScope, draft: BaselineDraft): string {
  if (!draft.name.trim() || draft.name.length > 60) return '기준 이름은 1~60자'
  if (!draft.runIds.length || new Set(draft.runIds).size !== draft.runIds.length || draft.runIds.some(id => !data.runs.some(run => run.id === id && eligible(run, scope)))) return '같은 모듈·레시피·공정·프로파일의 완료 실행 1개 이상 선택'
  const keys = Object.keys(draft.ranges)
  if (!keys.length || keys.some(id => !data.items.some(item => item.id === id))) return '기준에 넣을 항목 1개 이상 선택'
  if (keys.some(id => !['auto', 'percent', 'manual'].includes(draft.ranges[id].mode) || !['minmax', 'sigma'].includes(draft.ranges[id].automatic))) return '범위 조정 방식 확인 필요'
  if (previews(data, scope, draft).some(row => row.error || !row.applied)) return '정상 범위의 입력 오류와 유효값 누락 확인 필요'
  return ''
}
