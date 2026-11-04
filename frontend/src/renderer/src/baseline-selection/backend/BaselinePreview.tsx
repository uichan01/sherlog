import { AlertTriangle } from 'lucide-react'
import type { ApiBaselinePreview } from '../../../../shared/api-types.ts'

const number = (value: number) => value.toLocaleString('ko-KR', { maximumFractionDigits: 3 })
export function BaselinePreview({ preview, busy, accepted, onAccept }: { preview: ApiBaselinePreview; busy: boolean; accepted: boolean; onAccept: (value: boolean) => void }) {
  return <section className="baseline-preview" aria-label="서버 정상 기준 미리보기">
    <h3 className="title-3">서버 미리보기</h3>
    <div className="baseline-api-scroll"><table className="sl-table"><thead><tr><th>기준 항목</th><th>표본</th><th>평균</th><th>표준편차</th><th>정상 범위</th></tr></thead><tbody>
      {preview.items.map(x => <tr key={`${x.key}:${x.occurrence}`}><th><strong>{x.kind === 'parameter' ? '센서' : '수행 시간'}</strong><p className="caption">{x.key} #{x.occurrence}</p></th><td>{x.sample_count}개</td><td>{number(x.mean)}</td><td>{number(x.stddev)}</td><td>{number(x.lower)} ~ {number(x.upper)} {x.unit === 'unknown' ? '(단위 미기록)' : x.unit}</td></tr>)}
    </tbody></table></div>
    {!!preview.warnings.length && <div className="baseline-warning-box">
      <div className="baseline-warning-heading"><AlertTriangle aria-hidden="true"/><strong>저장 전 주의 사항</strong></div>
      <ul>
        {preview.warnings.some(x => x.startsWith('low_sample_count')) && <li>일부 항목의 관측값이 5개 미만이에요. 충분한 정상 실행을 추가하면 기준의 신뢰도를 높일 수 있어요.</li>}
        {preview.warnings.some(x => x.startsWith('zero_stddev')) && <li>일부 항목의 값이 모두 같아 표준편차가 0이에요. 편차를 해석할 때 확인이 필요해요.</li>}
        {preview.warnings.filter(x => !x.startsWith('low_sample_count') && !x.startsWith('zero_stddev')).map(x => <li key={x}>{x}</li>)}
      </ul>
      <details><summary>항목별 경고 코드 보기</summary><ul>{preview.warnings.map(x => <li key={x}>{x}</li>)}</ul></details>
      <label className="sl-check"><input type="checkbox" checked={accepted} onChange={e => onAccept(e.target.checked)} disabled={busy}/>적은 표본·표준편차 경고를 확인했어요</label>
    </div>}
  </section>
}
