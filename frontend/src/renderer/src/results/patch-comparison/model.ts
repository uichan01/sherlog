import type { PatchComparisonDataset, PatchDuration, PatchEventChange } from './types.ts'

export function patchSummary(data: PatchComparisonDataset) {
  const added = data.events.filter(row => row.kind === 'added').length
  const removed = data.events.filter(row => row.kind === 'removed').length
  const changedDurations = data.durations.filter(row => Math.abs(row.after - row.before) >= .5)
  return { added, removed, changedDurations, errorDelta: data.errorRate.after - data.errorRate.before }
}

export function durationDelta(row: PatchDuration) {
  const delta = row.after - row.before
  return { delta, notable: Math.abs(delta) >= .5, label: `${delta > 0 ? '+' : ''}${delta.toFixed(1)}s` }
}

export function eventKindLabel(kind: PatchEventChange['kind']) {
  return kind === 'added' ? '새로 생김' : kind === 'removed' ? '사라짐' : '순서 바뀜'
}

export function evidenceCount(data: PatchComparisonDataset) {
  return data.events.reduce((sum, row) => sum + row.evidence.length, 0)
}

export function chartPoints(values: number[], min: number, max: number, width = 760, height = 190) {
  if (!values.length) return ''
  const span = max - min || 1
  return values.map((value, index) => `${(index / Math.max(1, values.length - 1) * width).toFixed(1)},${(height - (value - min) / span * height).toFixed(1)}`).join(' ')
}
