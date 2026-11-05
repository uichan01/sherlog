import type { BatchAdmissionRow } from './model.ts'
import { Card } from '../../components/ui/card'
import { formatDate } from '../../log-selection/calendar.ts'

const labels:Record<BatchAdmissionRow['outcome'],string>={waiting:'접수 대기',submitting:'접수 중',accepted:'접수됨',duplicate:'이미 대기·진행 중',full:'대기열 가득',failed:'접수 실패',uncertain:'결과 확인 필요',not_sent:'보내지 않음'}
export function BatchReceipt({rows}:{rows:BatchAdmissionRow[]}){
  return <Card className="selection-panel batch-receipt" role="region" aria-label="접수 결과">
    <h2 className="title-3">접수 결과</h2><p className="caption" role="status">{rows.filter(row=>row.outcome==='accepted').length}/{rows.length}개 접수됨 · 진행은 홈 작업 목록에서 확인</p>
    {rows.some(row=>row.outcome==='uncertain')&&<p role="alert">응답이 없어도 작업이 생성됐을 수 있음 · 다시 시작하기 전에 홈 목록·이력 확인(자동 재접수 안 함)</p>}
    <ul>{rows.map(row=><li key={`${row.moduleId||''}:${row.date}`} data-admission-date={row.date} data-admission-module={row.moduleId}><strong>{row.moduleName&&`${row.moduleName} · `}{formatDate(row.date)}</strong><div><strong>{labels[row.outcome]}</strong>{row.outcome!=='accepted'&&<p className="caption">{row.message}</p>}</div>{row.jobId&&row.outcome!=='accepted'&&<details><summary className="caption">작업 ID</summary><span className="caption">{row.jobId}</span></details>}</li>)}</ul>
  </Card>
}
