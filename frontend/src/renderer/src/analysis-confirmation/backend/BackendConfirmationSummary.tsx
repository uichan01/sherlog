import { Check } from 'lucide-react'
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
  const heading=(step:1|2|3,title:string)=><div className="actual-confirmation-card-heading"><h2 className="title-3"><span className="actual-confirmation-complete"><Check aria-hidden="true"/></span>{step} {title}</h2>{onEdit&&<Button variant="ghost" size="sm" disabled={locked} aria-label={`${title} 바꾸기`} onClick={()=>onEdit(step)}>바꾸기</Button>}</div>
  return <section className="actual-confirmation-content" aria-label="실제 작업 요청 확인">
    {!choice.targets?.length&&(logs.dates?.length??0)>1&&<p className="body-3" role="note">{logs.dates!.length}개 날짜를 같은 모듈·프로파일·정상 기준으로 날짜마다 하나씩 접수 · 아래 파일 수·표본 검사는 {formatDate(logs.date)} 기준</p>}
    <div className="actual-confirmation-cards">
      <Card className="actual-confirmation-panel" role="region" aria-label="로그 선택 요약">{heading(1,'로그 선택')}<dl className="actual-confirmation-facts"><dt>날짜</dt><dd>{(logs.dates||[logs.date]).map(formatDate).join(", ")}</dd><dt>모듈</dt><dd>{logs.moduleName||logs.moduleId}</dd><dt>경로</dt><dd className="actual-confirmation-path">{logs.resolvedPath}</dd><dt>파일</dt><dd>{logs.summary.file_count.toLocaleString('ko-KR')}개</dd></dl></Card>
      <Card className="actual-confirmation-panel" role="region" aria-label="파싱 기준 요약">{heading(2,'파싱 기준')}<p className="actual-confirmation-profile" title={choice.profile_version}>{choice.profile_version}</p><ul className="actual-confirmation-read-rates">{[['sequence','Sequence'],['submodule','Submodule'],['alarm','Alarm']].map(([kind,label])=>{const row=report.log_types.find(item=>item.log_type===kind);return <li key={kind}><span>{label}</span><span>{row?.total?`${row.passed.toLocaleString('ko-KR')} / ${row.total.toLocaleString('ko-KR')}줄 읽음`:kind==='alarm'&&excludedAlarm?'표본 없음 · 제외 동의':'표본 없음'}</span></li>})}</ul><p className="caption">파일마다 앞 최대 {report.max_lines??200}줄만 검사한 표본 · 전체 분석 결과와 다를 수 있음</p></Card>
      <Card className="actual-confirmation-panel" role="region" aria-label="비교 기준 요약">{heading(3,'비교 기준')}<Badge variant="outline" className="actual-confirmation-neutral">{baselines.length?'수행 시간 비교 예정':'정상 기준 비교 안 함'}</Badge>{baselines.length?<ul>{baselines.map(x=><li key={x.recipe+':'+x.process_type}>{x.recipe} / {x.process_type} / 기준 {x.baseline_id}</li>)}</ul>:<p className="body-3">정상 기준 미선택 · 수행 시간 편차 비교 없음</p>}<p className="caption">{baselines.length?'레시피·공정 종류가 같은 공정의 수행 시간 비교 · 범위를 벗어나면 편차 사건':'로그에 기록된 공정 흐름·알람만 분석'}</p></Card>
    </div>
    {(choice.targets?.length||choice.excluded?.length||logs.skipped?.length)?<TargetTable choice={choice}/>:null}
    <Card className="actual-confirmation-panel actual-confirmation-section" role="region" aria-label="분석 대상 요약"><h2 className="title-3">분석 대상</h2><dl className="actual-confirmation-targets"><div><dt>분석 모드</dt><dd>전체 분석</dd></div><div><dt>발견한 파일</dt><dd>{logs.summary.file_count.toLocaleString('ko-KR')}개</dd></div><div><dt>검사한 표본</dt><dd>{total.toLocaleString('ko-KR')}줄</dd></div><div><dt>알람 표본</dt><dd>{excludedAlarm?'미관측 · 제외 동의':alarm?.total?`${alarm.total.toLocaleString('ko-KR')}줄 확인`:'미관측'}</dd></div></dl></Card>
    <Card className="actual-confirmation-panel actual-confirmation-section" role="region" aria-label="분석 시작 전 확인"><h2 className="title-3">확인할 점</h2><ul className="actual-confirmation-notes"><li className={baselines.length?undefined:'is-warning'}><Badge variant="outline">비교 기준</Badge><span>{baselines.length?'같은 공정이 없거나 규칙 버전이 다르면 비교 생략 가능 · 분석 후 진단 확인':'정상 기준 미선택 · 수행 시간 편차 비교 생략'} · 파라미터는 기준에 있는 항목만 범위 비교</span></li>{excludedAlarm&&<li className="is-warning"><Badge variant="outline">Alarm 제외</Badge><span>표본 검사에서 알람 로그 미관측 · 알람 제외</span></li>}<li><Badge variant="outline">분석 실행</Badge><span>시작 후 홈 작업 목록에서 진행 확인</span></li><li><Badge variant="outline">AI 해석</Badge><span>자동 요청 없음</span></li></ul></Card>
  </section>
}

// -322: every checked module x every chosen date, so a skipped date or a module left out is visible before starting
function TargetTable({choice}:{choice:BackendReadingSelection}) {
  const {logs}=choice,targets=choice.targets||[],excluded=choice.excluded||[],skipped=logs.skipped||[]
  const rows=[{moduleId:logs.moduleId,name:logs.moduleName||logs.moduleId,dates:logs.dates||[logs.date],baselines:(choice.baselines||[]).filter(item=>item.baseline_id).length},...targets.map(t=>({moduleId:t.moduleId,name:t.name,dates:t.dates,baselines:(t.baselines||[]).filter(item=>item.baseline_id).length}))]
  const names=new Map([...rows.map(row=>[row.moduleId,row.name] as const),...excluded.map(row=>[row.moduleId,row.name] as const),...skipped.map(row=>[row.moduleId,row.name] as const)])
  const dates=[...new Set([...rows.flatMap(row=>row.dates),...excluded.flatMap(row=>row.dates),...skipped.map(row=>row.date)])].sort()
  const cell=(id:string,date:string)=>{if(excluded.some(row=>row.moduleId===id&&row.dates.includes(date)))return '뺌';const row=rows.find(item=>item.moduleId===id);if(row?.dates.includes(date))return '분석';const skip=skipped.find(item=>item.moduleId===id&&item.date===date);return skip?(skip.reason==='no-folder'?'없음 · 건너뜀':'파일 0개 · 건너뜀'):'—'}
  const total=rows.reduce((sum,row)=>sum+row.dates.length,0)
  return <Card className="actual-confirmation-panel actual-confirmation-section" role="region" aria-label="분석할 모듈·날짜"><h2 className="title-3">분석할 모듈·날짜 · {total}건</h2>
    <div className="actual-confirmation-targets-table"><table className="sl-table"><thead><tr><th scope="col">모듈</th>{dates.map(date=><th scope="col" key={date}>{formatDate(date)}</th>)}<th scope="col">정상 기준</th></tr></thead>
    <tbody>{[...names.keys()].map(id=>{const row=rows.find(item=>item.moduleId===id);return <tr key={id}><th scope="row">{names.get(id)}</th>{dates.map(date=><td key={date} className={cell(id,date)==='분석'?undefined:'is-skipped'}>{cell(id,date)}</td>)}<td>{row?(row.baselines?`${row.baselines}개`:'비교 안 함'):excluded.some(item=>item.moduleId===id)?'표본 검증에서 뺌':'—'}</td></tr>})}</tbody></table></div>
    <p className="caption actual-confirmation-targets-note">프로파일 하나로 모듈마다 표본 검증 · 모듈마다 정상 기준 따로</p></Card>
}
