export function HeatmapLegend() {
  return <div className="actual-heatmap-legend" role="group" aria-label="히트맵 색상 범례">
    <div className="actual-heatmap-legend-labels"><span>파랑 · 기준보다 낮음 (−)</span><span>기준 평균</span><span>빨강 · 기준보다 높음 (+)</span></div>
    <div className="actual-heatmap-legend-bar" role="img" aria-label="편차 색상: 음수는 파랑 −3σ, 기준 평균은 0, 양수는 빨강 +3σ로 이어지는 그라데이션"/>
    <div className="actual-heatmap-legend-ticks" aria-hidden="true">{['−3σ', '−2σ', '−1σ', '0', '+1σ', '+2σ', '+3σ'].map(value => <span key={value}>{value}</span>)}</div>
    <p className="caption">σ는 기준 평균에서 표준편차 몇 배만큼 떨어졌는지 나타냅니다. ±3σ 밖은 막대 끝 색으로 표시합니다.</p>
    <p className="caption actual-heatmap-unavailable"><i aria-hidden="true"/>진한 회색 · 계산 불가 (0 편차와 다름)</p>
  </div>
}
