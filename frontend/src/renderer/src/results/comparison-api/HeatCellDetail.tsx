import type { ApiBaselineCell, ApiBaselineItem, ApiCitation } from '../../../../shared/api-types.ts'
import { heatmapBackground } from './heatmapPresentation.ts'

const RANGE: Record<string, string> = { min_max: '표본 최소~최대', mean_3sigma: '평균 ± 3σ', percent: '평균 ± 비율', manual: '직접 입력' }
const WHY: Record<string, string> = { zero_stddev: '기준 표본의 값이 모두 같아 표준편차가 0이라 σ로 나눌 수 없습니다', missing_item: '이 공정에서 이 항목이 관측되지 않았습니다', unit_mismatch: '기준과 이 공정의 단위가 다릅니다', reference_unavailable: '기준에 이 항목이 없습니다' }
const STEPS = [-3, -2, -1, 0, 1, 2, 3]

type Props = {
  process: string
  column: string
  cell: ApiBaselineCell
  item: ApiBaselineItem | undefined
  version: number
  format: (value: number | null) => string     // 화면 표시(초는 소수 1자리)
  precise: (value: number) => string           // 계산식용(초는 소수 3자리)
  delta: (value: number) => string             // 부호 붙은 차이
  reason: (value: string | null) => string
  onSource: (ref: ApiCitation) => void       // 기준 표본의 원문 줄을 맵 아래 원문 영역에 연다
  busy: boolean
  deleted: number                             // 학습 표본 분석이 지워진 수(그 원문은 없음)
}

// -494: 고른 칸 하나의 수치와 "왜 이 색인가"(정상 기준과의 차이를 σ로 나눈 값이 색을 정한다). 통계는 서버 값 그대로 쓴다
export function HeatCellDetail({ process, column, cell, item, version, format, precise, delta, reason, onSource, busy, deleted }: Props) {
  const sigma = cell.sigma
  const signed = sigma === null ? '' : `${sigma > 0 ? '+' : ''}${sigma.toLocaleString('ko-KR', { maximumFractionDigits: 3 })}σ`
  const outside = !!item && cell.value !== null && (cell.value < item.lower || cell.value > item.upper)
  const marker = sigma === null ? null : Math.max(-3.5, Math.min(3.5, sigma))
  return <div className="heat-detail-body" role="region" aria-label="비교 선택 상세">
    <div className="heat-detail-head"><p className="caption mono-2">{process}</p><h3 className="title-3">{column}</h3></div>
    <p className="heat-detail-figure"><strong>{format(cell.value)}</strong><span>{sigma === null ? 'σ 계산 불가' : signed}</span></p>
    {item && cell.value !== null && <p className="heat-detail-delta">정상 기준 평균보다 <strong>{delta(cell.value - item.mean)}</strong></p>}
    <section className="heat-why" aria-label="왜 이 색인가">
      <h4>왜 이 색인가</h4>
      <div className="heat-why-scale" aria-hidden="true">{STEPS.map(s => <i key={s} style={{ background: heatmapBackground(s) }}/>)}{marker !== null && <b style={{ left: `${(marker + 3.5) / 7 * 100}%` }}/>}</div>
      <div className="heat-why-ticks" aria-hidden="true">{STEPS.map(s => <span key={s}>{s === 0 ? '0' : `${s > 0 ? '+' : '−'}${Math.abs(s)}σ`}</span>)}</div>
      {sigma !== null && item && cell.value !== null
        ? <p className="heat-why-formula">({precise(cell.value)} − 평균 {precise(item.mean)}) ÷ 표준편차 {precise(item.stddev)} = <strong>{signed}</strong>{Math.abs(sigma) > 3 ? ' · ±3σ를 넘으면 끝 색' : ''}</p>
        : <p className="heat-why-formula">σ 계산 불가({reason(cell.reason) || '이유 없음'}). {WHY[cell.reason ?? ''] ?? '서버가 σ를 내지 않았습니다'}. 진한 회색으로 표시합니다.</p>}
    </section>
    {item && <section className="heat-baseline" aria-label="정상 기준">
      <h4>정상 기준 v{version}</h4>
      <dl>
        <dt>평균</dt><dd>{format(item.mean)}</dd>
        <dt>표준편차</dt><dd>{format(item.stddev)}</dd>
        <dt>표본</dt><dd>{item.sample_count}개 · 최소 {format(item.min)} · 최대 {format(item.max)}</dd>
        <dt>허용 범위</dt><dd>{format(item.lower)} ~ {format(item.upper)} <span className="caption">({RANGE[item.range.mode] ?? item.range.mode})</span>{outside && <span className="heat-outside">범위 밖</span>}</dd>
      </dl>
      {item.sample_refs.length > 0 && <details className="heat-baseline-refs"><summary>기준 표본의 원문 {item.sample_refs.length}줄</summary>
        <div>{item.sample_refs.map((ref, i) => <button key={i} type="button" disabled={busy} onClick={() => onSource(ref)}>{ref.source_file.split('/').pop()} {ref.line_no}행 · {ref.ts?.slice(5, 19).replace('T', ' ') ?? '—'}</button>)}</div>
      </details>}
      {deleted > 0 && <p className="caption">학습 표본 분석 {deleted}개 삭제됨 · 그 원문 없음</p>}
    </section>}
  </div>
}
