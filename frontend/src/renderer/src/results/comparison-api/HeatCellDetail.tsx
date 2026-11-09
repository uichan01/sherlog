import type { ApiBaselineCell, ApiBaselineItem, ApiCitation } from '../../../../shared/api-types.ts'
import { heatmapBackground } from './heatmapPresentation.ts'

const RANGE: Record<string, string> = { min_max: '표본 최소~최대', mean_3sigma: '평균 ± 3σ', percent: '평균 ± 비율', manual: '직접 입력' }
const STEPS = [-3, -2, -1, 0, 1, 2, 3]

type Props = {
  process: string
  column: string
  cell: ApiBaselineCell
  item: ApiBaselineItem | undefined
  version: number
  format: (value: number | null) => string     // 화면 표시(초는 소수 1자리)
  delta: (value: number) => string             // 부호 붙은 차이
  reason: (value: string | null) => string
  onSource: (ref: ApiCitation) => void       // 기준 표본의 원문 줄을 맵 아래 원문 영역에 연다
  busy: boolean
  deleted: number                             // 학습 표본 분석이 지워진 수(그 원문은 없음)
}

// -494: 고른 칸 하나의 수치(값·σ, 색 막대)와 그 색을 정한 정상 기준. 통계는 서버 값 그대로 쓴다
export function HeatCellDetail({ process, column, cell, item, version, format, delta, reason, onSource, busy, deleted }: Props) {
  const sigma = cell.sigma
  const signed = sigma === null ? '' : `${sigma > 0 ? '+' : ''}${sigma.toLocaleString('ko-KR', { maximumFractionDigits: 3 })}σ`
  const outside = !!item && cell.value !== null && (cell.value < item.lower || cell.value > item.upper)
  return <div className="heat-detail-body" role="region" aria-label="비교 선택 상세">
    <div className="heat-detail-head"><p className="caption mono-2">{process}</p><h3 className="title-3">{column}</h3></div>
    <p className="heat-detail-figure"><strong>{format(cell.value)}</strong><span>{sigma === null ? `σ 계산 불가${cell.reason ? ` · ${reason(cell.reason)}` : ''}` : signed}</span></p>
    {/* 색 막대 위 ▼가 이 칸의 σ 위치(±3σ 밖은 막대 끝 바깥쪽) */}
    <div className="heat-detail-scale" aria-hidden="true">{STEPS.map(s => <i key={s} title={s === 0 ? '기준 평균(0σ)' : `${s > 0 ? '+' : '−'}${Math.abs(s)}σ`} style={{ background: heatmapBackground(s) }}/>)}
      {sigma !== null && <b style={{ left: `${(Math.max(-3.5, Math.min(3.5, sigma)) + 3.5) / 7 * 100}%` }}/>}</div>
    {item && cell.value !== null && <p className="heat-detail-delta">정상 기준 평균보다 <strong>{delta(cell.value - item.mean)}</strong></p>}
    {item && <section className="heat-baseline" aria-label="정상 기준">
      <h4>정상 기준 v{version}</h4>
      <dl>
        <dt>평균</dt><dd>{format(item.mean)}</dd>
        <dt>표준편차</dt><dd>{format(item.stddev)}</dd>
        <dt>표본</dt><dd>{item.sample_count}개 · 최소 {format(item.min)} · 최대 {format(item.max)}</dd>
        <dt>허용 범위</dt><dd>{format(item.lower)} ~ {format(item.upper)} <span className="caption">({RANGE[item.range.mode] ?? item.range.mode})</span>{outside && <span className="heat-outside">범위 밖</span>}</dd>
      </dl>
      {item.sample_refs.length > 0 && <details className="heat-baseline-refs"><summary>기준을 만든 정상 공정 {item.sample_count}개의 원문 {item.sample_refs.length}줄</summary>
        <div>{item.sample_refs.map((ref, i) => <button key={i} type="button" disabled={busy} onClick={() => onSource(ref)}>{ref.source_file.split('/').pop()} {ref.line_no}행 · {ref.ts?.slice(5, 19).replace('T', ' ') ?? '—'}</button>)}</div>
      </details>}
      {deleted > 0 && <p className="caption">학습 표본 분석 {deleted}개 삭제됨 · 그 원문 없음</p>}
    </section>}
  </div>
}
