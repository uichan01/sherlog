import { heatmapBackground } from './heatmapPresentation.ts'

// -494: 한 줄 범례. 칸과 같은 색 일곱 칸(−3σ~+3σ, 칸마다 이름은 hover)과 끝 이름, 계산 불가·관측 항목 없음
const STEPS = [-3, -2, -1, 0, 1, 2, 3]
const name = (sigma: number) => sigma === 0 ? '기준 평균(0σ)' : `${sigma > 0 ? '+' : '−'}${Math.abs(sigma)}σ`
export function HeatmapLegend() {
  return <div className="actual-heatmap-legend" role="group" aria-label="히트맵 색상 범례">
    <span className="actual-heatmap-legend-scale" role="img" aria-label="기준보다 낮으면 파랑, 기준 평균 근처는 가운데 색, 높으면 빨강. −3σ부터 +3σ까지 1σ마다 진해진다">
      <span>낮음 −3σ</span>
      {STEPS.map(sigma => <i key={sigma} title={name(sigma)} style={{ background: heatmapBackground(sigma) }}/>)}
      <span>+3σ 높음</span>
    </span>
    <span className="actual-heatmap-legend-item"><i className="is-unavailable" aria-hidden="true"/>계산 불가</span>
    <span className="actual-heatmap-legend-item"><i className="is-empty" aria-hidden="true"/>관측 항목 없음</span>
  </div>
}
