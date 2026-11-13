import { BackendPatchComparisonScreen } from '../patch-comparison/BackendPatchComparisonScreen'
import { ComparisonWorkspace } from '../comparison-api/ComparisonWorkspace'
import { ModuleComparisonScreen } from '../comparison-api/ModuleComparisonScreen'
import { SherlogSelect } from '../../components/ui/select'
import { parsingWarnings } from './parsingWarnings'
import { Incidents, LogMinimap, MinimapLegend } from './FollowupScreens'
import { ArrowLeft, ChartGantt, ChevronLeft, ChevronRight, FileSearch, SlidersHorizontal, TriangleAlert } from 'lucide-react'
import { CsvExport } from './CsvExport'
import { ResultTargetSwitcher } from './ResultTargetSwitcher'
import { EvidencePresentation } from './FloatingEvidence'
import { TimelineSourceEvidence } from './TimelineSourceEvidence'
import { DateTimeField } from './DateTimeField'
import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from 'react'
import type { ApiExecution, ApiExecutionPage, ApiEventType, ApiLevel, ApiPageInfo, ApiJobProgress, ApiJobListItem } from '../../../../shared/api-types.ts'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { ResultNavigationRequest } from '../../components/navigation'
import { SideNavigation } from '../../components/SideNavigation'
import { Button } from '../../components/ui/button'
import { Dialog, DialogTrigger, DialogContent, DialogHeader, DialogTitle } from '../../components/ui/dialog'
import { Card } from '../../components/ui/card'
import { Badge } from '../../components/ui/badge'
import { Alert, AlertTitle, AlertDescription } from '../../components/ui/alert'
import { SelectableTableRow } from '../../components/ui/selectable-table-row'
import { attribute, clockTime, duration, executionStatus, jobLogTypes, pairTimelineRows, processSubmodules, shortDuration, BackendResultModel, type ExecutionQuery, type TimelineFilters } from './model.ts'
import { ErrorNotice } from '../../components/ErrorNotice'
import '../style.css'
import './style.css'

const show=(value:unknown)=>value===null||value===undefined?'—':String(value)
const incidentCount=(value:unknown)=>typeof value==='number'&&Number.isInteger(value)&&value>0?String(value):''
const viewTitles={list:'공정 분석 결과',detail:'실행 상세',timeline:'공정 타임라인',incidents:'이상 분석'} as const
// -319: time of day; the date only when an event is not on the analysed day (a process can cross midnight)
const logTime=(ts:string|null|undefined,day:string)=>{if(!ts)return '—';const [date,full]=ts.split('T'),time=full?.split('.')[0];return time===undefined||date===day?time??date:`${date.slice(5).replace('-','/')} ${time}`}
// -318: the process key (LOT_PJ@time / PJ@time) first, then type·recipe·start
function timelineLabel(load:{data:ApiExecution|null;error:string},id:string,day:string){const row=load.data;if(!row||row.execution_id!==id)return load.error?'공정 정보 조회 실패':'공정 정보 조회 중';const key=row.attributes.process_key;return [key.state==='confirmed'?key.value:null,row.process_type,attribute(row.attributes.recipe),row.start_ts?`${logTime(row.start_ts,day)} 시작`:null].filter(Boolean).join(' · ')}
const executionTone=(row:ApiExecution)=>row.end_status==='ABORTED'||row.end_status==='aborted'?'stopped':row.pairing_status==='paired'?'normal':row.pairing_status==='range_cut'||row.pairing_status==='boundary_only'?'unknown':'warning'
const executionTime=(value:string|null)=>value?value.includes('T')?value.split('T')[1]:value:'—'
const executionDuration=(row:ApiExecution)=>row.duration.value_ms===null?'—':row.duration.value_ms>=1000?`${(row.duration.value_ms/1000).toLocaleString('ko-KR',{maximumFractionDigits:3})}s`:`${row.duration.value_ms.toLocaleString('ko-KR',{maximumFractionDigits:3})}ms`
function Panel({title,children,actions,className='' }:{title:string;children:ReactNode;actions?:ReactNode;className?:string}){return <Card className={`result-panel ${className}`.trim()} role="region" aria-label={title}><div className="result-panel-heading"><h2 tabIndex={-1}>{title}</h2>{actions}</div><div className="actual-result-content">{children}</div></Card>}
function ReadState({value,retry}:{value:{loading:boolean;error:string};retry:()=>void}){return <>{value.loading&&<p role="status">조회 중…</p>}{value.error&&<Alert variant="destructive" role="alert"><AlertTitle>실제 결과 조회 실패</AlertTitle><AlertDescription><ErrorNotice announce={false} text={value.error}/><Button variant="outline" size="sm" onClick={retry}>다시 조회</Button></AlertDescription></Alert>}</>}
function Pages({page,busy,onPage}:{page:ApiPageInfo;busy:boolean;onPage:(cursor:string)=>void}){return <nav className="result-toolbar actual-pages" aria-label="서버 결과 페이지"><Button variant="outline" size="icon-sm" aria-label="이전 페이지" disabled={busy||!page.previous_cursor} onClick={()=>onPage(page.previous_cursor!)}><ChevronLeft aria-hidden="true"/></Button><Button variant="outline" size="icon-sm" aria-label="다음 페이지" disabled={busy||!page.next_cursor} onClick={()=>onPage(page.next_cursor!)}><ChevronRight aria-hidden="true"/></Button></nav>}
function Executions({data,busy,pairProcesses=false,onSelect,onTimeline,onPage,onAnomaly}:{data:ApiExecutionPage;busy:boolean;pairProcesses?:boolean;onSelect:(id:string)=>void;onTimeline:(id:string)=>void;onPage:(cursor:string)=>void;onAnomaly?:(id:string)=>void}){
  const displayRows:ApiExecution[]=[]
  const pairedPosts=new Map<string,ApiExecution>(),matchedPosts=new Set<string>()
  if(pairProcesses)for(const proc of data.items.filter(row=>row.process_type==='PROC')){
    const post=data.items.find(candidate=>candidate.process_type==='POST'&&candidate.wafer_run_id!==null&&candidate.wafer_run_id===proc.wafer_run_id&&!matchedPosts.has(candidate.execution_id))
    if(post){pairedPosts.set(proc.execution_id,post);matchedPosts.add(post.execution_id)}
  }
  for(const row of data.items){
    if(row.process_type==='POST'&&matchedPosts.has(row.execution_id))continue
    displayRows.push(row)
    const post=pairedPosts.get(row.execution_id)  // 같은 웨이퍼로 연결된 POST만 PROC 바로 아래
    if(post)displayRows.push(post)
  }
  return <><div className="result-table-scroll"><table className="sl-table actual-executions" aria-label="실제 공정 실행 목록"><thead><tr>{['공정 ID','공정','레시피','슬롯','시작','소요','상태','보기'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{displayRows.map(row=>{
    const count=incidentCount(row.metrics.candidate_count)
    // 11-09 팀미팅: 중단 공정은 행 전체를 강조해 목록에서 바로 보이게 한다
    const rowClass=[row.process_type==='POST'?'result-post':'',executionTone(row)==='stopped'?'is-stopped':''].filter(Boolean).join(' ')
    return <tr key={row.execution_id} className={rowClass||undefined}>
      <td className="mono-2 actual-process-key" title={attribute(row.attributes.process_key)}>{attribute(row.attributes.process_key)}</td>
      <td>{show(row.process_type)}</td>
      <td>{attribute(row.attributes.recipe)}</td>
      <td>{attribute(row.attributes.slot)}</td>
      <td className="mono-2" title={executionTime(row.start_ts)}>{clockTime(row.start_ts)}</td>
      <td title={`${executionDuration(row)} · ${row.duration.method}${row.duration.reason?` · ${row.duration.reason}`:''}`}>{shortDuration(row.duration.value_ms)}</td>
      <td><Badge variant="outline" title={`${show(row.end_status)} · ${row.pairing_status}`} className={`result-status is-${executionTone(row)}`}>{executionStatus(row)}</Badge></td>
      <td><div className="result-row-actions"><Button variant="outline" size="icon-sm" disabled={row.execution_type!=='process'} aria-label={`실행 ${row.execution_id} 타임라인`} onClick={event=>{event.stopPropagation();onTimeline(row.execution_id)}}><ChartGantt aria-hidden="true"/></Button>{onAnomaly&&row.metrics.candidate_count!==0&&<Button variant="outline" size="sm" title="이상 분석" aria-label={`실행 ${row.execution_id} 이상 분석${count?` · 후보 ${count}건`:''}`} onClick={event=>{event.stopPropagation();onAnomaly(row.execution_id)}}><TriangleAlert aria-hidden="true"/>{count&&<span>{count}</span>}</Button>}</div></td>
    </tr>
  })}</tbody></table></div>{!data.items.length&&<p className="result-empty" role="status">조건에 맞는 실행 없음</p>}<Pages page={data.page} busy={busy} onPage={onPage}/></>
}
function executionTitle(row:ApiExecution){
  const wafer=row.attributes.wafer
  const subject=wafer?.state==='confirmed'&&wafer.value?`웨이퍼 ${wafer.value}`:'공정 실행'
  return row.execution_type==='process'?`${subject} · ${show(row.process_type)}`:`${row.name||(row.step_no!==null?`Step ${row.step_no}`:row.execution_type)} · ${show(row.process_type)}`
}
function ExecutionIdentity({id}:{id:string}){
  const [message,setMessage]=useState(''),[copying,setCopying]=useState(false),text=useRef<HTMLTextAreaElement>(null)
  async function copy(){
    setCopying(true)
    try{
      try{await navigator.clipboard.writeText(id)}
      catch{
        // Electron denies browser permissions. Copy only this visible, selected ID.
        if(!text.current)throw new Error('ID unavailable')
        text.current.focus();text.current.select()
        if(!document.execCommand('copy'))throw new Error('Copy unavailable')
      }
      setMessage('실행 ID 복사됨')
    }
    catch{setMessage('복사 실패')}
    finally{setCopying(false)}
  }
  return <Dialog onOpenChange={()=>setMessage('')}><DialogTrigger asChild><Button variant="outline" size="sm">실행 ID 보기</Button></DialogTrigger><DialogContent className="execution-id-dialog" aria-describedby={undefined}><DialogHeader><DialogTitle>실행 ID</DialogTitle></DialogHeader><textarea ref={text} className="execution-id-value" aria-label="실행 ID 값" readOnly value={id} rows={3}/><div className="execution-id-actions"><span role="status">{message}</span><Button variant="outline" size="sm" disabled={copying} onClick={()=>void copy()}>ID 복사</Button></div></DialogContent></Dialog>
}
export interface ResultNavigationControls {canBack:boolean;canForward:boolean;canRefresh:boolean;refreshing:boolean;back:()=>void;forward:()=>void;clearForward:()=>void;refresh:()=>void}
export function BackendResultWorkspace({api,job,notify,onHome,onSettings,onStatus,onOpenJob,onOpenAnomaly,onSectionChange,onShown,onNavigationChange,navigation}:{navigation?:ResultNavigationRequest;notify?:(text:string)=>void;onShown?:(section:'results'|'anomaly'|'comparison'|'patch'|'heatmap')=>void;onNavigationChange?:(controls:ResultNavigationControls|null)=>void;api:BackendApi;job:ApiJobProgress;onHome:()=>void;onSettings:()=>void;onStatus:()=>void;onPatch?:()=>void;onOpenJob?:(job:ApiJobProgress,section?:'results'|'anomaly')=>void;onOpenAnomaly?:(job:ApiJobListItem,processExecutionId?:string)=>void;onSectionChange?:(section:'results'|'anomaly'|'comparison'|'patch'|'heatmap',processExecutionId?:string)=>void}){
  const [model]=useState(()=>new BackendResultModel(api,job)),state=useSyncExternalStore(model.subscribe,model.snapshot)
  const [comparisonMode,setComparisonMode]=useState<'heatmap'|'comparison'|'patch'|null>(null)
  const [refreshRevision,setRefreshRevision]=useState(0)
  const [logTypes,setLogTypes]=useState<string[]|null>(null)
  const evidenceTrigger=useRef<HTMLElement|null>(null)
  const popupEvidence=state.view==='timeline'||state.view==='incidents'
  useEffect(()=>{let live=true;setLogTypes(null);jobLogTypes(api,job.job_id).then(types=>{if(live)setLogTypes(types)},()=>{if(live)setLogTypes([])});return()=>{live=false}},[api,job.job_id])
  const [submodules,setSubmodules]=useState<string[]|null>(null)
  useEffect(()=>{if(!state.processId)return;let live=true;setSubmodules(null);processSubmodules(api,job.job_id,state.processId).then(names=>{if(live)setSubmodules(names)},()=>{if(live)setSubmodules([])});return()=>{live=false}},[api,job.job_id,state.processId])
  const [query,setQuery]=useState<ExecutionQuery>({}),[sortMode,setSortMode]=useState<'priority'|'start'>('start'),[statusFilter,setStatusFilter]=useState<'all'|'stopped'|'warning'|'normal'>('all'),[before,setBefore]=useState(15),[after,setAfter]=useState(15)
  useEffect(()=>{void model.initialize();return model.dispose},[model])
  useEffect(()=>{if(navigation?.section==='comparison'||navigation?.section==='heatmap'||navigation?.section==='patch')setComparisonMode(navigation.section);else if(navigation){setComparisonMode(null)};if(navigation?.section==='anomaly')model.showIncidents(navigation.processExecutionId);else if(navigation?.section==='results')model.backToList()},[navigation,model])
  useEffect(()=>{document.querySelector<HTMLElement>('.actual-result-main h1')?.focus()},[state.view])
  // -329: the sidebar inside this workspace switches screens locally; the app bar breadcrumb follows what is shown
  const shown=comparisonMode??(state.view==='incidents'?'anomaly':'results')
  useEffect(()=>{onShown?.(shown)},[shown,onShown])
  const refreshing=state.summary.loading||state.executions.loading||state.detail.loading||state.timeline.loading
  const refreshCurrent=useCallback(()=>{if(refreshing)return;if(comparisonMode){setRefreshRevision(value=>value+1);return}if(state.view==='incidents')setRefreshRevision(value=>value+1);void model.refresh()},[comparisonMode,model,refreshing,state.view])
  useEffect(()=>{onNavigationChange?.({canBack:!comparisonMode&&model.canBack(),canForward:!comparisonMode&&model.canForward(),canRefresh:true,refreshing,back:()=>{void model.back()},forward:()=>{void model.forward()},clearForward:()=>model.clearForward(),refresh:refreshCurrent})},[comparisonMode,model,onNavigationChange,refreshCurrent,refreshing,state.future.length,state.history.length])
  useEffect(()=>()=>onNavigationChange?.(null),[onNavigationChange])
  useEffect(()=>{if(state.eventId&&!popupEvidence){const heading=document.querySelector<HTMLElement>('.actual-result-main [aria-label="실제 이벤트·원문 근거"] h2');heading?.focus();heading?.scrollIntoView({block:'nearest'})}},[state.eventId,popupEvidence])
  const summary=state.summary.data,detail=state.detail.data,event=state.event.data,source=state.source.data
  const lastExecutions=useRef<ApiExecutionPage|null>(null),logScroll=useRef<HTMLDivElement>(null)
  const previousView=state.history.at(-1)?.view??'list',day=`${job.target_date.slice(0,4)}-${job.target_date.slice(4,6)}-${job.target_date.slice(6,8)}`
  if(state.executions.data)lastExecutions.current=state.executions.data
  const visibleExecutions=state.executions.data||(state.executions.loading?lastExecutions.current:null)
  // -318: an END whose start line is not in this day's logs is hidden by default (D03: a process belongs to its start date)
  const [showOrphans,setShowOrphans]=useState(false),orphanCount=visibleExecutions?.items.filter(row=>row.pairing_status==='orphan_end').length??0
  const filteredExecutions=visibleExecutions&&{...visibleExecutions,items:visibleExecutions.items.filter(row=>(showOrphans||row.pairing_status!=='orphan_end')&&(statusFilter==='all'||executionTone(row)===statusFilter))}
  const sortedExecutions=filteredExecutions?{...filteredExecutions,items:[...filteredExecutions.items].sort((a,b)=>{
    if(sortMode==='start')return (a.start_ts||'').localeCompare(b.start_ts||'')
    const priority={stopped:0,warning:1,unknown:2,normal:3}
    return priority[executionTone(a)]-priority[executionTone(b)]||a.ordinal-b.ordinal
  })}:null
  const applyExecutionFilter=(field:'process_type'|'pairing_status',value:string)=>{
    const next={...query}
    if(field==='process_type'){
      if(value)next.process_type=value as ExecutionQuery['process_type']
      else delete next.process_type
    }else if(value)next.pairing_status=value as ExecutionQuery['pairing_status']
    else delete next.pairing_status
    setQuery(next);void model.list(next)
  }
  const showPatch=()=>setComparisonMode('patch')
  const showResults=()=>onSectionChange?onSectionChange('results'):model.backToList()
  const showIncidents=()=>onSectionChange?onSectionChange('anomaly'):model.showIncidents()
  const showProcessIncidents=(id:string)=>{setComparisonMode(null);if(onSectionChange)onSectionChange('anomaly',id);else model.showIncidents(id)}
  // -405: same rule as the list's 이상 분석 button — hidden only when the process has 0 candidates.
  // Only the list API adds candidate_count, so take it from the list row the timeline was opened from.
  const timelineCount=visibleExecutions?.items.find(row=>row.execution_id===state.processId)?.metrics.candidate_count
  const timelineIncidents=timelineCount===0?null:incidentCount(timelineCount)
  const timelineRows=state.timeline.data?pairTimelineRows(state.timeline.data.items):[]
  const timelineSelected=timelineRows.find(({record,twin})=>record.event.event_id===state.eventId||twin?.event.event_id===state.eventId)?.record.event.event_id??state.eventId
  const selectPopupEvent=(id:string)=>{
    const active=document.activeElement
    if(active instanceof HTMLElement&&!active.closest('.actual-evidence-popup'))evidenceTrigger.current=active
    void model.selectEvent(id)
  }
  const closePopupEvidence=()=>{
    const selected=state.view==='timeline'?document.querySelector<HTMLElement>('.actual-timeline [aria-selected="true"] .actual-log-source'):evidenceTrigger.current
    model.clearEvidence();if(selected?.isConnected)selected.focus({preventScroll:true})
  }
  if(comparisonMode==='patch')return <div className="app-with-navigation"><SideNavigation actual current="patch" onHome={onHome} onSettings={onSettings} onResults={()=>{setComparisonMode(null);model.backToList()}} onAnomaly={()=>{setComparisonMode(null);model.showIncidents()}} onComparison={()=>setComparisonMode('comparison')} onHeatmap={()=>setComparisonMode('heatmap')}/><BackendPatchComparisonScreen api={api} job={job} refreshRequest={refreshRevision}/></div>
  if(comparisonMode)return <div className="app-with-navigation"><SideNavigation actual onPatch={showPatch} current={comparisonMode} onHome={onHome} onSettings={onSettings} onResults={()=>{setComparisonMode(null);model.backToList()}} onAnomaly={()=>{setComparisonMode(null);model.showIncidents()}} onComparison={()=>setComparisonMode('comparison')} onHeatmap={()=>setComparisonMode('heatmap')}/>{comparisonMode==='comparison'?<ModuleComparisonScreen api={api} job={job} refreshRequest={refreshRevision}/>:<ComparisonWorkspace key={comparisonMode} api={api} job={job} notify={notify} mode={comparisonMode} refreshRequest={refreshRevision} onBack={()=>setComparisonMode(null)} onAnomaly={onOpenAnomaly}/>}</div>
  return <div className="app-with-navigation"><SideNavigation actual onPatch={showPatch} onComparison={()=>setComparisonMode('comparison')} onHeatmap={()=>setComparisonMode('heatmap')} current={state.view==='incidents'?'anomaly':'results'} anomalyScope={state.incidentProcessId?'특정 공정':'전체'} onAnomaly={showIncidents} onHome={onHome} onSettings={onSettings} onResults={showResults}/><main className="selection-main result-main actual-result-main">
    <header className="actual-result-header"><div>{(state.view==='detail'||state.view==='timeline'||(state.view==='incidents'&&state.history.length>0))&&<Button variant="ghost" size="sm" className="actual-back" aria-label={`돌아가기: ${viewTitles[previousView]}`} onClick={()=>void model.back()}><ArrowLeft aria-hidden="true"/>{viewTitles[previousView]}</Button>}<h1 className="title-1" tabIndex={-1}>{viewTitles[state.view]}</h1></div>{state.view==='detail'&&<div className="result-toolbar"><Button variant="outline" onClick={onStatus}>작업 상태</Button><Button onClick={showIncidents}>이상 분석 열기</Button></div>}</header>
    {onOpenJob&&<ResultTargetSwitcher compact={state.view==='list'||state.view==='incidents'} api={api} job={job} onOpen={next=>onOpenJob(next,state.view==='incidents'?'anomaly':'results')}/>}
    {state.view==='list'&&<>
      <section className="actual-summary" role="region" aria-label="공정 분석 요약"><ReadState value={state.summary} retry={()=>void model.summary()}/>{summary&&<>
        {['failed','cancelled'].includes(summary.job.status)&&<Alert role="note"><AlertTitle>{summary.job.status==='failed'?'실패한 분석':'취소된 분석'}</AlertTitle><AlertDescription>저장된 부분 결과만 있음</AlertDescription></Alert>}{!summary.results_available&&<p role="status">저장된 분석 결과 없음</p>}
        <section className="result-counts actual-wafer-tiles" aria-label="웨이퍼 상태 필터">{([['처리한 웨이퍼',summary.wafer_tiles.total,'all'],['중단',summary.wafer_tiles.interrupted,'stopped'],['주의',summary.wafer_tiles.attention,'warning'],['특이사항 없음',summary.wafer_tiles.clear,'normal']] as const).map(([name,count,tone])=><button type="button" className={`is-${tone}`} aria-pressed={statusFilter===tone} onClick={()=>setStatusFilter(current=>current===tone&&tone!=='all'?'all':tone)} key={name}><span>{name}</span><strong>{count}<small>장</small></strong>{tone==='all'&&summary.wafer_tiles.unknown>0&&<small className="actual-wafer-unknown" title="관측·식별이 완전하지 않거나 필요한 PROC/POST가 빠져 중단·주의·특이사항 없음을 정하지 않은 웨이퍼(그날 읽지 못한 줄이 있어도 여기에 듭니다)">판단 불가 {summary.wafer_tiles.unknown}장</small>}</button>)}</section>
        <div className="result-metrics">{[['PROC 공정',summary.process_counts.proc,'이 날 시작한 PROC 공정'],['POST 공정',summary.process_counts.post,'이 날 시작한 POST 공정'],['오류 후보',summary.incident_count,'오류 후보'],['읽은 로그 파일',summary.day.file_count-summary.excluded_file_count,'분석에 쓴 로그 파일']].map(([name,count,hint])=><div key={name} title={String(hint)}><span>{name}</span><strong>{count}</strong></div>)}</div>
        {/* -580: a file left out (over the size cap, unreadable alarm) was only on the progress screen */}
        {summary.excluded_file_count>0&&<p className="actual-excluded-files" role="note"><TriangleAlert aria-hidden="true"/><span>분석에서 제외된 파일 <strong>{summary.excluded_file_count}개</strong> · 크기 상한을 넘거나 읽지 못해 결과에 들어가지 않았습니다.</span><Button variant="link" size="sm" onClick={onStatus}>파일 처리 내역 보기</Button></p>}
      </>}</section>
      <Panel className="actual-list-panel" title="공정 실행 목록" actions={<><form className="result-controls actual-execution-filters" onSubmit={event=>{event.preventDefault();void model.list(query)}}><label>정렬<SherlogSelect aria-label="실행 정렬" value={sortMode} onChange={e=>setSortMode(e.target.value as typeof sortMode)}><option value="start">시작 시각순</option><option value="priority">확인 우선순</option></SherlogSelect></label><label>공정<SherlogSelect aria-label="공정 종류" value={query.process_type||''} onChange={e=>applyExecutionFilter('process_type',e.target.value)}><option value="">PROC + POST</option><option>PROC</option><option>POST</option></SherlogSelect></label><input aria-label="Recipe 필터" value={query.recipe||''} onChange={e=>setQuery({...query,recipe:e.target.value||undefined})} placeholder="레시피 검색"/></form></>}><ReadState value={{...state.executions,loading:false}} retry={()=>void model.list()}/>{state.executions.loading&&<span className="actual-list-loading" role="status">목록 업데이트 중…</span>}{orphanCount>0&&<p className="actual-orphan-note">{showOrphans?`시작 기록 없는 공정 ${orphanCount}건 표시 중`:`시작 기록 없는 공정 ${orphanCount}건 숨김`}<Button variant="link" size="sm" onClick={()=>setShowOrphans(value=>!value)}>{showOrphans?'숨기기':'보기'}</Button></p>}{sortedExecutions&&<Executions data={sortedExecutions} busy={state.executions.loading} pairProcesses={!query.process_type} onSelect={id=>void model.selectExecution(id)} onTimeline={id=>void model.openExecutionTimeline(id)} onAnomaly={showProcessIncidents} onPage={cursor=>void model.list(state.executionQuery,cursor)}/>}</Panel>
    </>}
    {state.view==='detail'&&<><Panel title="실행 정보" actions={<Badge variant="outline" className={`result-status is-${detail?.end_status==='ABORTED'||detail?.end_status==='aborted'?'stopped':detail?.pairing_status==='paired'?'normal':'warning'}`}>{detail?`${show(detail.end_status)} · ${detail.pairing_status}`:'조회 중'}</Badge>}><ReadState value={state.detail} retry={()=>void model.selectExecution(state.executionId)}/>{detail&&<>
      <div className="actual-detail-heading"><div><p className="caption">{detail.execution_type} · {show(detail.process_type)}</p><h2 className="title-2">{executionTitle(detail)}</h2></div><div className="result-toolbar"><ExecutionIdentity key={detail.execution_id} id={detail.execution_id}/>{detail.parent_execution_id&&<Button variant="outline" onClick={()=>void model.selectExecution(detail.parent_execution_id!)}>부모 실행</Button>}<Button disabled={detail.execution_type!=='process'} onClick={()=>void model.openTimeline()}>타임라인에서 보기</Button></div></div>
      <div className="actual-detail-times"><div><span>시작</span><strong>{show(detail.start_ts)}</strong></div><div><span>종료</span><strong>{show(detail.end_ts)}</strong></div><div><span>소요</span><strong>{duration(detail.duration)}</strong></div></div>
      <dl className="actual-result-facts">{Object.entries(detail.attributes).map(([name,attr])=><div key={name}><dt>{name}</dt><dd>{attribute(attr)}{attr.candidates.map((c,i)=><details key={i}><summary>{c.value} 근거 {c.event_ids.length}개</summary>{c.event_ids.map(id=><Button variant="link" key={id} onClick={()=>void model.selectEvent(id)}>이벤트 {id}</Button>)}</details>)}</dd></div>)}</dl>
      <div className="result-toolbar actual-evidence-actions">{detail.start_event_id&&<Button variant="outline" onClick={()=>void model.selectEvent(detail.start_event_id!)}>시작 이벤트 근거</Button>}{detail.end_event_id&&<Button variant="outline" onClick={()=>void model.selectEvent(detail.end_event_id!)}>종료 이벤트 근거</Button>}</div>
    </>}</Panel>{detail&&<Panel title="직접 하위 실행"><label>하위 계층<SherlogSelect aria-label="하위 실행 계층" value={state.childType} onChange={event=>void model.children(event.target.value as ApiExecution['execution_type'])}>{['step','function','subfunction','process'].map(s=><option key={s}>{s}</option>)}</SherlogSelect></label><ReadState value={state.children} retry={()=>void model.children()}/>{state.children.data&&<Executions data={state.children.data} busy={state.children.loading} onSelect={id=>void model.selectExecution(id)} onTimeline={id=>void model.openExecutionTimeline(id)} onPage={cursor=>void model.children(state.childType,cursor)}/>}</Panel>}</>}
    {state.view==='timeline'&&<Panel title="통합 로그" actions={<><span className="caption">{timelineLabel(state.detail,state.processId,day)}</span>{timelineIncidents!==null&&<Button variant="outline" size="sm" aria-label={`이 공정 이상 분석 보기${timelineIncidents?` · 후보 ${timelineIncidents}건`:''}`} onClick={()=>showProcessIncidents(state.processId)}><TriangleAlert aria-hidden="true"/>이상 분석{timelineIncidents&&<span>{timelineIncidents}</span>}</Button>}</>}><TimelineForm key={'filters-'+state.processId} day={day} logTypes={logTypes} submodules={submodules} initialFilters={state.timelineFilters} busy={state.timeline.loading} onApply={filters=>void model.timeline(filters)} actions={<><MinimapLegend/><CsvExport jobId={job.job_id} processId={state.processId} filters={state.timelineFilters}/></>}/><ReadState value={state.timeline} retry={()=>void model.timeline()}/>{state.timeline.data&&<>{state.timeline.data.untimed_count>0&&<p className="caption">시각 미상 이벤트 {state.timeline.data.untimed_count}개</p>}<div className="actual-log-workspace"><div ref={logScroll} className="result-table-scroll actual-timeline-scroll" role="region" aria-label="통합 로그 표" tabIndex={0}><table className="sl-table actual-timeline"><colgroup><col className="is-time"/><col className="is-level"/><col className="is-kind"/><col className="is-submodule"/><col className="is-event"/><col/></colgroup><thead><tr>{['시각','레벨','로그 종류','서브모듈','이벤트','메시지'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{timelineRows.map(({record:row,twin},i,all)=><SelectableTableRow key={row.event.event_id} aria-selected={state.eventId===row.event.event_id||state.eventId===twin?.event.event_id} disabled={state.timeline.loading} className={row.event.level==='ERROR'?'is-error':row.event.level==='WARN'?'is-warn':''} onSelect={()=>selectPopupEvent(row.event.event_id)}><td className={i>0&&logTime(all[i-1].record.event.ts,day)===logTime(row.event.ts,day)?'mono-2 is-same-time':'mono-2'}><Button variant="link" size="sm" className="actual-log-source mono-2" aria-label={`이벤트 ${row.event.event_id} 원문 로그 보기`} onClick={()=>selectPopupEvent(row.event.event_id)}>{logTime(row.event.ts,day)}</Button></td><td>{row.event.level?<Badge variant="outline" className="actual-log-badge">{row.event.level}</Badge>:show(row.event.level)}</td><td><Badge variant="outline" className="actual-log-badge">{twin?'sub+seq':row.event.log_type}</Badge></td><td>{show(row.event.submodule)}</td><td>{show(row.event.event_type)}</td><td className="mono-2 actual-message"><span title={row.event.message}>{row.event.message}</span></td></SelectableTableRow>)}</tbody></table></div>{state.timeline.data.items.length>0&&<LogMinimap target={logScroll} selectedId={timelineSelected} rows={timelineRows.map(({record:row})=>[row.event.event_id,row.event.level==='ERROR'?'is-error':row.event.level==='WARN'?'is-warn':row.event.event_type==='param'?'is-param':row.event.event_type?.includes('run')?'is-run':row.event.event_type?.startsWith('alarm_')?'is-alarm':'is-info',(row.event.ts?.split('T')[1]??'').slice(0,8)])}/>}</div>{!state.timeline.data.items.length&&<p className="result-empty" role="status">조건에 맞는 이벤트 없음</p>}<Pages page={state.timeline.data.page} busy={state.timeline.loading} onPage={cursor=>void model.timeline(state.timelineFilters,cursor)}/></>}</Panel>}
    {state.view==='incidents'&&<Incidents key={`${state.incidentProcessId||'all'}:${refreshRevision}`} processExecutionId={state.incidentProcessId} api={api} jobId={job.job_id} logWarnings={parsingWarnings(summary?.coverage,summary?.job.issues)} onLogDetails={onStatus} hasNormalBaseline={summary?.job.config.baselines.some(item=>item.baseline_id!==null)??null} alarmBins={summary?.alarm_histogram} onClear={()=>model.clearEvidence()} onEvidence={selectPopupEvent} onTimeline={id=>void model.openExecutionTimeline(id)}/>}
    {state.eventId&&popupEvidence&&<EvidencePresentation popup onClose={closePopupEvidence}><TimelineSourceEvidence api={api} eventId={state.eventId} event={state.event} source={state.source} onEvent={selectPopupEvent} retry={()=>void model.selectEvent(state.eventId)}/></EvidencePresentation>}
    {state.eventId&&!popupEvidence&&<EvidencePresentation popup={false} onClose={()=>model.clearEvidence()}><Panel title="원문 근거"><ReadState value={state.event} retry={()=>void model.selectEvent(state.eventId)}/>{event&&<>
      <p className="mono-2">{event.record.event.event_id} · {event.record.event.source_root} · {event.record.event.source_file}:{event.record.event.line_no}</p><p className="actual-message mono-2">{event.record.event.message}</p><p>시각 {show(event.record.event.ts)} · 파싱 {event.record.event.parse_status} · 사유 {show(event.record.event.unparsed_reason)}</p>
      <details><summary>연결 관계 {event.links.length}개</summary>{event.links.map((link,i)=><div key={i}><p>{link.link_type} · {link.certainty} · {link.reason}</p>{[link.from_event_id,link.to_event_id].map(id=><Button variant="link" key={id} onClick={()=>void model.selectEvent(id)}>{id}</Button>)}</div>)}</details>
      <div className="result-filter-row"><label>원문 앞 행<input type="number" min={0} max={15} value={before} onChange={e=>setBefore(e.target.valueAsNumber)}/></label><label>원문 뒤 행<input type="number" min={0} max={15} value={after} onChange={e=>setAfter(e.target.valueAsNumber)}/></label><Button variant="outline" disabled={state.source.loading||![before,after].every(n=>Number.isInteger(n)&&n>=0&&n<=15)} onClick={()=>void model.source(before,after)}>원문 다시 조회</Button></div><ReadState value={state.source} retry={()=>void model.source(before,after)}/>
      {source&&<>{source.state==='appended'&&<p role="status">추가 기록 있음</p>}{source.truncated_before&&<p>앞 문맥 생략됨</p>}<div className="actual-source" role="region" aria-label="실제 원문 행" tabIndex={0}>{source.lines.map(line=><div key={line.line_no} className={line.is_target?'is-target':''}><span>{line.line_no}</span><code>{line.text}</code></div>)}</div>{source.truncated_after&&<p>뒤 문맥 생략됨</p>}</>}
    </>}</Panel></EvidencePresentation>}
  </main></div>
}
// -319: level and near-errors apply at once; the rarely used filters sit behind one '필터' toggle
function TimelineForm({busy,onApply,initialFilters,actions,logTypes,submodules,day}:{day:string;busy:boolean;onApply:(filters:TimelineFilters)=>void;initialFilters:TimelineFilters;actions:ReactNode;logTypes:string[]|null;submodules:string[]|null}){
  const [filters,setFilters]=useState<TimelineFilters>(initialFilters),[error,setError]=useState('')
  const more=(['log_type','submodule','event_type','start','end'] as const).filter(key=>initialFilters[key]!==undefined).length
  const [open,setOpen]=useState(more>0)
  const types:ApiEventType[]=['process_run','process_end','process_result','process_note','step_run','function_run','function_end','subfunction_start','subfunction_end','runtime','param','error','alarm_act','alarm_clr','alarm_rcv','info']
  const apply=(next:TimelineFilters)=>{if(next.start&&next.end&&next.start>=next.end){setError('끝 시각이 더 빠름');return}setError('');onApply(next)}
  const quick=(next:TimelineFilters)=>{setFilters(next);apply(next)}
  return <form className="actual-timeline-filters" onSubmit={e=>{e.preventDefault();apply(filters)}}>
    <div className="result-filter-row actual-timeline-quick"><label>레벨<SherlogSelect value={filters.level||''} disabled={busy} onChange={e=>quick({...filters,level:(e.target.value||undefined) as ApiLevel|undefined})}><option value="">전체</option>{['ERROR','WARN','INFO','DEBUG'].map(s=><option key={s}>{s}</option>)}</SherlogSelect></label><label className="sl-check"><input type="checkbox" disabled={busy} checked={Boolean(filters.near_errors)} onChange={e=>quick({...filters,near_errors:e.target.checked||undefined})}/>오류·알람 주변만</label><Button type="button" variant="outline" size="sm" aria-expanded={open} onClick={()=>setOpen(value=>!value)}><SlidersHorizontal aria-hidden="true"/>필터{more?` ${more}`:''}</Button><div className="actual-timeline-actions">{actions}</div></div>
    {open&&<div className="result-filter-row actual-timeline-more"><label>로그 종류<SherlogSelect value={filters.log_type||''} disabled={logTypes===null} title={logTypes?.length===0?'불러오기 실패':undefined} onChange={e=>setFilters({...filters,log_type:e.target.value||undefined})}><option value="">전체</option>{[...new Set([...(logTypes??[]),...(filters.log_type?[filters.log_type]:[])])].map(s=><option key={s}>{s}</option>)}</SherlogSelect></label><label>서브모듈<SherlogSelect value={filters.submodule||''} disabled={submodules===null} title={submodules?.length===0?'불러오기 실패':undefined} onChange={e=>setFilters({...filters,submodule:e.target.value||undefined})}><option value="">전체</option>{[...new Set([...(submodules??[]),...(filters.submodule?[filters.submodule]:[])])].map(s=><option key={s}>{s}</option>)}</SherlogSelect></label><label>이벤트 종류<SherlogSelect value={filters.event_type||''} onChange={e=>setFilters({...filters,event_type:(e.target.value||undefined) as ApiEventType|undefined})}><option value="">전체</option>{types.map(s=><option key={s}>{s}</option>)}</SherlogSelect></label><DateTimeField label="시작" day={day} value={filters.start} onChange={start=>setFilters(current=>({...current,start}))}/><DateTimeField label="끝" day={day} value={filters.end} onChange={end=>setFilters(current=>({...current,end}))}/><div className="actual-timeline-more-actions"><Button variant="outline" size="sm" type="submit" aria-label="타임라인 필터 적용" disabled={busy}>적용</Button><Button type="button" variant="outline" size="sm" aria-label="타임라인 필터 초기화" disabled={busy} onClick={()=>{setFilters({});setError('');onApply({})}}>초기화</Button></div></div>}
    {error&&<ErrorNotice text={error}/>}
  </form>
}
