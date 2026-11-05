import { SherlogSelect } from '../../components/ui/select'
import { useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore, type PointerEvent, type RefObject } from 'react'
import { RotateCcw } from 'lucide-react'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { ApiAlarmBin, ApiAnalysisResponse } from '../../../../shared/api-types.ts'
import { Button } from '../../components/ui/button'
import { Badge } from '../../components/ui/badge'
import { Card } from '../../components/ui/card'
import { FollowupModel, classifications, purposes, activeAnalysis, type IncidentQuery } from './followupModel.ts'
import { IncidentFeedback } from './IncidentFeedback'
import { AiAnalysisResult } from './AiAnalysisResult'

const shown=(x:unknown)=>x===null||x===undefined?'미기록':String(x)

function TobyResult({response,onEvidence}:{response:ApiAnalysisResponse;onEvidence:(id:string)=>void}){
  const detail=response.toby
  if(!detail)return null
  const strength={high:'높음',medium:'중간',low:'낮음'}
  const relation={direct_log_link:'로그상 직접 연결',plausible:'관련 가능',linked_candidate:'연결 후보',not_established:'연결 근거 부족',unrelated:'관련 없음'}
  const recovery={recovered:'복구 관측',not_observed:'조사 구간에서 복구 미관측',unknown:'복구 여부 불명'}
  const link=(id:string,label:string)=>{const src=detail.sources.find(s=>s.event_id===id);return <Button variant="link" onClick={()=>onEvidence(id)}>{label} · {src?`${src.source_file}:${src.line_no}`:id}</Button>}
  return <section aria-label="Toby 원인 분석 결과">
    <h4>AI 원인 후보 · 물리적 원인 확정 아님</h4>
    {detail.primary_event_id&&link(detail.primary_event_id,'먼저 확인할 로그')}
    {detail.first_observed_signal_id&&link(detail.first_observed_signal_id,'최초 이상 관측')}
    {detail.last_observed_event_id&&link(detail.last_observed_event_id,'미종료 실행의 마지막 관측')}
    <h4>원인 후보 {detail.cause_candidates.length}개</h4><p>근거 강도는 원인일 확률을 뜻하지 않아요.</p>
    {detail.cause_candidates.map((c,i)=><div className="actual-evidence" key={`${c.lead_event_id}-${i}`}>
      <strong>후보 {i+1} · 근거 {strength[c.evidence_strength]}</strong><p>{c.description}</p><p>{relation[c.incident_relation]} · 물리적 원인 미확인</p>
      {link(c.lead_event_id,'후보 원문')}{c.supporting_event_ids.map(id=><span key={id}>{link(id,'지지 근거')}</span>)}{c.counter_event_ids.map(id=><span key={id}>{link(id,'반증·복구 근거')}</span>)}
    </div>)}
    {!detail.cause_candidates.length&&<p>현재 근거로 제시할 원인 후보가 없어요.</p>}
    <h4>관측 사실과 관련성</h4>{detail.findings.map((f,i)=><div key={`${f.event_id}-${i}`}><p>{f.description}</p><p>{relation[f.incident_relation]} · {recovery[f.recovery_status]}</p>{f.relation_reason&&<p>{f.relation_reason}</p>}{link(f.event_id,'관측 원문')}{f.evidence_event_ids.map(id=><span key={id}>{link(id,'근거')}</span>)}{(f.counter_event_ids??[]).map(id=><span key={`counter-${id}`}>{link(id,'반증·복구 근거')}</span>)}</div>)}
    <h4>한계</h4>{response.limitations.map((text,i)=><p key={i}>{text}</p>)}
    <p>정상 기준: {detail.baseline_id??'미적용'} · 물리적 원인 확인: {detail.physical_cause_confirmed?'모델이 확인했다고 판단함 · 근거 검토 필요':'확인 불가'}</p>
    <p>입력 {shown(response.usage.input_tokens)} / 출력 {shown(response.usage.output_tokens)} 토큰</p>
  </section>
}
function Status({load,retry}:{load:{loading:boolean;error:string};retry:()=>void}){return <>{load.loading&&<p role="status">조회 중…</p>}{load.error&&<div role="alert"><p>{load.error}</p><Button variant="outline" onClick={retry}>다시 조회</Button></div>}</>}
const candidateLabels:Record<string,string>={alarm:'알람 관련 후보',error:'오류 관련 후보',structure:'구조 이상 후보',duration:'시간 이상 후보',parameter:'값 이상 후보'}
const candidateLabel=(type:string,title:string)=>type==='error'&&/abort|중단|end function|end step/i.test(title)?'중단 관련 후보':candidateLabels[type]||'기타 후보'
const classificationEntries=[['unclassified','미분류 후보'],...Object.entries(classifications)] as const
const incidentTime=(value:string|null)=>value?.split('T').at(-1)?.replace('Z','')||'시각 미기록'
// 목록은 첫 근거 시각순(서버). 자정을 넘긴 공정의 근거처럼 첫 후보와 날짜가 다르면 날짜를 붙여 순서가 보이게 한다
const incidentWhen=(value:string|null,day:string|undefined)=>value&&day&&value.slice(0,10)!==day?`${value.slice(5,10).replace('-','/')} ${incidentTime(value)}`:incidentTime(value)
export function Incidents({api,jobId,alarmBins=[],onEvidence,onClear,onExecution,onTimeline}:{api:BackendApi;jobId:string;alarmBins?:ApiAlarmBin[];onEvidence:(id:string)=>void;onClear:()=>void;onExecution:(id:string)=>void;onTimeline:(id:string)=>void}){
  const [model]=useState(()=>new FollowupModel(api,jobId)),s=useSyncExternalStore(model.subscribe,model.snapshot)
  const [query,setQuery]=useState<IncidentQuery>({})
  const [search,setSearch]=useState(''),[selectedMinute,setSelectedMinute]=useState(''),[classification,setClassification]=useState('unclassified')
  const detailRef=useRef<HTMLDivElement>(null),[detailHeight,setDetailHeight]=useState<number|null>(null)
  useEffect(()=>{void model.initialize();return model.dispose},[model])
  useLayoutEffect(()=>{const node=detailRef.current;if(!node)return;const measure=()=>{const height=Math.ceil(node.getBoundingClientRect().height);setDetailHeight(height>0?height:null)};measure();const observer=new ResizeObserver(measure);observer.observe(node);return()=>observer.disconnect()},[])
  const incident=s.incident.data,a=s.analysis.data,response=a?.status==='completed'?a.response:null
  const choose=(id:string)=>{onClear();void model.select(id)}
  const items=useMemo(()=>{const needle=search.trim().toLocaleLowerCase('ko-KR');return(s.incidents.data?.items||[]).filter(row=>{if(classification==='unclassified'&&row.classification!==null)return false;if(selectedMinute){const bin=alarmBins.find(item=>item.start===selectedMinute);if(bin&&(!row.start_ts||row.start_ts<bin.start||row.start_ts>=bin.end))return false}return !needle||`${row.title} ${row.execution_id||''} ${row.candidate_type}`.toLocaleLowerCase('ko-KR').includes(needle)})},[s.incidents.data,search,classification,selectedMinute,alarmBins])
  const counts=useMemo(()=>{const rows=s.incidents.data?.items||[];return{unclassified:rows.filter(row=>row.classification===null).length,...Object.fromEntries(Object.keys(classifications).map(key=>[key,rows.filter(row=>row.classification===key).length]))}as Record<string,number>},[s.incidents.data])
  useEffect(()=>{if(items.length&&!items.some(row=>row.incident_id===s.incidentId))choose(items[0].incident_id)},[items,s.incidentId])
  const maximum=Math.max(1,...alarmBins.map(bin=>bin.count)),firstDay=s.incidents.data?.items.find(row=>row.start_ts)?.start_ts?.slice(0,10)
  const applyQuery=(next:IncidentQuery)=>{setQuery(next);onClear();void model.list(next)}
  const chooseClassification=(next:string)=>{setClassification(next);setSelectedMinute('');const nextQuery={...query};if(next==='unclassified')delete nextQuery.classification;else nextQuery.classification=next as NonNullable<IncidentQuery['classification']>;applyQuery(nextQuery)}
  const reset=()=>{setSearch('');setSelectedMinute('');setClassification('unclassified');applyQuery({})}
  return <section aria-label="실제 이상 분석" className="actual-followup">
    <Status load={s.incidents} retry={()=>void model.list()}/>
    {s.incidents.data&&<><p className="actual-anomaly-intro">{s.incidents.data.items.length}개 저장 후보 · 같은 실행의 실제 근거만 모음 · AI 최종 선별 전이라 확정 오류 아님</p>
      <Card className="actual-anomaly-histogram result-panel"><div className="result-panel-heading"><h2>알람 개수</h2><span className="caption">서버가 반환한 구간별 ACT 관측 · 후보 수와 다름</span></div>{alarmBins.length?<><div className="actual-anomaly-bars">{alarmBins.map(bin=><button type="button" key={bin.start} aria-pressed={selectedMinute===bin.start} aria-label={`${incidentTime(bin.start)} 알람 ${bin.count}개`} onClick={()=>{setSelectedMinute(value=>value===bin.start?'':bin.start);onClear()}}><span>{bin.count}</span><i style={{height:`${Math.max(8,bin.count/maximum*100)}%`}}/></button>)}</div><div className="actual-anomaly-chart-labels"><span>{incidentTime(alarmBins[0].start)}</span><span>막대 선택 시 그 구간에 시작한 후보만 표시</span><span>{incidentTime(alarmBins.at(-1)!.start)}</span></div></>:<p className="result-empty">서버가 반환한 알람 구간 없음 · 알람 0건 판정 아님</p>}</Card>
      <nav className="actual-anomaly-classifications" aria-label="AI 최종 분류 상태">{classificationEntries.map(([key,label])=><button type="button" key={key} aria-pressed={classification===key} onClick={()=>chooseClassification(key)}><strong>{label}</strong><span>{counts[key]??0}</span></button>)}<span>AI 미요청 · 0건 판정 아님</span></nav>
      <Card className="actual-anomaly-filters"><label>후보 종류<SherlogSelect disabled={s.working} value={query.candidate_type||''} onChange={e=>applyQuery({...query,candidate_type:(e.target.value||undefined) as IncidentQuery['candidate_type']})}><option value="">전체</option>{Object.entries(candidateLabels).map(([key,label])=><option key={key} value={key}>{label}</option>)}</SherlogSelect></label><input type="search" aria-label="이상 후보 검색" value={search} onChange={e=>setSearch(e.target.value)} placeholder="실행 ID·메시지 검색"/><Button variant="outline" disabled={s.working} onClick={reset}><RotateCcw size={16}/>필터 초기화</Button><strong>표시 {items.length}/{s.incidents.data.items.length}개 · 첫 근거 시각순</strong></Card>
    </>}
    <div className={`actual-incident-grid${s.incidents.data&&!items.length?' is-empty':''}`}><Card className="actual-incident-list" aria-label="사건 목록" style={detailHeight?{maxHeight:`${detailHeight}px`}:undefined}>{items.map(x=>{const selectedDetail=incident?.incident.incident_id===x.incident_id?incident:null;const process=selectedDetail?.evidence[0]?.record.event.process_type;return <button type="button" className={`is-${x.candidate_type}`} key={x.incident_id} disabled={s.working} aria-pressed={s.incidentId===x.incident_id} onClick={()=>choose(x.incident_id)}><div><Badge className="actual-candidate-badge" variant="outline">{x.classification?classifications[x.classification]:candidateLabel(x.candidate_type,x.title)}</Badge><time>{incidentWhen(x.start_ts,firstDay)}</time></div><strong>{x.title}</strong><span>{shown(x.execution_id)}{process?` · ${process}`:''}{selectedDetail?` · ${selectedDetail.evidence.length}개 실제 근거`:' · 실제 저장 후보'}</span></button>})}{s.incidents.data&&!items.length&&<p role="status" className="result-empty">조건에 맞는 저장 후보 없음 · 필터 초기화 또는 관측 품질 확인</p>}
      <div className="result-toolbar actual-incident-pages"><Button variant="outline" disabled={s.working||s.incidents.loading||!s.incidents.data?.page.previous_cursor} onClick={()=>{onClear();void model.list(s.query,s.incidents.data!.page.previous_cursor!)}}>이전</Button><Button variant="outline" disabled={s.working||s.incidents.loading||!s.incidents.data?.page.next_cursor} onClick={()=>{onClear();void model.list(s.query,s.incidents.data!.page.next_cursor!)}}>다음</Button></div>
    </Card><Card ref={detailRef} className="actual-incident-detail" role="region" aria-label="선택 이상 후보 상세"><Status load={s.incident} retry={()=>choose(s.incidentId)}/>{incident&&<>
      <header className="actual-incident-heading"><h2>{incident.incident.title}</h2><Badge className={`actual-candidate-badge is-${incident.incident.candidate_type}`} variant="outline">{incident.incident.classification?classifications[incident.incident.classification]:'미분류'} · {candidateLabel(incident.incident.candidate_type,incident.incident.title)}</Badge></header>
      <dl className="actual-incident-facts"><dt>실행 영향</dt><dd>{shown(incident.incident.execution_id)}{incident.evidence[0]?.record.event.process_type?` · ${incident.evidence[0].record.event.process_type}`:''}</dd><dt>관측 범위</dt><dd>{shown(incident.incident.start_ts)} ~ {shown(incident.incident.end_ts)}</dd><dt>묶음 근거</dt><dd>동일한 실제 실행 · {incident.evidence.length}개 저장 근거</dd><dt>정상 기준</dt><dd>현재 사건 API에서 정상 기준 비교값 미제공</dd><dt>연결 범위</dt><dd>{[...new Set(incident.evidence.map(e=>e.record.event.submodule||e.record.event.log_type))].join(' · ')||'미기록'}</dd></dl>
      {response?<AiAnalysisResult analysis={a!} response={response} onEvidence={onEvidence}/>:<section className="actual-anomaly-ai"><h3>AI 해석</h3><p>{a?activeAnalysis(a)?s.analysis.error?`마지막 확인 상태는 ${a.status}입니다. 자동 조회가 중단됐어요.`:`현재 서버 상태는 ${a.status}입니다. 완료될 때까지 자동으로 확인해요.`:a.status==='failed'?`AI 분석에 실패했어요.${a.error_message?` ${a.error_message}`:''}`:a.status==='cancelled'?'AI 분석이 취소됐어요.':'완료된 결과를 표시할 수 없어요.':'관측된 실제 저장 근거만 표시해요. AI 최종 분류와 예상 원인은 사용자가 요청할 때만 분석합니다.'}</p><div className="actual-anomaly-ai-controls"><Button disabled={s.working||activeAnalysis(a)} onClick={()=>void model.mutate('create','explanation')}>AI 해석 요청</Button></div>{s.analysis.error&&<p role="alert">AI 상태 조회 실패: {s.analysis.error} <Button variant="outline" size="sm" disabled={s.analysis.loading} onClick={()=>void model.analysis()}>조회 재시도</Button></p>}</section>}
      {s.actionError&&<p role="alert">{s.actionError}</p>}{s.notice&&<p role="status">{s.notice}</p>}{s.working&&<p role="status">요청 처리 중 · 화면을 떠나도 접수된 서버 작업은 계속될 수 있어요.</p>}
      <div className="actual-anomaly-evidence-heading"><h3>묶인 기록 {incident.evidence.length}건</h3><span>파일·행·시각은 실제 저장 근거 · 인과관계 미확정</span></div><div className="actual-anomaly-evidence"><table className="sl-table"><thead><tr><th>파일·행</th><th>시각</th><th>출처</th><th>레벨</th><th>메시지</th></tr></thead><tbody>{incident.evidence.map((e,i)=><tr key={`${e.role}-${e.record.event.event_id}-${i}`} className={e.record.event.level==='ERROR'?'is-error':e.record.event.level==='WARN'?'is-warn':''}><td><Button variant="link" onClick={()=>onEvidence(e.record.event.event_id)}>{e.record.event.source_file}:{e.record.event.line_no}</Button></td><td>{incidentTime(e.record.event.ts||null)}</td><td>{e.record.event.submodule||e.record.event.log_type}</td><td>{shown(e.record.event.level)}</td><td>{e.record.event.message}</td></tr>)}</tbody></table></div>
      <div className="actual-anomaly-actions">{incident.evidence[0]&&<Button onClick={()=>onEvidence(incident.evidence[0].record.event.event_id)}>확인 지점 보기</Button>}{incident.incident.execution_id&&<Button variant="outline" disabled={s.working} onClick={()=>onTimeline(incident.incident.execution_id!)}>타임라인에서 보기</Button>}{incident.incident.execution_id&&<Button variant="outline" disabled={s.working} onClick={()=>onExecution(incident.incident.execution_id!)}>관련 실행 상세</Button>}</div><IncidentFeedback key={incident.incident.incident_id} api={api} jobId={jobId} incidentId={incident.incident.incident_id}/>
      <details className="actual-anomaly-meta"><summary>AI 요청 이력 및 코드 수치 근거</summary><pre>{JSON.stringify(incident.incident.metrics,null,2)}</pre><Status load={s.analyses} retry={()=>void model.history()}/>{s.analyses.data?.items.map(x=><div key={x.analysis_id}><Button variant="link" disabled={s.working} onClick={()=>void model.analysis(x.analysis_id)}>{purposes[x.purpose]} · {x.status} · {x.requested_at}</Button></div>)}{a&&!response&&activeAnalysis(a)&&<Button variant="outline" disabled={s.working} onClick={()=>void model.mutate('cancel')}>AI 요청 취소</Button>}</details>
    </>}</Card></div>
  </section>
}

// -319: VS Code-like minimap beside the integrated log, replacing the separate distribution chart. Marks follow the rendered
// rows (a wrapped message is taller); time marks show where along the process the view is. A click jumps to the row there
// (an ERROR/WARN row close by wins) and highlights it; a drag scrolls.
export function LogMinimap({target,rows}:{target:RefObject<HTMLDivElement|null>;rows:[id:string,tone:string,time:string][]}){
  const [marks,setMarks]=useState<{top:number;height:number}[]>([]),[view,setView]=useState({top:0,height:1})
  const drag=useRef<{y:number;moved:boolean}|null>(null)
  const key=rows.map(row=>row.join(':')).join('|')
  useLayoutEffect(()=>{
    const box=target.current;if(!box)return
    const ratio=()=>Math.max(1,box.scrollHeight)
    const measureView=()=>setView({top:box.scrollTop/ratio(),height:Math.min(1,box.clientHeight/ratio())})
    const measure=()=>{setMarks([...box.querySelectorAll<HTMLElement>('tbody tr')].map(row=>({top:row.offsetTop/ratio(),height:row.offsetHeight/ratio()})));measureView()}
    measure()
    const observer=new ResizeObserver(measure);observer.observe(box);if(box.firstElementChild)observer.observe(box.firstElementChild)
    box.addEventListener('scroll',measureView,{passive:true})
    return()=>{observer.disconnect();box.removeEventListener('scroll',measureView)}
  },[target,key])
  const times=[0,1,2,3,4].map(k=>nearest(marks,k/4,()=>0)).filter((index,k,all)=>index>=0&&all.findIndex(other=>rows[other]?.[2]===rows[index]?.[2])===k)
  const fraction=(event:PointerEvent<HTMLDivElement>)=>{const rect=event.currentTarget.getBoundingClientRect();return Math.min(1,Math.max(0,(event.clientY-rect.top)/Math.max(1,rect.height)))}
  const scrollTo=(event:PointerEvent<HTMLDivElement>)=>{const box=target.current;if(box)box.scrollTop=fraction(event)*box.scrollHeight-box.clientHeight/2}
  const jump=(event:PointerEvent<HTMLDivElement>)=>{
    const box=target.current,index=nearest(marks,fraction(event),i=>rows[i]?.[1]?0.012:0),row=box?.querySelectorAll<HTMLElement>('tbody tr')[index]
    if(!box||!row)return
    box.scrollTop=row.offsetTop-box.clientHeight/2+row.offsetHeight/2
    row.classList.remove('is-located');void row.offsetWidth;row.classList.add('is-located')
    window.setTimeout(()=>row.classList.remove('is-located'),1600)
  }
  return <div className="actual-log-minimap" aria-hidden="true" title="미니맵 · 빨강 ERROR · 노랑 WARN · 누르면 그 줄로 이동 · 끌면 스크롤"
    onPointerDown={event=>{event.currentTarget.setPointerCapture(event.pointerId);drag.current={y:event.clientY,moved:false}}}
    onPointerMove={event=>{const d=drag.current;if(!d||!(event.buttons&1))return;if(Math.abs(event.clientY-d.y)>3)d.moved=true;if(d.moved)scrollTo(event)}}
    onPointerUp={event=>{const d=drag.current;drag.current=null;if(d&&!d.moved)jump(event)}}>
    <div className="actual-log-minimap-times">{times.map((index,k)=><time key={index} style={{top:`${marks[index].top*100}%`,transform:`translateY(-${k/Math.max(1,times.length-1)*100}%)`}}>{rows[index]?.[2]}</time>)}</div>
    <div className="actual-log-minimap-track">{marks.map((mark,i)=><i key={rows[i]?.[0]??i} className={rows[i]?.[1]} style={{top:`${mark.top*100}%`,height:`max(1px, calc(${mark.height*100}% - 1px))`}}/>)}<span style={{top:`${view.top*100}%`,height:`${view.height*100}%`}}/></div>
  </div>
}
// the row whose middle is closest to the fraction; bonus lets an ERROR/WARN row a few pixels away win over a plain row
function nearest(marks:{top:number;height:number}[],fraction:number,bonus:(index:number)=>number){
  let best=-1,distance=Infinity
  marks.forEach((mark,i)=>{const d=Math.abs(mark.top+mark.height/2-fraction)-bonus(i);if(d<distance){best=i;distance=d}})
  return best
}
