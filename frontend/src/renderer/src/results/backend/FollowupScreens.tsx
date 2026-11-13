import { SherlogSelect } from '../../components/ui/select'
import { useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore, type PointerEvent, type RefObject } from 'react'
import { CircleHelp, RotateCcw } from 'lucide-react'
import { Tooltip, TooltipContent, TooltipTrigger } from '../../components/ui/tooltip'
import type { BackendApi } from '../../../../shared/backend.ts'
import { Button } from '../../components/ui/button'
import { Badge } from '../../components/ui/badge'
import { Card } from '../../components/ui/card'
import { FollowupModel, classifications, purposes, activeAnalysis, analysisStatus, incidentTitle, sourceLabel, byTime, executionLabel, metricRows, type IncidentQuery, analysisDiagnostic } from './followupModel.ts'
import {IncidentDistribution,candidateLabels} from './IncidentDistribution'
import { ProfileAiSetupModel } from '../../parsing-profile/backend/aiSetupModel.ts'
import { AiProfileSetupDialog } from '../../parsing-profile/backend/AiProfileSetupDialog'
import '../../parsing-profile/backend/style.css'
import { IncidentFeedback } from './IncidentFeedback'
import { AiParsingWarning } from './AiParsingWarning'
import type { ParsingWarning } from './parsingWarnings'
import { AiAnalysisResult } from './AiAnalysisResult'
import { ErrorNotice } from '../../components/ErrorNotice'
import { AiErrorDetails } from '../../ai-errors/AiErrorDetails'

const shown=(x:unknown)=>x===null||x===undefined?'—':String(x)

function Status({load,retry}:{load:{loading:boolean;error:string};retry:()=>void}){return <>{load.loading&&<p role="status">조회 중…</p>}{load.error&&<div><ErrorNotice text={load.error}/><Button variant="outline" onClick={retry}>다시 조회</Button></div>}</>}
const candidateLabel=(type:string,title:string)=>type==='error'&&/abort|중단|end function|end step/i.test(title)?'중단 관련 후보':candidateLabels[type]||'기타 후보'
const classificationEntries=[['all','전체 후보'],['unclassified','미분류 후보'],...Object.entries(classifications)] as const
const incidentTime=(value:string|null)=>value?.split('T').at(-1)?.replace('Z','')||'—'
// 목록은 첫 근거 시각순(서버). 자정을 넘긴 공정의 근거처럼 첫 후보와 날짜가 다르면 날짜를 붙여 순서가 보이게 한다
const incidentWhen=(value:string|null,day:string|undefined)=>value&&day&&value.slice(0,10)!==day?`${value.slice(5,10).replace('-','/')} ${incidentTime(value)}`:incidentTime(value)
const requested=(value:string)=>{const d=new Date(value);return Number.isNaN(d.getTime())?value:d.toLocaleString('ko-KR',{hour12:false})}
export function Incidents({api,jobId,processExecutionId='',hasNormalBaseline,logWarnings=[],onLogDetails,onEvidence,onClear,onTimeline}:{api:BackendApi;jobId:string;processExecutionId?:string;hasNormalBaseline:boolean|null;logWarnings?:ParsingWarning[];onLogDetails?:()=>void;onEvidence:(id:string)=>void;onClear:()=>void;onTimeline:(id:string)=>void}){
  const [model]=useState(()=>new FollowupModel(api,jobId)),s=useSyncExternalStore(model.subscribe,model.snapshot)
  const [aiSetup]=useState(()=>new ProfileAiSetupModel(api,window.sherlog?.aiConnection))
  useSyncExternalStore(aiSetup.subscribe,aiSetup.snapshot)
  const [setupOpen,setSetupOpen]=useState(false),aiTrigger=useRef<HTMLButtonElement|null>(null),pendingIncident=useRef('')
  useEffect(()=>{aiSetup.activate();return aiSetup.dispose},[aiSetup])
  async function requestAi(){
    if(s.working||activeAnalysis(s.analysis.data)||aiSetup.busy())return
    const id=model.snapshot().incidentId;if(!id)return
    pendingIncident.current=id
    const ready=await aiSetup.check()
    if(model.snapshot().incidentId!==id)return
    if(ready)void model.mutate('create','explanation');else setSetupOpen(true)
  }
  async function continueAi(){
    if(await aiSetup.check()&&pendingIncident.current===model.snapshot().incidentId){setSetupOpen(false);void model.mutate('create','explanation')}
  }
  const initialQuery:IncidentQuery=processExecutionId?{execution_id:processExecutionId}:{classification:'unclassified'}
  const [query,setQuery]=useState<IncidentQuery>(initialQuery)
  const [search,setSearch]=useState(''),[classification,setClassification]=useState(processExecutionId?'all':'unclassified')
  const detailRef=useRef<HTMLDivElement>(null),[detailHeight,setDetailHeight]=useState<number|null>(null)
  useEffect(()=>{void model.initialize(processExecutionId?{execution_id:processExecutionId}:{classification:'unclassified'});return model.dispose},[model,processExecutionId])
  useEffect(()=>{
    if(search.trim()===(model.snapshot().query.search??''))return
    const timer=setTimeout(()=>applyQuery({...model.snapshot().query,search:search.trim()||undefined}),250)
    return ()=>clearTimeout(timer)
  },[search,model])
  useLayoutEffect(()=>{const node=detailRef.current;if(!node)return;const measure=()=>{const height=Math.ceil(node.getBoundingClientRect().height);setDetailHeight(height>0?height:null)};measure();const observer=new ResizeObserver(measure);observer.observe(node);return()=>observer.disconnect()},[])
  const incident=s.incident.data,a=s.analysis.data,response=a?.status==='completed'?a.response:null
  // -562: AI-cited lines outside the collected logs also show their message (read-only lookups, at most 40)
  const [cited,setCited]=useState<Record<string,string>>({})
  useEffect(()=>{
    setCited({})
    const sources=response?.toby?.sources.filter(source=>!incident?.evidence.some(e=>e.record.event.event_id===source.event_id)).slice(0,40)??[]
    let live=true
    void Promise.all(sources.map(source=>api.getEvent({path:{job_id:source.job_id},query:{event_id:source.event_id}})
      .then(r=>r.ok&&r.data.record.event.event_id===source.event_id?[[source.event_id,r.data.record.event.message] as const]:[],()=>[])))
      .then(rows=>{if(live)setCited(Object.fromEntries(rows.flat()))})
    return ()=>{live=false}
  },[response,incident,api])
  const choose=(id:string)=>{onClear();void model.select(id)}
  const items=s.incidents.data?.items??[]
  const counts:Record<string,number>=useMemo(()=>{const rows=s.incidents.data?.items||[];return s.incidents.data?.classification_counts??{all:rows.length,unclassified:rows.filter(row=>row.classification===null).length,...Object.fromEntries(Object.keys(classifications).map(key=>[key,rows.filter(row=>row.classification===key).length]))}},[s.incidents.data])
  useEffect(()=>{if(items.length&&!items.some(row=>row.incident_id===s.incidentId))choose(items[0].incident_id)},[items,s.incidentId])
  const firstDay=s.incidents.data?.items.find(row=>row.start_ts)?.start_ts?.slice(0,10)
  const selectedBin=query.start&&query.end?{start:query.start,end:query.end}:null
  const binLabel=(value:string)=>`${value.slice(5,10).replace('-','/')} ${value.slice(11,16)}`
  const empty=Boolean(s.incidents.data&&counts.all===0&&!query.candidate_type&&(!query.classification||query.classification==='unclassified')&&!search.trim()&&!query.start)
  // AI 분류 탭은 AI가 분류한 후보가 생기기 전에는 모두 0이라 숨긴다. 분류 필터가 걸려 있으면 풀 수 있게 계속 보인다
  const classified=Boolean(processExecutionId)||Object.keys(classifications).some(key=>counts[key])||classification!=='unclassified'
  const applyQuery=(next:IncidentQuery,keepTime=false)=>{const scoped={...next,...(processExecutionId?{execution_id:processExecutionId}:{}),...(!keepTime?{start:undefined,end:undefined}:{})};setQuery(scoped);onClear();void model.list(scoped)}
  const chooseClassification=(next:string)=>{setClassification(next);applyQuery({...query,classification:next==='all'?undefined:next as NonNullable<IncidentQuery['classification']>})}
  const reset=()=>{setSearch('');setClassification(processExecutionId?'all':'unclassified');applyQuery(initialQuery)}
  const day=incident?.incident.start_ts?.slice(0,10)
  const where=incident?(executionLabel(s.execution)??(incident.incident.execution_id?shown(incident.evidence[0]?.record.event.process_type):'공정 밖 기록')):''
  const aiText=a?activeAnalysis(a)?`AI ${analysisStatus[a.status]}${s.analysis.error?' · 자동 조회 중단':''}`:a.status==='failed'?'':a.status==='cancelled'?'AI 분석 취소됨':'완료 결과 표시 불가':''
  const progress=a&&activeAnalysis(a)?a.progress:null
  const progressStage=progress?.stage==='preparing_input'?'입력 구성':progress?.stage==='searching'?`로그 탐색${progress.round&&progress.total_rounds?` ${progress.round}/${progress.total_rounds}`:''}`:progress?.stage==='judging'?'원인 판단':progress?.stage==='validating'?'근거 검증':a?.status==='queued'?'요청 대기':'분석 중'
  const progressText=a&&activeAnalysis(a)?`${progressStage}${progress?` · ${progress.percent}%`:a.status==='queued'?' · 0%':''}`:null
  const metrics=incident?metricRows(incident.incident.metrics):[]
  return <section aria-label="실제 이상 분석" className="actual-followup">
    <Status load={s.incidents} retry={()=>void model.list()}/>
    {s.incidents.data&&<>
      {!processExecutionId&&<IncidentDistribution histogram={s.incidents.data.histogram} kind={query.candidate_type} start={query.start} end={query.end} disabled={s.working||s.incidents.loading} onSelect={bin=>applyQuery({...query,start:bin?.start,end:bin?.end},true)}/>}
      {!empty&&classified&&<nav className="actual-anomaly-classifications" aria-label="AI 최종 분류 상태">{classificationEntries.map(([key,label])=><button type="button" key={key} aria-pressed={classification===key} onClick={()=>chooseClassification(key)}><strong>{label}</strong><span>{counts[key]??0}</span></button>)}</nav>}
    </>}
    {!empty&&<Card className="actual-anomaly-filters"><label>후보 종류<SherlogSelect disabled={s.working} value={query.candidate_type||''} onChange={e=>applyQuery({...query,candidate_type:(e.target.value||undefined) as IncidentQuery['candidate_type']})}><option value="">전체</option>{Object.entries(candidateLabels).map(([key,label])=><option key={key} value={key}>{label}</option>)}</SherlogSelect></label><input type="search" aria-label="이상 후보 검색" value={search} maxLength={200} onChange={e=>setSearch(e.target.value)} placeholder="메시지 검색"/><Button variant="outline" disabled={s.working} onClick={reset}><RotateCcw size={16}/>필터 초기화</Button><strong>{s.incidents.loading?'조회 중…':`표시 ${items.length}/${s.incidents.data?.total_count??items.length}개`}</strong></Card>}
    {empty?<Card className="actual-incident-empty" role="status">이상 후보 없음</Card>:<div className={`actual-incident-grid${s.incidents.data&&!items.length?' is-empty':''}`}><Card className="actual-incident-list" aria-label="사건 목록" style={detailHeight?{maxHeight:`${detailHeight}px`}:undefined}>{items.map(x=><button type="button" className={`is-${x.candidate_type}`} key={x.incident_id} disabled={s.working} aria-pressed={s.incidentId===x.incident_id} onClick={()=>choose(x.incident_id)}><div><Badge className="actual-candidate-badge" variant="outline">{x.classification?classifications[x.classification]:candidateLabel(x.candidate_type,x.title)}</Badge><time>{incidentWhen(x.start_ts,firstDay)}</time></div><strong>{incidentTitle(x.title)}</strong></button>)}
      {s.incidents.data&&!items.length&&<div role="status" className="result-empty">{selectedBin?<><p>{binLabel(selectedBin.start)} 구간에 후보 없음</p><Button variant="outline" size="sm" onClick={()=>applyQuery(query)}>구간 선택 해제</Button></>:<p>조건에 맞는 후보 없음</p>}</div>}
      <div className="result-toolbar actual-incident-pages"><Button variant="outline" disabled={s.working||s.incidents.loading||!s.incidents.data?.page.previous_cursor} onClick={()=>{onClear();void model.list(s.query,s.incidents.data!.page.previous_cursor!)}}>이전</Button><Button variant="outline" disabled={s.working||s.incidents.loading||!s.incidents.data?.page.next_cursor} onClick={()=>{onClear();void model.list(s.query,s.incidents.data!.page.next_cursor!)}}>다음</Button></div>
    </Card><Card ref={detailRef} className="actual-incident-detail" role="region" aria-label="선택 이상 후보 상세"><Status load={s.incident} retry={()=>choose(s.incidentId)}/>{incident&&<>
      <header className="actual-incident-heading"><h2>{incidentTitle(incident.incident.title)}</h2><Badge className={`actual-candidate-badge is-${incident.incident.candidate_type}`} variant="outline">{incident.incident.classification?classifications[incident.incident.classification]:'미분류'} · {candidateLabel(incident.incident.candidate_type,incident.incident.title)}</Badge></header>
      <dl className="actual-incident-facts"><dt>관련 실행</dt><dd>{where}</dd><dt>관측 범위</dt><dd>{incidentWhen(incident.incident.start_ts,day)}{incident.incident.end_ts&&incident.incident.end_ts!==incident.incident.start_ts?` ~ ${incidentWhen(incident.incident.end_ts,day)}`:''}</dd><dt>출처</dt><dd>{[...new Set(incident.evidence.map(e=>sourceLabel(e.record.event)))].join(' · ')||'—'}</dd></dl>
      {setupOpen&&<AiProfileSetupDialog model={aiSetup} continueLabel="AI 해석 요청 계속" description={null} onClose={()=>setSetupOpen(false)} onContinue={()=>void continueAi()} restoreFocus={()=>aiTrigger.current?.focus()}/>}{response?<AiAnalysisResult analysis={a!} response={response} logWarnings={logWarnings} onLogDetails={onLogDetails} onEvidence={onEvidence} messages={{...cited,...Object.fromEntries(incident.evidence.map(e=>[e.record.event.event_id,e.record.event.message]))}}/>:<section className="actual-anomaly-ai"><h3>AI 해석</h3>{(progressText||aiText)&&<p >{progressText||aiText}</p>}<AiParsingWarning warnings={logWarnings} onDetails={onLogDetails}/><div className="actual-anomaly-ai-controls"><Button ref={aiTrigger} disabled={s.working||activeAnalysis(a)||aiSetup.busy()} onClick={()=>void requestAi()}>{progressText??(s.working?'AI 요청 접수 중':'AI 해석 요청')}</Button></div>{s.analysis.error&&<div role="alert"><ErrorNotice announce={false} text={`AI 상태 조회 실패 · ${s.analysis.error}`}/><Button variant="outline" size="sm" disabled={s.analysis.loading} onClick={()=>void model.analysis()}>다시 조회</Button></div>}</section>}
      {a?.status==='failed'&&<AiErrorDetails key={a.analysis_id} info={analysisDiagnostic(a.error_message)} analysisId={a.analysis_id}/>}
      {s.actionDiagnostic?<AiErrorDetails info={s.actionDiagnostic}/>:s.actionError&&<ErrorNotice text={s.actionError}/>}{s.notice&&<p role="status">{s.notice}</p>}{s.working&&<p role="status">요청 처리 중</p>}
      <div className="actual-anomaly-evidence-heading"><h3>자동 수집 관련 로그 {incident.evidence.length}건</h3></div><div className="actual-anomaly-evidence"><table className="sl-table"><colgroup><col className="is-time"/><col className="is-source"/><col className="is-level"/><col/><col className="is-file"/></colgroup><thead><tr><th>시각</th><th>출처</th><th>레벨</th><th>메시지</th><th>파일·행</th></tr></thead><tbody>{byTime(incident.evidence).map((e,i)=><tr key={`${e.role}-${e.record.event.event_id}-${i}`} className={e.record.event.level==='ERROR'?'is-error':e.record.event.level==='WARN'?'is-warn':''}><td>{incidentWhen(e.record.event.ts??null,day)}</td><td className="actual-anomaly-source" title={sourceLabel(e.record.event)}><span>{sourceLabel(e.record.event)}</span></td><td>{shown(e.record.event.level)}</td><td className="actual-message" title={e.record.event.message}><span>{e.record.event.message}</span></td><td className="actual-anomaly-file" title={`${e.record.event.source_file}:${e.record.event.line_no}`}><Button variant="link" onClick={()=>onEvidence(e.record.event.event_id)}>{e.record.event.source_file.split('/').at(-1)}:{e.record.event.line_no}</Button></td></tr>)}</tbody></table></div>
      <div className="actual-anomaly-actions">{incident.evidence[0]&&<Button onClick={()=>onEvidence(incident.evidence[0].record.event.event_id)}>확인 지점 보기</Button>}<Button variant="outline" disabled={s.working||!s.timelineProcess.data} onClick={()=>{if(s.timelineProcess.data)onTimeline(s.timelineProcess.data.execution_id)}}>타임라인에서 보기</Button></div>{(s.timelineProcess.loading||s.timelineProcess.error)&&(s.timelineProcess.loading?<p className="caption" role="status">공정 확인 중…</p>:<ErrorNotice className="caption" text={s.timelineProcess.error}/>)}<IncidentFeedback key={incident.incident.incident_id} api={api} jobId={jobId} incidentId={incident.incident.incident_id}/>
      <div className="actual-anomaly-meta">{metrics.length>0&&<table className="sl-table actual-anomaly-metrics"><tbody>{metrics.map(([label,value],i)=><tr key={i}><th scope="row">{label}</th><td>{value}</td></tr>)}</tbody></table>}<Status load={s.analyses} retry={()=>void model.history()}/>{s.analyses.data&&!s.analyses.data.items.length&&<p className="caption">AI 요청 이력 없음</p>}{s.analyses.data?.items.map(x=><div key={x.analysis_id}><Button variant="link" disabled={s.working} onClick={()=>void model.analysis(x.analysis_id)}>{purposes[x.purpose]} · {analysisStatus[x.status]} · {requested(x.requested_at)}</Button></div>)}{a&&!response&&activeAnalysis(a)&&<Button variant="outline" disabled={s.working} onClick={()=>void model.mutate('cancel')}>AI 요청 취소</Button>}</div>
    </>}</Card></div>}
  </section>
}

// -319: VS Code-like minimap beside the integrated log, replacing the separate distribution chart. Marks follow the rendered
// rows (a wrapped message is taller); time marks show where along the process the view is. A click jumps to the row there
// (an ERROR/WARN row close by wins) and highlights it; a drag scrolls.
export function LogMinimap({target,rows,selectedId}:{target:RefObject<HTMLDivElement|null>;rows:[id:string,tone:string,time:string][];selectedId?:string}){
  const [view,setView]=useState({top:0,height:1})
  const drag=useRef<{y:number;moved:boolean}|null>(null),boxes=useRef<{top:number;height:number}[]>([])
  const key=rows.map(row=>row.join(':')).join('|')
  // -405: one event = one equal slot, so a wrapped long message or the window width does not change the map
  const marks=useMemo(()=>rows.map((_,i)=>({top:i/rows.length,height:1/rows.length})),[rows.length])
  useLayoutEffect(()=>{
    const box=target.current;if(!box)return
    const measureView=()=>{const top=rowFraction(boxes.current,box.scrollTop);setView({top,height:Math.max(0,rowFraction(boxes.current,box.scrollTop+box.clientHeight)-top)})}
    const measure=()=>{boxes.current=[...box.querySelectorAll<HTMLElement>('tbody tr')].map(row=>({top:row.offsetTop,height:row.offsetHeight}));measureView()}
    measure()
    const observer=new ResizeObserver(measure);observer.observe(box);if(box.firstElementChild)observer.observe(box.firstElementChild)
    box.addEventListener('scroll',measureView,{passive:true})
    return()=>{observer.disconnect();box.removeEventListener('scroll',measureView)}
  },[target,key])
  const times=[0,1,2,3,4].map(k=>nearest(marks,k/4,()=>0)).filter((index,k,all)=>index>=0&&all.findIndex(other=>rows[other]?.[2]===rows[index]?.[2])===k)
  const fraction=(event:PointerEvent<HTMLDivElement>)=>{const rect=event.currentTarget.getBoundingClientRect();return Math.min(1,Math.max(0,(event.clientY-rect.top)/Math.max(1,rect.height)))}
  const scrollTo=(event:PointerEvent<HTMLDivElement>)=>{const box=target.current,list=boxes.current;if(!box||!list.length)return;const at=fraction(event)*list.length,i=Math.min(list.length-1,Math.floor(at)),row=list[i];box.scrollTop=row.top+(at-i)*row.height-box.clientHeight/2}
  const jump=(event:PointerEvent<HTMLDivElement>)=>{
    const box=target.current,index=nearest(marks,fraction(event),i=>loud.has(rows[i]?.[1])?0.012:0),row=box?.querySelectorAll<HTMLElement>('tbody tr')[index]
    if(!box||!row)return
    box.scrollTop=row.offsetTop-box.clientHeight/2+row.offsetHeight/2
    row.classList.remove('is-located');void row.offsetWidth;row.classList.add('is-located')
    window.setTimeout(()=>row.classList.remove('is-located'),1600)
  }
  return <div className="actual-log-minimap" role="scrollbar" aria-label="통합 로그 위치 미니맵" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(view.top*100)} tabIndex={0}
    onKeyDown={event=>{const box=target.current;if(!box)return;if(event.key==='Home'){event.preventDefault();box.scrollTop=0}else if(event.key==='End'){event.preventDefault();box.scrollTop=box.scrollHeight}else if(event.key==='ArrowUp'||event.key==='ArrowDown'){event.preventDefault();box.scrollTop+=event.key==='ArrowUp'?-box.clientHeight/3:box.clientHeight/3}}}
    onPointerDown={event=>{event.currentTarget.setPointerCapture(event.pointerId);drag.current={y:event.clientY,moved:false}}}
    onPointerMove={event=>{const d=drag.current;if(!d||!(event.buttons&1))return;if(Math.abs(event.clientY-d.y)>3)d.moved=true;if(d.moved)scrollTo(event)}}
    onPointerUp={event=>{const d=drag.current;drag.current=null;if(d&&!d.moved)jump(event)}}>
    <div className="actual-log-minimap-times">{times.map((index,k)=><time key={index} style={{top:`${marks[index].top*100}%`,transform:`translateY(-${k/Math.max(1,times.length-1)*100}%)`}}>{rows[index]?.[2]}</time>)}</div>
    <div className="actual-log-minimap-track">{marks.map((mark,i)=><i key={rows[i]?.[0]??i} className={`${rows[i]?.[1]??''}${rows[i]?.[0]===selectedId?' is-selected':''}`} style={{top:`${mark.top*100}%`,height:`max(1px, calc(${mark.height*100}% - 1px))`}}/>)}<span style={{top:`${view.top*100}%`,height:`${view.height*100}%`}}/></div>
  </div>
}
// minimap tones and what they mean; BackendResultWorkspace picks the tone per event (-405 legend)
const minimapTones=[['is-error','ERROR 레벨'],['is-warn','WARN 레벨 · 알람'],['is-run','실행 시작'],['is-param','파라미터 값']] as const
const loud=new Set<string|undefined>(['is-error','is-warn','is-alarm'])
export function MinimapLegend(){
  return <Tooltip><TooltipTrigger asChild><Button variant="ghost" size="icon-sm" aria-label="미니맵 색 안내"><CircleHelp aria-hidden="true"/></Button></TooltipTrigger><TooltipContent side="bottom" align="end" className="actual-minimap-legend">
    <p>미니맵 정보</p>
    <ul>{minimapTones.map(([tone,label])=><li key={tone}><i className={tone}/>{label}</li>)}</ul>
  </TooltipContent></Tooltip>
}
// fraction (0~1, in rows) of the table scroll position y; rows are pixel boxes measured from the table
function rowFraction(rows:{top:number;height:number}[],y:number){
  let i=-1;while(i+1<rows.length&&rows[i+1].top<=y)i++
  return i<0?0:(i+Math.min(1,(y-rows[i].top)/Math.max(1,rows[i].height)))/rows.length
}
// the row whose middle is closest to the fraction; bonus lets an ERROR/WARN/alarm row a few slots away win over a plain row
function nearest(marks:{top:number;height:number}[],fraction:number,bonus:(index:number)=>number){
  let best=-1,distance=Infinity
  marks.forEach((mark,i)=>{const d=Math.abs(mark.top+mark.height/2-fraction)-bonus(i);if(d<distance){best=i;distance=d}})
  return best
}
