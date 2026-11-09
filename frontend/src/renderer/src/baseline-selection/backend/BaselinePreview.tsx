import { AlertTriangle } from 'lucide-react'
import type { ApiBaselinePreview } from '../../../../shared/api-types.ts'
import { readableDuration } from './duration'

const number = (value: number) => value.toLocaleString('ko-KR', { maximumFractionDigits: 3 })
export function BaselinePreview({ preview, busy, accepted, onAccept }: { preview: ApiBaselinePreview; busy: boolean; accepted: boolean; onAccept: (value: boolean) => void }) {
  return <section className="baseline-preview" aria-label="서버 정상 기준 미리보기">
    <h3 className="title-3">계산된 정상 기준</h3>
    <div className="baseline-api-scroll"><table className="sl-table"><thead><tr><th>기준 항목</th><th>표본</th><th>평균</th><th>표준편차</th><th>정상 범위</th></tr></thead><tbody>
      {preview.items.map(x => {
        const display = (value: number) => x.kind === 'duration' && x.unit === 'ms' ? readableDuration(value) : `${number(value)} ${x.unit === 'unknown' ? '(단위 미기록)' : x.unit}`
        return <tr key={`${x.key}:${x.occurrence}`}><th><strong>{x.kind === 'parameter' ? '센서' : '수행 시간'}</strong><p className="caption">{x.key} #{x.occurrence}</p></th><td>{x.sample_count}개</td><td title={`${x.mean} ${x.unit}`}>{display(x.mean)}</td><td title={`${x.stddev} ${x.unit}`}>{display(x.stddev)}</td><td title={`${x.lower} ~ ${x.upper} ${x.unit}`}>{display(x.lower)} ~ {display(x.upper)}</td></tr>
      })}
    </tbody></table></div>
    {!!preview.warnings.length && <div className="baseline-warning-box">
      <div className="baseline-warning-heading"><AlertTriangle aria-hidden="true"/><strong>저장 전 주의 사항</strong></div>
      <ul>
        {preview.warnings.some(x => x.startsWith('low_sample_count')) && <li>관측값 5개 미만 항목 있음</li>}
        {preview.warnings.some(x => x.startsWith('zero_stddev')) && <li>표준편차 0 항목 있음</li>}
        {preview.warnings.filter(x => !x.startsWith('low_sample_count') && !x.startsWith('zero_stddev')).map(x => <li key={x}>{x}</li>)}
      </ul>
      <label className="sl-check"><input type="checkbox" checked={accepted} onChange={e => onAccept(e.target.checked)} disabled={busy}/>경고 확인</label>
    </div>}
  </section>
}
