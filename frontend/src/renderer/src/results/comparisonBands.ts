export type ComparisonBand = 'none' | 'orange' | 'red' | 'unavailable'
export type ComparisonLimits = Readonly<Record<'orange' | 'red', number>>

export const defaultComparisonLimits: ComparisonLimits = { orange: 5, red: 10 }
export const comparisonBandLabels: Record<ComparisonBand, string> = {
  none: '차이 작음', orange: '주의', red: '큰 차이', unavailable: '비교 불가',
}

export function comparisonBand(percent: number | null, { orange, red }: ComparisonLimits): ComparisonBand {
  if (percent === null) return 'unavailable'
  const size = Math.abs(percent)
  return size >= red ? 'red' : size >= orange ? 'orange' : 'none'
}
