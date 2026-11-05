import type { BatchAdmissionRow } from './model.ts'
import { Card } from '../../components/ui/card'
import { Button } from '../../components/ui/button'
import { formatDate } from '../../log-selection/calendar.ts'

const labels:Record<BatchAdmissionRow['outcome'],string>={waiting:'접수 대기',submitting:'접수 중',accepted:'접수됨',duplicate:'이미 대기·진행 중',full:'대기열 가득',failed:'접수 실패',uncertain:'결과 확인 필요',not_sent:'보내지 않음'}
export function BatchReceipt({rows,onOpen}:{rows:BatchAdmissionRow[];onOpen?:(id:string)=>void}){
  return <Card className="selection-panel batch-receipt" role="region" aria-label="날짜별 접수 결과">
    <h2 className="title-3">날짜별 접수 결과</h2><p className="caption" role="status">{rows.filter(row=>row.outcome==='accepted').length}/{rows.length}개 접수됨. 접수된 작업은 그대로 진행해요.</p>
    {rows.some(row=>row.outcome==='uncertain')&&<p role="alert">응답이 없어도 작업이 생성됐을 수 있어요. 다시 시작하기 전에 홈 목록과 이력에서 확인해 주세요. 자동으로 재접수하지 않아요.</p>}
    <ul>{rows.map(row=><li key={row.date} data-admission-date={row.date}><strong>{formatDate(row.date)}</strong><div><strong>{labels[row.outcome]}</strong>{row.outcome!=='accepted'&&<p className="caption">{row.message}</p>}</div>{row.jobId&&<div>{onOpen&&<Button variant="outline" size="sm" onClick={()=>onOpen(row.jobId)}>작업 확인</Button>}<details><summary className="caption">작업 ID</summary><span className="caption">{row.jobId}</span></details></div>}</li>)}</ul>
  </Card>
}
