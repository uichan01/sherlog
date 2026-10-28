import { groupScopeKey, type ComparisonCell, type ComparisonGroup, type ComparisonRow, type ComparisonSeed, type StepSample } from './types.ts'

export const completeRuns = (group: ComparisonGroup) => group.runs.filter(run => run.pairing === 'paired' && run.endStatus === 'normal')
export function eligibility(group: ComparisonGroup, seed: ComparisonSeed): string {
  if (group.recipe !== seed.recipe) return '레시피가 달라요.'
  if (group.process !== seed.process) return '공정 유형이 달라요.'
  if (group.profileId !== seed.profileId || group.profileVersion !== seed.profileVersion) return '프로파일 버전이 달라요.'
  if (group.access !== 'available') return '접근 권한이 없어요 · 합성 예시'
  if (!completeRuns(group).length) return '완료 공정이 없어요.'
  if (new Set(group.runs.map(run => run.id)).size !== group.runs.length) return '실행 ID가 중복됐어요.'
  return ''
}
export function groupProblem(groups: ComparisonGroup[], seed: ComparisonSeed): string {
  if (groups.length < 2 || groups.length > 6) return '비교할 공정군은 2~6개여야 해요.'
  if (new Set(groups.map(groupScopeKey)).size !== groups.length || new Set(groups.map(group => group.id)).size !== groups.length) return '같은 공정군을 중복해서 비교할 수 없어요.'
  return groups.map(group => eligibility(group, seed)).find(Boolean) || ''
}
export function difference(mean: number | null, reference: number | null) {
  if (mean === null || reference === null || !Number.isFinite(mean) || !Number.isFinite(reference)) return { deltaSeconds: null, deltaPercent: null, deltaReason: '비교할 값이나 기준이 없어요.', tone: 'none' as const }
  const deltaSeconds = mean - reference
  if (reference === 0) return { deltaSeconds, deltaPercent: null, deltaReason: '기준이 0이라 편차율을 계산할 수 없어요.', tone: 'none' as const }
  const raw = 100 * deltaSeconds / Math.abs(reference)
  if (!Number.isFinite(raw)) return { deltaSeconds: Number.isFinite(deltaSeconds) ? deltaSeconds : null, deltaPercent: null, deltaReason:'편차율이 계산 가능한 숫자 범위를 벗어났어요.', tone:'none' as const }
  const deltaPercent = Number(raw.toFixed(12)), absolute = Math.abs(deltaPercent)
  return { deltaSeconds, deltaPercent, deltaReason: '', tone: absolute >= 10 ? 'red' as const : absolute >= 5 ? 'orange' as const : 'none' as const }
}
function statistics(group: ComparisonGroup, step: StepSample): ComparisonCell {
  const runs = completeRuns(group), values: number[] = []
  let missing = 0, invalid = 0, mismatch = false, duplicate = false
  for (const run of runs) {
    const samples = run.steps.filter(item => item.key === step.key && item.occurrence === step.occurrence)
    if (samples.length > 1) { duplicate = true; continue }
    const sample = samples[0]
    if (!sample) { missing++; continue }
    if (sample.unit !== step.unit) { mismatch = true; continue }
    if (sample.value === null || !Number.isFinite(sample.value) || sample.value < 0) { invalid++; continue }
    values.push(sample.value)
  }
  const reason = duplicate ? '같은 단계·회차가 중복됐어요.' : mismatch ? '단위가 일치하지 않아요. 자동 환산하지 않아요.' : !values.length ? '유효한 수행 시간이 없어요 · 결측' : ''
  const mean = reason ? null : values.reduce((average,value,index) => average + (value - average) / (index + 1), 0)
  return { groupId: group.id, mean, stddev: mean === null ? null : Math.hypot(...values.map(value => (value - mean) / Math.sqrt(values.length))), count: values.length, missing: missing + invalid, excluded: group.runs.length - runs.length, reason,
    warning: [missing ? `${missing}개 실행에서 항목 없음` : '', invalid ? `${invalid}개 값 결측/유효하지 않음` : '', values.length < 5 ? '유효 표본 5개 미만 · 합성' : ''].filter(Boolean).join(' · '), ...difference(null, null) }
}
export function compareGroups(groups: ComparisonGroup[], seed: ComparisonSeed, basis: 'median' | 'first'): { problem: string; rows: ComparisonRow[] } {
  const problem = groupProblem(groups, seed)
  if (problem) return { problem, rows: [] }
  const steps = new Map<string, StepSample>()
  // The first encountered unit identifies a row; differing units are explicitly incomparable.
  for (const group of groups) for (const run of completeRuns(group)) for (const step of run.steps) if (!steps.has(JSON.stringify([step.key, step.occurrence]))) steps.set(JSON.stringify([step.key, step.occurrence]), step)
  const rows = [...steps.entries()].map(([id, step]) => {
    const cells = groups.map(group => statistics(group, step)), means = cells.flatMap(cell => cell.mean === null ? [] : [cell.mean]).sort((a,b) => a - b)
    const reference = basis === 'first' ? cells[0].mean : !means.length ? null : means.length % 2 ? means[(means.length - 1) / 2] : means[means.length / 2 - 1] / 2 + means[means.length / 2] / 2
    return { id, key: step.key, occurrence: step.occurrence, label: step.label, unit: step.unit, reference, cells: cells.map(cell => ({ ...cell, ...difference(cell.mean, reference) })) }
  }).sort((a,b) => a.key.localeCompare(b.key) || a.occurrence - b.occurrence)
  return { problem: '', rows }
}
export function topDifferences(rows: ComparisonRow[]) {
  return rows.flatMap(row => {
    const cell = row.cells.filter(cell => cell.deltaPercent !== null).sort((a,b) => Math.abs(b.deltaPercent!) - Math.abs(a.deltaPercent!))[0]
    return cell ? [{ row, cell }] : []
  }).sort((a,b) => Math.abs(b.cell.deltaPercent!) - Math.abs(a.cell.deltaPercent!) || a.row.key.localeCompare(b.row.key) || a.row.occurrence - b.row.occurrence).slice(0, 4)
}
