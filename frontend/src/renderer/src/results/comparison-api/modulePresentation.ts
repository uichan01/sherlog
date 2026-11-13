import type { ApiModuleCell } from '../../../../shared/api-types.ts'
import { comparisonBand, type ComparisonBand, type ComparisonLimits } from '../comparisonBands.ts'

export function modulePresentation(cells: readonly ApiModuleCell[], limits: ComparisonLimits) {
  const bands = new Map<ApiModuleCell, ComparisonBand>()
  const worstByStep = new Map<string, { cell: ApiModuleCell; size: number }>()
  let largest: ApiModuleCell | null = null
  let largestSize = 0

  for (const cell of cells) {
    const band = cell.band === 'unavailable' ? 'unavailable' : comparisonBand(cell.delta_percent, limits)
    bands.set(cell, band)
    if (band === 'unavailable' || cell.delta_percent === null) continue
    const size = Math.abs(cell.delta_percent)
    if (size > largestSize) {
      largest = cell
      largestSize = size
    }
    if (band === 'none') continue
    const step = JSON.stringify([cell.key, cell.occurrence])
    if (size > (worstByStep.get(step)?.size ?? -1)) worstByStep.set(step, { cell, size })
  }

  const top = [...worstByStep.values()].sort((a, b) => b.size - a.size ||
    (a.cell.key < b.cell.key ? -1 : a.cell.key > b.cell.key ? 1 : 0) ||
    a.cell.occurrence - b.cell.occurrence).slice(0, 4).map(({ cell }) => cell)
  return { bands, largest, top }
}
