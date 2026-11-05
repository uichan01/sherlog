import { useSyncExternalStore } from 'react'
import { Button } from '../../components/ui/button'
import { formatDate } from '../../log-selection/calendar.ts'
import type { ModuleChecksModel, TargetResult } from './targetChecks.ts'
import { profileWarningLabel } from './ValidationSummary'

const labels: Record<TargetResult, string> = { waiting: '검증 대기', checking: '검증 중…', ok: '통과', alarm: '알람 로그 없음', warnings: '검증 안내 있음', failed: '통과 못 함', excluded: '이번 분석에서 뺌' }

// -322: the other checked modules, each checked with the same profile on its first date
export function ModuleChecks({ model }: { model: ModuleChecksModel }) {
  const state = useSyncExternalStore(model.subscribe, model.snapshot)
  return <section className="profile-module-checks" role="region" aria-label="다른 모듈 표본 검증">
    <h3 className="title-3">다른 모듈 표본 검증</h3>
    <table className="sl-table"><thead><tr><th scope="col">모듈</th><th scope="col">검사 날짜</th><th scope="col">결과</th><th scope="col"><span className="sr-only">조치</span></th></tr></thead>
      <tbody>{state.checks.map(row => { const id = row.target.moduleId; return <tr key={id} data-module-check={row.result}>
        <th scope="row">{row.target.name}</th><td>{formatDate(row.target.dates[0])}{row.target.dates.length > 1 && ` 외 ${row.target.dates.length - 1}일`}</td>
        <td role="status">{labels[row.result]}{row.error && <span className="caption"> · {row.error}</span>}{row.result === 'warnings' && <span className="caption"> · {row.live!.warnings.slice(0, 2).map(profileWarningLabel).join(' · ')}</span>}</td>
        <td className="profile-module-check-actions">
          {row.result === 'alarm' && <Button size="sm" variant="outline" disabled={state.running} onClick={() => void model.allowAlarm(id)}>알람 없이 검사</Button>}
          {row.result === 'warnings' && <Button size="sm" variant="outline" disabled={state.running} onClick={() => model.acceptWarnings(id)}>안내 확인</Button>}
          {row.result === 'failed' && <Button size="sm" variant="outline" disabled={state.running} onClick={() => model.retry(id)}>다시 검사</Button>}
          {['alarm', 'warnings', 'failed'].includes(row.result) && <Button size="sm" variant="ghost" disabled={state.running} onClick={() => model.exclude(id, true)}>빼기</Button>}
          {row.result === 'excluded' && <Button size="sm" variant="ghost" disabled={state.running} onClick={() => model.exclude(id, false)}>다시 넣기</Button>}
        </td></tr> })}</tbody></table>
  </section>
}
