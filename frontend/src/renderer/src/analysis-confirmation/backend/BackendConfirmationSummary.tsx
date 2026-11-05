import { Check } from 'lucide-react'
import type { BackendReadingSelection } from '../../parsing-profile/backend/model.ts'
import { formatDate } from '../../log-selection/calendar.ts'
import { Card } from '../../components/ui/card'
import { Badge } from '../../components/ui/badge'
import { Button } from '../../components/ui/button'
import './style.css'

export const ANALYSIS_START_CONSENT = '선택한 설정으로 로그 분석을 시작하는 것에 동의해요'

export function BackendConfirmationSummary({choice,accepted,locked,onAccept,onEdit}:{
  choice:BackendReadingSelection
  accepted:boolean
  locked:boolean
  onAccept:(value:boolean)=>void
  onEdit?:(step:1|2|3)=>void
}) {
  const {logs,validation}=choice,report=validation.report
  const baselines=choice.baselines?.filter(item=>item.baseline_id)??[]
  const total=report.log_types.reduce((sum,row)=>sum+row.total,0)
  const alarm=report.log_types.find(row=>row.log_type==='alarm')
  const excludedAlarm=choice.allow_alarm_unavailable&&(!alarm||alarm.total===0)
  const heading=(step:1|2|3,title:string)=><div className="actual-confirmation-card-heading"><h2 className="title-3"><span className="actual-confirmation-complete"><Check aria-hidden="true"/></span>{step} {title}</h2>{onEdit&&<Button variant="ghost" size="sm" disabled={locked} aria-label={`${title} 바꾸기`} onClick={()=>onEdit(step)}>바꾸기</Button>}</div>
  return <section className="actual-confirmation-content" aria-label="실제 작업 요청 확인">
    {(logs.dates?.length??0)>1&&<p className="body-3" role="note">선택한 {logs.dates!.length}개 날짜를 같은 모듈·프로파일·정상 기준으로 날짜순 접수해요. 아래 파일 수와 표본 검사는 {formatDate(logs.date)} 기준이며 다른 날짜의 파싱 성공을 뜻하지 않아요. 날짜별 성공·실패는 홈에서 확인해요.</p>}<p className="actual-confirmation-intro body-2">선택한 내용을 확인해 주세요. 바꿀 항목이 있으면 해당 단계로 돌아갈 수 있어요.</p>
    <div className="actual-confirmation-cards">
      <Card className="actual-confirmation-panel" role="region" aria-label="로그 선택 요약">{heading(1,'로그 선택')}<dl className="actual-confirmation-facts"><dt>날짜</dt><dd>{(logs.dates||[logs.date]).map(formatDate).join(", ")}</dd><dt>모듈</dt><dd>{logs.moduleId}</dd><dt>경로</dt><dd className="actual-confirmation-path">{logs.resolvedPath}</dd><dt>파일</dt><dd>{logs.summary.file_count.toLocaleString('ko-KR')}개</dd></dl></Card>
      <Card className="actual-confirmation-panel" role="region" aria-label="파싱 기준 요약">{heading(2,'파싱 기준')}<p className="actual-confirmation-profile" title={choice.profile_version}>{choice.profile_version}</p><ul className="actual-confirmation-read-rates">{[['sequence','Sequence'],['submodule','Submodule'],['alarm','Alarm']].map(([kind,label])=>{const row=report.log_types.find(item=>item.log_type===kind);return <li key={kind}><span>{label}</span><span>{row?.total?`${(row.rate*100).toFixed(1).replace(/\.0$/,'')}% 읽음`:kind==='alarm'&&excludedAlarm?'표본 없음 · 제외 동의':'표본 없음'}</span></li>})}</ul><p className="caption">파일당 앞 최대 {report.max_lines??200}줄 표본 검사</p></Card>
      <Card className="actual-confirmation-panel" role="region" aria-label="비교 기준 요약">{heading(3,'비교 기준')}<Badge variant="outline" className="actual-confirmation-neutral">{baselines.length?'수행 시간 비교 예정':'정상 기준 비교 안 함'}</Badge>{baselines.length?<ul>{baselines.map(x=><li key={x.recipe+':'+x.process_type}>{x.recipe} / {x.process_type} / 기준 {x.baseline_id}</li>)}</ul>:<p className="body-3">정상 기준을 선택하지 않아 수행 시간 편차 비교 없이 진행해요.</p>}<p className="caption">{baselines.length?'선택한 기준과 레시피·공정 종류가 일치하는 공정의 수행 시간을 비교해요. 기준을 벗어난 항목은 편차 사건으로 표시해요.':'로그에 기록된 공정 흐름과 알람을 분석해요.'}</p></Card>
    </div>
    <Card className="actual-confirmation-panel actual-confirmation-section" role="region" aria-label="분석 대상 요약"><h2 className="title-3">분석 대상</h2><dl className="actual-confirmation-targets"><div><dt>분석 모드</dt><dd>전체 분석</dd></div><div><dt>발견한 파일</dt><dd>{logs.summary.file_count.toLocaleString('ko-KR')}개</dd></div><div><dt>검사한 표본</dt><dd>{total.toLocaleString('ko-KR')}줄</dd></div><div><dt>알람 표본</dt><dd>{excludedAlarm?'미관측 · 제외 동의':alarm?.total?`${alarm.total.toLocaleString('ko-KR')}줄 확인`:'미관측'}</dd></div></dl></Card>
    <Card className="actual-confirmation-panel actual-confirmation-section" role="region" aria-label="분석 시작 전 확인"><h2 className="title-3">확인할 점</h2><ul className="actual-confirmation-notes"><li><Badge variant="outline">비교 기준</Badge><span>{baselines.length?'비교할 공정이 없거나 규칙 버전이 다르면 비교하지 않을 수 있어요. 분석 후 진단 내용을 확인해 주세요.':'정상 기준과의 수행 시간 편차 비교는 생략해요.'} 파라미터는 선택한 기준에 해당 항목이 있을 때 범위를 비교해요.</span></li>{excludedAlarm&&<li><Badge variant="outline">Alarm 제외</Badge><span>표본 검사에서 알람 로그가 관측되지 않아 제외에 동의했어요.</span></li>}<li className="actual-confirmation-executor"><Badge variant="outline">분석 실행</Badge><span>시작하면 로그를 읽고 분석해요. 진행 상태는 홈에서도 확인할 수 있어요.</span></li><li><Badge variant="outline">AI 해석</Badge><span>이 화면에서는 AI 해석을 자동으로 요청하지 않아요.</span></li></ul></Card>
    <label className="sl-check actual-confirmation-consent"><input type="checkbox" checked={accepted} disabled={locked} onChange={event=>onAccept(event.target.checked)}/>{ANALYSIS_START_CONSENT}</label>
  </section>
}
