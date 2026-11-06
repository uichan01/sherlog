import { Card } from '../../components/ui/card'
import { formatDate } from '../../log-selection/calendar.ts'

// -317·-340: one analysis per new-analysis run; shown briefly before going home (progress lives in the home job list)
export function AdmissionReceipt({date,moduleName}:{date:string;moduleName:string}){
  return <Card className="selection-panel admission-receipt" role="region" aria-label="접수 결과">
    <h2 className="title-3">접수 결과</h2><p className="caption" role="status">접수됨 · 진행은 홈 작업 목록에서 확인</p>
    <ul><li data-admission-date={date}><strong>{moduleName} · {formatDate(date)}</strong><div><strong>접수됨</strong></div></li></ul>
  </Card>
}
