import { Check, PencilIcon } from 'lucide-react'
import type { BackendReadingSelection } from '../../parsing-profile/backend/model.ts'
import { formatDate } from '../../log-selection/calendar.ts'
import { Card } from '../../components/ui/card'
import { Badge } from '../../components/ui/badge'
import { Button } from '../../components/ui/button'
import './style.css'


export function BackendConfirmationSummary({choice,locked,onEdit}:{
  choice:BackendReadingSelection
  locked:boolean
  onEdit?:(step:1|2|3)=>void
}) {
  const {logs,validation}=choice,report=validation.report
  const baselines=choice.baselines?.filter(item=>item.baseline_id)??[]
  const total=report.log_types.reduce((sum,row)=>sum+row.total,0)
  const alarm=report.log_types.find(row=>row.log_type==='alarm')
  const excludedAlarm=choice.allow_alarm_unavailable&&(!alarm||alarm.total===0)
  const heading=(step:1|2|3,title:string)=><div className="actual-confirmation-card-heading"><h2 className="title-3"><span className="actual-confirmation-complete"><Check aria-hidden="true"/></span>{step} {title}</h2>{onEdit&&<Button variant="ghost" size="icon" className="actual-confirmation-edit" disabled={locked} title={`${title} 바꾸기`} aria-label={`${title} 바꾸기`} onClick={()=>onEdit(step)}><PencilIcon aria-hidden="true"/></Button>}</div>
  return <section className="actual-confirmation-content" aria-label="실제 작업 요청 확인">
    <div className="actual-confirmation-cards">
      <Card className="actual-confirmation-panel" role="region" aria-label="로그 선택 요약">{heading(1,'로그 선택')}<dl className="actual-confirmation-facts"><dt>날짜</dt><dd>{formatDate(logs.date)}</dd><dt>모듈</dt><dd>{logs.moduleName||logs.moduleId}</dd><dt>경로</dt><dd className="actual-confirmation-path">{logs.resolvedPath}</dd><dt>파일</dt><dd>{logs.summary.file_count.toLocaleString('ko-KR')}개</dd></dl></Card>
      <Card className="actual-confirmation-panel" role="region" aria-label="파싱 기준 요약">{heading(2,'파싱 기준')}<p className="actual-confirmation-profile" title={choice.profile_version}>{choice.profile_version}</p><ul className="actual-confirmation-read-rates">{[['sequence','Sequence'],['submodule','Submodule'],['alarm','Alarm']].map(([kind,label])=>{const row=report.log_types.find(item=>item.log_type===kind);return <li key={kind}><span>{label}</span><span>{row?.total?`${row.passed.toLocaleString('ko-KR')} / ${row.total.toLocaleString('ko-KR')}줄 읽음`:kind==='alarm'&&excludedAlarm?'표본 없음 · 제외 동의':'표본 없음'}</span></li>})}</ul><p className="caption">파일마다 앞 최대 {report.max_lines??200}줄만 검사한 표본 · 전체 분석 결과와 다를 수 있음</p></Card>
      <Card className="actual-confirmation-panel" role="region" aria-label="비교 기준 요약">{heading(3,'비교 기준')}<Badge variant="outline" className="actual-confirmation-neutral">{baselines.length?'수행 시간 비교 예정':'정상 기준 비교 안 함'}</Badge>{baselines.length?<ul>{baselines.map(x=><li key={x.recipe+':'+x.process_type}>{x.recipe} / {x.process_type} / 기준 {x.baseline_id}</li>)}</ul>:<p className="body-3">정상 기준 미선택 · 수행 시간 편차 비교 없음</p>}<p className="caption">{baselines.length?'레시피·공정 종류가 같은 공정의 수행 시간 비교 · 범위를 벗어나면 편차 사건':'로그에 기록된 공정 흐름·알람만 분석'}</p></Card>
    </div>
    <Card className="actual-confirmation-panel actual-confirmation-section" role="region" aria-label="분석 대상 요약"><h2 className="title-3">분석 대상</h2><dl className="actual-confirmation-targets"><div><dt>분석 모드</dt><dd>전체 분석</dd></div><div><dt>발견한 파일</dt><dd>{logs.summary.file_count.toLocaleString('ko-KR')}개</dd></div><div><dt>검사한 표본</dt><dd>{total.toLocaleString('ko-KR')}줄</dd></div><div><dt>알람 표본</dt><dd>{excludedAlarm?'미관측 · 제외 동의':alarm?.total?`${alarm.total.toLocaleString('ko-KR')}줄 확인`:'미관측'}</dd></div></dl></Card>
  </section>
}
