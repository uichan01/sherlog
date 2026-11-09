import { heatmapBackground } from './heatmapPresentation.ts'

// -494: 그라데이션 막대 대신 칸과 같은 색 일곱 칸(−3σ~+3σ). 끝과 중간만 이름을 붙인다
const STEPS = [-3, -2, -1, 0, 1, 2, 3]
export function HeatmapLegend() {
  return <div className="actual-heatmap-legend" role="group" aria-label="히트맵 색상 범례">
    <div className="actual-heatmap-legend-scale" role="img" aria-label="기준보다 낮으면 파랑, 기준 평균 근처는 흰색, 높으면 빨강. −3σ부터 +3σ까지 1σ마다 진해진다">
      <span>낮음</span>
      {STEPS.map(sigma => <span key={sigma} className="actual-heatmap-legend-step"><i style={{ background: heatmapBackground(sigma) }}/><small>{sigma === 0 ? '0' : `${sigma > 0 ? '+' : '−'}${Math.abs(sigma)}σ`}</small></span>)}
      <span>높음</span>
    </div>
    <p className="caption actual-heatmap-unavailable"><i aria-hidden="true"/>계산 불가<i className="is-empty" aria-hidden="true"/>관측 항목 없음</p>
  </div>
}
