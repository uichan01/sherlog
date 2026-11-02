import { GitCompareArrows, CircleCheck } from 'lucide-react'
import { AnalysisFooter } from '../../components/AnalysisWizard'
import { AnalysisSteps } from '../../components/AnalysisSteps'
import { Badge } from '../../components/ui/badge'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { formatDate } from '../../log-selection/calendar.ts'
import type { BackendReadingSelection } from '../../parsing-profile/backend/model.ts'
import { backendBaselineAvailability, type BackendBaselineAvailability } from './availability.ts'
import './style.css'

export function BackendComparisonScreen({reading,onBack,onNext,blockedReason='',availability=backendBaselineAvailability}:{
  reading:BackendReadingSelection
  onBack:()=>void
  onNext:()=>void
  blockedReason?:string
  availability?:BackendBaselineAvailability
}) {
  return <main className="selection-main backend-comparison-main">
    <h1 className="title-1" tabIndex={-1}>비교 기준</h1>
    <AnalysisSteps current={3} logLabel={`${formatDate(reading.logs.date)} · ${reading.logs.moduleId}`} profileLabel={reading.profile_version}/>
    <p className="backend-comparison-intro body-2">정상 기준은 같은 레시피의 실행 시간과 파라미터를 비교할 때 사용해요. 선택 없이도 다음 단계로 진행할 수 있어요.</p>

    <Card className="backend-comparison-card" role="region" aria-label="현재 분석 대상">
      <div className="backend-comparison-heading"><h2 className="title-3">현재 분석 대상</h2><Badge variant="outline" className="comparison-profile-confirmed">프로파일 확인 완료</Badge></div>
      <dl className="backend-comparison-context"><div><dt>로그 날짜</dt><dd>{formatDate(reading.logs.date)}</dd></div><div><dt>모듈</dt><dd>{reading.logs.moduleId}</dd></div><div><dt>파싱 프로파일</dt><dd title={reading.profile_version}>{reading.profile_version}</dd></div></dl>
    </Card>

    <Card className="backend-comparison-card" role="region" aria-label="정상 기준 선택">
      <div className="backend-comparison-heading"><h2 className="title-3">정상 기준</h2><Badge variant="outline" className="comparison-optional">선택 사항</Badge></div>
      {availability.state==='not-connected'&&<div className="backend-comparison-unavailable" role="status"><div className="comparison-empty-icon"><GitCompareArrows aria-hidden="true"/></div><h3 className="title-3">정상 기준 선택은 준비 중이에요</h3><p>현재는 정상 기준을 선택하거나 만들 수 없어요.<br/>이번 분석은 정상 기준 없이 진행해 주세요.</p><span className="caption">정상 기준과의 수행 시간·파라미터 범위 비교는 포함하지 않아요.</span></div>}
      <div className="backend-comparison-choice"><CircleCheck aria-hidden="true"/><div><strong>이번 분석 · 정상 기준 비교 안 함</strong><p className="caption">선택한 로그와 프로파일은 그대로 유지돼요.</p></div></div>
    </Card>

    <AnalysisFooter className="selection-footer wizard-navigation-footer backend-comparison-footer"><Button variant="outline" aria-label="이전 · 읽는 방법" onClick={onBack}>이전</Button>{blockedReason&&<p className="caption" role="status" id="backend-comparison-next-reason">{blockedReason}</p>}<Button aria-label="정상 기준 없이 진행" disabled={Boolean(blockedReason)} aria-describedby={blockedReason?'backend-comparison-next-reason':undefined} onClick={()=>{if(!blockedReason)onNext()}}>다음</Button></AnalysisFooter>
  </main>
}
