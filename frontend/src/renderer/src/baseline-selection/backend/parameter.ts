import type { ApiBaselineItemRequest, ApiRangePolicy } from '../../../../shared/api-types.ts'

// Keys are exact parsed owner/name values; do not infer them from file or folder names.
export function parameterItem(owner: string, name: string, unit: string): ApiBaselineItemRequest {
  const parts = [owner.trim(), name.trim()]
  if (!parts[1] || parts.some(x => /[:\r\n]/.test(x)) || parts.some(x => x.length > 200) || unit.trim().length > 80 || /[\r\n]/.test(unit)) {
    throw Error('센서 이름을 입력하고 값 주인·이름에 콜론이나 줄바꿈이 없는지 확인해 주세요.')
  }
  return { key: `param:${parts.filter(Boolean).join(':')}`, occurrence: 1, kind: 'parameter', unit: unit.trim() || 'unknown', range: { mode: 'min_max' } }
}

export function validRange(range: ApiRangePolicy, kind: ApiBaselineItemRequest['kind']): boolean {
  if (range.mode === 'percent') return Number.isFinite(range.percent) && range.percent! > 0 && range.percent! <= 50
  if (range.mode === 'manual') return Number.isFinite(range.lower) && Number.isFinite(range.upper) && range.lower! < range.upper! && (kind === 'parameter' || range.lower! >= 0)
  return range.mode === 'min_max' || range.mode === 'mean_3sigma'
}
