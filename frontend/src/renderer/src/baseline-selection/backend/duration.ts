export function readableDuration(ms: number | null): string {
  if (ms === null) return '계산 불가'
  const number = (value: number) => value.toLocaleString('ko-KR', { maximumFractionDigits: 3 })
  const sign = ms < 0 ? '−' : ''
  const value = Math.abs(ms)
  if (value < 1000) return `${sign}${number(value)}밀리초`
  const hours = Math.floor(value / 3600000)
  const minutes = Math.floor(value % 3600000 / 60000)
  const seconds = Number((value % 60000 / 1000).toFixed(3))
  return sign + [hours ? `${hours}시간` : '', minutes ? `${minutes}분` : '', seconds ? `${number(seconds)}초` : ''].filter(Boolean).join(' ')
}
