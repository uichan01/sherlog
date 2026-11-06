// 셀과 범례가 같은 양 끝 색을 사용한다. ±3σ 밖은 끝 색으로 표시한다.
export function heatmapBackground(sigma: number | null): string | undefined {
  if (sigma === null) return undefined
  const strength = Math.min(3, Math.abs(sigma)) / 3 * 100
  return `color-mix(in srgb, var(${sigma < 0 ? '--heatmap-low' : '--heatmap-high'}) ${strength}%, var(--surface))`
}
