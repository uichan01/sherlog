import { BackendPatchComparisonScreen } from '../patch-comparison/BackendPatchComparisonScreen'
import { ComparisonWorkspace } from '../comparison-api/ComparisonWorkspace'
import { ModuleComparisonScreen } from '../comparison-api/ModuleComparisonScreen'
import { SherlogSelect } from '../../components/ui/select'
import { Incidents, LogMinimap } from './FollowupScreens'
import { ArrowLeft, SlidersHorizontal } from 'lucide-react'
import { CsvExport } from './CsvExport'
import { ResultTargetSwitcher } from './ResultTargetSwitcher'
import { EvidencePresentation } from './FloatingEvidence'
import { TimelineSourceEvidence } from './TimelineSourceEvidence'
import { useEffect, useRef, useState, useSyncExternalStore, type ReactNode } from 'react'
import type { ApiExecution, ApiExecutionPage, ApiEventType, ApiLevel, ApiPageInfo, ApiJobProgress } from '../../../../shared/api-types.ts'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { ResultNavigationRequest } from '../../components/navigation'
import { SideNavigation } from '../../components/SideNavigation'
import { Button } from '../../components/ui/button'
import { Dialog, DialogTrigger, DialogContent, DialogHeader, DialogTitle, DialogDescription } from '../../components/ui/dialog'
import { Card } from '../../components/ui/card'
import { Badge } from '../../components/ui/badge'
import { Alert, AlertTitle, AlertDescription } from '../../components/ui/alert'
import { SelectableTableRow } from '../../components/ui/selectable-table-row'
import { attribute, duration, executionStatus, BackendResultModel, type ExecutionQuery, type TimelineFilters } from './model.ts'
import '../style.css'
import './style.css'

const show=(value:unknown)=>value===null||value===undefined?'—':String(value)
const viewTitles={list:'공정 분석 결과',detail:'실행 상세',timeline:'공정 타임라인',incidents:'이상 분석'} as const
// -319: time of day; the date only when an event is not on the analysed day (a process can cross midnight)
const logTime=(ts:string|null|undefined,day:string)=>{if(!ts)return '—';const [date,time]=ts.split('T');return time===undefined||date===day?time??date:`${date.slice(5).replace('-','/')} ${time}`}
// -318: the process key (LOT_PJ@time / PJ@time) first, then type·recipe·start
function timelineLabel(load:{data:ApiExecution|null;error:string},id:string,day:string){const row=load.data;if(!row||row.execution_id!==id)return load.error?'공정 정보 조회 실패':'공정 정보 조회 중';const key=row.attributes.process_key;return [key.state==='confirmed'?key.value:null,row.process_type,attribute(row.attributes.recipe),row.start_ts?`${logTime(row.start_ts,day)} 시작`:null].filter(Boolean).join(' · ')}
const executionTone=(row:ApiExecution)=>row.end_status==='ABORTED'||row.end_status==='aborted'?'stopped':row.pairing_status==='paired'?'normal':row.pairing_status==='range_cut'||row.pairing_status==='boundary_only'?'unknown':'warning'
const executionTime=(value:string|null)=>value?value.includes('T')?value.split('T')[1]:value:'—'
const executionDuration=(row:ApiExecution)=>row.duration.value_ms===null?'—':row.duration.value_ms>=1000?`${(row.duration.value_ms/1000).toLocaleString('ko-KR',{maximumFractionDigits:3})}s`:`${row.duration.value_ms.toLocaleString('ko-KR',{maximumFractionDigits:3})}ms`
const executionMetric=(row:ApiExecution,key:'progress'|'candidate_count'|'alarm_count')=>{
  const value=row.metrics[key]
  return typeof value==='number'&&Number.isFinite(value)||typeof value==='string'&&value.trim()?String(value):'—'
}
function Panel({title,children,actions,className='' }:{title:string;children:ReactNode;actions?:ReactNode;className?:string}){return <Card className={`result-panel ${className}`.trim()} role="region" aria-label={title}><div className="result-panel-heading"><h2 tabIndex={-1}>{title}</h2>{actions}</div><div className="actual-result-content">{children}</div></Card>}
function ReadState({value,retry}:{value:{loading:boolean;error:string};retry:()=>void}){return <>{value.loading&&<p role="status">서버에서 조회 중…</p>}{value.error&&<Alert variant="destructive" role="alert"><AlertTitle>실제 결과 조회 실패</AlertTitle><AlertDescription>{value.error}</AlertDescription><Button variant="outline" onClick={retry}>다시 조회</Button></Alert>}</>}
function Pages({page,busy,onPage}:{page:ApiPageInfo;busy:boolean;onPage:(cursor:string)=>void}){return <nav className="result-toolbar" aria-label="서버 결과 페이지">{page.provisional&&<span>진행 중 잠정 목록 · 자동 갱신 안 함</span>}<Button variant="outline" disabled={busy||!page.previous_cursor} onClick={()=>onPage(page.previous_cursor!)}>이전 페이지</Button><Button variant="outline" disabled={busy||!page.next_cursor} onClick={()=>onPage(page.next_cursor!)}>다음 페이지</Button><span className="caption">현재 페이지 항목만 표시 · 전체 건수와 구분</span></nav>}
function Executions({data,busy,pairProcesses=false,onSelect,onTimeline,onPage}:{data:ApiExecutionPage;busy:boolean;pairProcesses?:boolean;onSelect:(id:string)=>void;onTimeline:(id:string)=>void;onPage:(cursor:string)=>void}){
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
  return <><div className="result-table-scroll"><table className="sl-table actual-executions" aria-label="실제 공정 실행 목록"><thead><tr>{['공정 ID','공정','레시피','슬롯','시작','소요','진행','후보','알람','상태','보기'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{displayRows.map(row=>{
    return <tr key={row.execution_id} className={row.process_type==='POST'?'result-post':''}>
      <td className="mono-2 actual-process-key" title={`${attribute(row.attributes.process_key)} · Run PROCESS 줄의 LOT_PJ@시각(POST는 PJ@시각)`}>{attribute(row.attributes.process_key)}</td>
      <td>{show(row.process_type)}</td>
      <td>{attribute(row.attributes.recipe)}</td>
      <td>{attribute(row.attributes.slot)}</td>
      <td className="mono-2">{executionTime(row.start_ts)}</td>
      <td title={`${row.duration.method} · ${row.duration.reason||'저장된 시각 근거'}`}>{executionDuration(row)}</td>
      <td title="서버 집계 없으면 —">{executionMetric(row,'progress')}</td>
      <td title="서버 집계 없으면 —">{executionMetric(row,'candidate_count')}</td>
      <td title="서버 집계 없으면 —">{executionMetric(row,'alarm_count')}</td>
      <td><Badge variant="outline" title={`${show(row.end_status)} · ${row.pairing_status}`} className={`result-status is-${executionTone(row)}`}>{executionStatus(row)}</Badge></td>
      <td><div className="result-row-actions"><Button variant="link" size="sm" disabled={row.execution_type!=='process'} aria-label={`실행 ${row.execution_id} 타임라인`} onClick={event=>{event.stopPropagation();onTimeline(row.execution_id)}}>타임라인</Button><Button variant="link" size="sm" aria-label={`실행 ${row.execution_id} 상세`} onClick={event=>{event.stopPropagation();onSelect(row.execution_id)}}>상세</Button></div></td>
    </tr>
  })}</tbody></table></div>{!data.items.length&&<p className="result-empty" role="status">조건에 맞는 저장 실행 없음 · 빈 목록은 정상이라는 뜻이 아님</p>}<Pages page={data.page} busy={busy} onPage={onPage}/></>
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
    catch{setMessage('복사 실패 · ID를 선택해 직접 복사')}
    finally{setCopying(false)}
  }
  return <Dialog onOpenChange={()=>setMessage('')}><DialogTrigger asChild><Button variant="outline" size="sm">실행 ID 보기</Button></DialogTrigger><DialogContent className="execution-id-dialog"><DialogHeader><DialogTitle>실행 ID</DialogTitle><DialogDescription>이 실행의 내부 식별 ID</DialogDescription></DialogHeader><textarea ref={text} className="execution-id-value" aria-label="실행 ID 값" readOnly value={id} rows={3}/><div className="execution-id-actions"><span role="status">{message}</span><Button variant="outline" size="sm" disabled={copying} onClick={()=>void copy()}>ID 복사</Button></div></DialogContent></Dialog>
}
export function BackendResultWorkspace({api,job,onHome,onSettings,onStatus,onOpenJob,onSectionChange,onShown,navigation}:{navigation?:ResultNavigationRequest;onShown?:(section:'results'|'anomaly'|'comparison'|'patch'|'heatmap')=>void;api:BackendApi;job:ApiJobProgress;onHome:()=>void;onSettings:()=>void;onStatus:()=>void;onPatch?:()=>void;onOpenJob?:(job:ApiJobProgress,section?:'results'|'anomaly')=>void;onSectionChange?:(section:'results'|'anomaly'|'comparison'|'patch'|'heatmap')=>void}){
  const [model]=useState(()=>new BackendResultModel(api,job)),state=useSyncExternalStore(model.subscribe,model.snapshot)
  const [comparisonMode,setComparisonMode]=useState<'heatmap'|'comparison'|'patch'|null>(null)
  const [query,setQuery]=useState<ExecutionQuery>({}),[sortMode,setSortMode]=useState<'priority'|'start'>('start'),[statusFilter,setStatusFilter]=useState<'all'|'stopped'|'warning'|'normal'>('all'),[before,setBefore]=useState(15),[after,setAfter]=useState(15)
  useEffect(()=>{void model.initialize();return model.dispose},[model])
  useEffect(()=>{if(navigation?.section==='comparison'||navigation?.section==='heatmap'||navigation?.section==='patch')setComparisonMode(navigation.section);else if(navigation){setComparisonMode(null)};if(navigation?.section==='anomaly')model.showIncidents();else if(navigation?.section==='results')model.backToList()},[navigation,model])
  useEffect(()=>{document.querySelector<HTMLElement>('.actual-result-main h1')?.focus()},[state.view])
  // -329: the sidebar inside this workspace switches screens locally; the app bar breadcrumb follows what is shown
  const shown=comparisonMode??(state.view==='incidents'?'anomaly':'results')
  useEffect(()=>{onShown?.(shown)},[shown,onShown])
  useEffect(()=>{if(state.eventId&&state.view!=='timeline'){const heading=document.querySelector<HTMLElement>('.actual-result-main [aria-label="실제 이벤트·원문 근거"] h2');heading?.focus();heading?.scrollIntoView({block:'nearest'})}},[state.eventId,state.view])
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
  if(comparisonMode==='patch')return <div className="app-with-navigation"><SideNavigation actual current="patch" onHome={onHome} onSettings={onSettings} onResults={()=>{setComparisonMode(null);model.backToList()}} onAnomaly={()=>{setComparisonMode(null);model.showIncidents()}} onComparison={()=>setComparisonMode('comparison')} onHeatmap={()=>setComparisonMode('heatmap')}/><BackendPatchComparisonScreen api={api} job={job}/></div>
  if(comparisonMode)return <div className="app-with-navigation"><SideNavigation actual onPatch={showPatch} current={comparisonMode} onHome={onHome} onSettings={onSettings} onResults={()=>{setComparisonMode(null);model.backToList()}} onAnomaly={()=>{setComparisonMode(null);model.showIncidents()}} onComparison={()=>setComparisonMode('comparison')} onHeatmap={()=>setComparisonMode('heatmap')}/>{comparisonMode==='comparison'?<ModuleComparisonScreen api={api} job={job}/>:<ComparisonWorkspace key={comparisonMode} api={api} job={job} mode={comparisonMode} onBack={()=>setComparisonMode(null)}/>}</div>
  return <div className="app-with-navigation"><SideNavigation actual onPatch={showPatch} onComparison={()=>setComparisonMode('comparison')} onHeatmap={()=>setComparisonMode('heatmap')} current={state.view==='incidents'?'anomaly':'results'} onAnomaly={showIncidents} onHome={onHome} onSettings={onSettings} onResults={showResults}/><main className="selection-main result-main actual-result-main">
    <header className="actual-result-header"><div>{(state.view==='detail'||state.view==='timeline')&&<Button variant="ghost" size="sm" className="actual-back" aria-label={`돌아가기: ${viewTitles[previousView]}`} onClick={()=>void model.back()}><ArrowLeft aria-hidden="true"/>{viewTitles[previousView]}</Button>}<h1 className="title-1" tabIndex={-1}>{viewTitles[state.view]}</h1></div>{state.view!=='list'&&state.view!=='incidents'&&<div className="result-toolbar"><Button variant="outline" onClick={onStatus}>작업 상태</Button><Button onClick={showIncidents}>이상 분석 열기</Button></div>}</header>
    {onOpenJob&&<ResultTargetSwitcher compact={state.view==='list'||state.view==='incidents'} api={api} job={job} onOpen={next=>onOpenJob(next,state.view==='incidents'?'anomaly':'results')}/>}
    {state.view!=='list'&&state.view!=='incidents'&&<Card className="result-context"><strong>{job.equipment_id} · {job.pm}</strong><span>{job.target_date} · 프로파일 {job.profile_version}</span><span className="caption">작업 {job.job_id}</span></Card>}
    {state.view==='list'&&<>
      <section className="actual-summary" role="region" aria-label="공정 분석 요약"><ReadState value={state.summary} retry={()=>void model.summary()}/>{summary&&<>
        {['failed','cancelled'].includes(summary.job.status)&&<Alert role="note"><AlertTitle>{summary.job.status==='failed'?'실패한 분석':'취소된 분석'}</AlertTitle><AlertDescription>저장된 부분 결과만 있음 · 아래 관측 범위와 작업 문제 기록 확인</AlertDescription></Alert>}{!summary.results_available&&<p role="status">저장된 분석 결과 없음</p>}
        <section className="result-counts actual-wafer-tiles" aria-label="웨이퍼 상태 필터">{([['처리한 웨이퍼',summary.wafer_tiles.total,'all'],['중단',summary.wafer_tiles.interrupted,'stopped'],['주의',summary.wafer_tiles.attention,'warning'],['특이사항 없음',summary.wafer_tiles.clear,'normal']] as const).map(([name,count,tone])=><button type="button" className={`is-${tone}`} aria-pressed={statusFilter===tone} title={`${name} 상태의 공정만 보기`} onClick={()=>setStatusFilter(current=>current===tone&&tone!=='all'?'all':tone)} key={name}><span>{name}</span><strong>{count}<small>장</small></strong></button>)}</section>
        <div className="result-metrics">{[['PROC 공정',summary.process_counts.proc,'이 날 시작한 PROC 공정'],['POST 공정',summary.process_counts.post,'이 날 시작한 POST 공정'],['오류 후보',summary.incident_count,'코드가 찾은 오류 후보 · AI 선별 전'],['읽은 로그 파일',summary.day.file_count,'분석에 쓴 로그 파일']].map(([name,count,hint])=><div key={name} title={String(hint)}><span>{name}</span><strong>{count}</strong></div>)}</div>
        <Card className="result-priority actual-result-priority"><strong>{summary.wafer_tiles.interrupted?`중단 웨이퍼 ${summary.wafer_tiles.interrupted}장`:'중단 웨이퍼 없음'}</strong><span>{summary.wafer_tiles.interrupted?'실행 목록에서 먼저 확인':'저장된 결과 기준'}</span></Card>
        <details className="actual-summary-details"><summary>관측 범위 및 서버 정보</summary><div className="actual-summary-details-content"><div className="actual-summary-details-heading"><span>서버 상태 {summary.job.status} · 판단 불가 {summary.wafer_tiles.unknown}장</span><div className="result-toolbar"><Button variant="outline" size="sm" onClick={onStatus}>작업 상태</Button><Button variant="outline" size="sm" disabled={state.summary.loading} onClick={()=>void model.summary()}>다시 조회</Button></div></div><Card className="actual-observation-summary"><div><span>관측 공정 시각</span><strong>{show(summary.day.first_ts)} ~ {show(summary.day.last_ts)}</strong></div><div><span>관측 Recipe</span><strong>{summary.day.recipes?.join(' · ')||'미관측'}</strong></div><div><span>미분류 파일</span><strong>{summary.day.unknown_files?.join(' · ')||'서버 목록 없음'}</strong></div></Card><h3>출처별 관측 범위</h3>{summary.coverage.map(root=><div key={root.source_root}><strong>{root.source_root} · {root.state}</strong><p>{root.stats?`파싱 ok ${root.stats.ok} / partial ${root.stats.partial} / unparsed ${root.stats.unparsed}`:'파싱 통계 미제공'}</p>{root.issues.map((issue,i)=><p key={i}>{issue.code} · {issue.message}</p>)}</div>)}{summary.job.issues.length>0&&<details><summary>작업 문제 기록 {summary.job.issues.length}개</summary><pre>{JSON.stringify(summary.job.issues,null,2)}</pre></details>}<details><summary>서버 알람 구간 집계 {summary.alarm_histogram.length}개</summary>{summary.alarm_histogram.length?<table className="sl-table"><thead><tr><th>구간 시작</th><th>끝 · 미포함</th><th>관측 ACT</th></tr></thead><tbody>{summary.alarm_histogram.map(bin=><tr key={bin.start}><td>{bin.start}</td><td>{bin.end}</td><td>{bin.count}</td></tr>)}</tbody></table>:<p>반환된 구간 집계 없음</p>}</details></div></details>
      </>}</section>
      <Panel className="actual-list-panel" title="공정 실행 목록" actions={<><form className="result-controls actual-execution-filters" onSubmit={event=>{event.preventDefault();void model.list(query)}}><label>정렬<SherlogSelect aria-label="실행 정렬" value={sortMode} onChange={e=>setSortMode(e.target.value as typeof sortMode)}><option value="start">시작 시각순</option><option value="priority">확인 우선순</option></SherlogSelect></label><label>공정<SherlogSelect aria-label="공정 종류" value={query.process_type||''} onChange={e=>applyExecutionFilter('process_type',e.target.value)}><option value="">PROC + POST</option><option>PROC</option><option>POST</option></SherlogSelect></label><input aria-label="Recipe 필터" value={query.recipe||''} onChange={e=>setQuery({...query,recipe:e.target.value||undefined})} placeholder="레시피 검색"/></form></>}><ReadState value={{...state.executions,loading:false}} retry={()=>void model.list()}/>{state.executions.loading&&<span className="actual-list-loading" role="status">목록 업데이트 중…</span>}{orphanCount>0&&<p className="actual-orphan-note">{showOrphans?`시작 기록 없는 공정 ${orphanCount}건 표시 중`:`시작 기록 없는 공정 ${orphanCount}건 숨김 · 전날 시작해 자정 뒤 끝난 공정이면 전날 분석에 포함`}<Button variant="link" size="sm" onClick={()=>setShowOrphans(value=>!value)}>{showOrphans?'숨기기':'보기'}</Button></p>}{sortedExecutions&&<Executions data={sortedExecutions} busy={state.executions.loading} pairProcesses={!query.process_type} onSelect={id=>void model.selectExecution(id)} onTimeline={id=>void model.openExecutionTimeline(id)} onPage={cursor=>void model.list(state.executionQuery,cursor)}/>}</Panel>
    </>}
    {state.view==='detail'&&<><Panel title="실행 정보" actions={<Badge variant="outline" className={`result-status is-${detail?.end_status==='ABORTED'||detail?.end_status==='aborted'?'stopped':detail?.pairing_status==='paired'?'normal':'warning'}`}>{detail?`${show(detail.end_status)} · ${detail.pairing_status}`:'조회 중'}</Badge>}><ReadState value={state.detail} retry={()=>void model.selectExecution(state.executionId)}/>{detail&&<>
      <div className="actual-detail-heading"><div><p className="caption">{detail.execution_type} · {show(detail.process_type)}</p><h2 className="title-2">{executionTitle(detail)}</h2></div><div className="result-toolbar"><ExecutionIdentity key={detail.execution_id} id={detail.execution_id}/>{detail.parent_execution_id&&<Button variant="outline" onClick={()=>void model.selectExecution(detail.parent_execution_id!)}>부모 실행</Button>}<Button disabled={detail.execution_type!=='process'} onClick={()=>void model.openTimeline()}>타임라인에서 보기</Button></div></div>
      <div className="actual-detail-times"><div><span>시작</span><strong>{show(detail.start_ts)}</strong></div><div><span>종료</span><strong>{show(detail.end_ts)}</strong></div><div><span>소요</span><strong>{duration(detail.duration)}</strong></div></div>
      <dl className="actual-result-facts">{Object.entries(detail.attributes).map(([name,attr])=><div key={name}><dt>{name}</dt><dd>{attribute(attr)}{attr.candidates.map((c,i)=><details key={i}><summary>{c.value} 근거 {c.event_ids.length}개</summary>{c.event_ids.map(id=><Button variant="link" key={id} onClick={()=>void model.selectEvent(id)}>이벤트 {id}</Button>)}</details>)}</dd></div>)}</dl>
      <div className="result-toolbar actual-evidence-actions">{detail.start_event_id&&<Button variant="outline" onClick={()=>void model.selectEvent(detail.start_event_id!)}>시작 이벤트 근거</Button>}{detail.end_event_id&&<Button variant="outline" onClick={()=>void model.selectEvent(detail.end_event_id!)}>종료 이벤트 근거</Button>}</div>
      <p className="caption">타임라인은 공정 단위 · Step·Function은 부모 공정에서 열기</p>
    </>}</Panel>{detail&&<Panel title="직접 하위 실행"><label>하위 계층<SherlogSelect aria-label="하위 실행 계층" value={state.childType} onChange={event=>void model.children(event.target.value as ApiExecution['execution_type'])}>{['step','function','subfunction','process'].map(s=><option key={s}>{s}</option>)}</SherlogSelect></label><ReadState value={state.children} retry={()=>void model.children()}/>{state.children.data&&<Executions data={state.children.data} busy={state.children.loading} onSelect={id=>void model.selectExecution(id)} onTimeline={id=>void model.openExecutionTimeline(id)} onPage={cursor=>void model.children(state.childType,cursor)}/>}</Panel>}</>}
    {state.view==='timeline'&&<Panel title="통합 로그" actions={<><span className="caption">{timelineLabel(state.detail,state.processId,day)}</span><Button variant="outline" onClick={()=>void model.selectExecution(state.processId)}>공정 상세</Button></>}><TimelineForm key={'filters-'+state.processId} initialFilters={state.timelineFilters} busy={state.timeline.loading} onApply={filters=>void model.timeline(filters)} actions={<><Button variant="outline" size="sm" disabled={state.timeline.loading||!state.timeline.data?.previous_error_event_id} onClick={()=>void model.jumpError('previous')}>이전 ERROR</Button><Button variant="outline" size="sm" disabled={state.timeline.loading||!state.timeline.data?.next_error_event_id} onClick={()=>void model.jumpError('next')}>다음 ERROR</Button><CsvExport jobId={job.job_id} processId={state.processId} filters={state.timelineFilters}/></>}/><ReadState value={state.timeline} retry={()=>void model.timeline()}/>{state.timeline.data&&<>{state.timeline.data.untimed_count>0&&<p className="caption">시각 미상 이벤트 {state.timeline.data.untimed_count}개 · 시각 추정 안 함</p>}<div className="actual-log-workspace"><div ref={logScroll} className="result-table-scroll actual-timeline-scroll" role="region" aria-label="통합 로그 표" tabIndex={0}><table className="sl-table actual-timeline"><colgroup><col className="is-time"/><col className="is-level"/><col className="is-kind"/><col className="is-submodule"/><col className="is-event"/><col/><col className="is-file"/></colgroup><thead><tr>{['시각','레벨','로그 종류','서브모듈','이벤트','메시지','파일·행'].map(t=><th key={t}>{t}</th>)}</tr></thead><tbody>{state.timeline.data.items.map(row=><SelectableTableRow key={row.event.event_id} aria-selected={state.eventId===row.event.event_id} disabled={state.timeline.loading} className={row.event.level==='ERROR'?'is-error':row.event.level==='WARN'?'is-warn':''} onSelect={()=>void model.selectEvent(row.event.event_id)}><td className="mono-2" title={row.event.ts??undefined}>{logTime(row.event.ts,day)}</td><td>{show(row.event.level)}</td><td>{row.event.log_type}</td><td>{show(row.event.submodule)}</td><td>{show(row.event.event_type)}</td><td className="mono-2 actual-message"><span title={row.event.message}>{row.event.message}</span></td><td><Button variant="link" size="sm" className="actual-log-source mono-2" title={`원문 보기 · ${row.event.source_file}:${row.event.line_no}`} aria-label={`이벤트 ${row.event.event_id} 근거 보기`} onClick={()=>void model.selectEvent(row.event.event_id)}>{row.event.source_file.split('/').at(-1)}:{row.event.line_no}</Button></td></SelectableTableRow>)}</tbody></table></div>{state.timeline.data.items.length>0&&<LogMinimap target={logScroll} rows={state.timeline.data.items.map(row=>[row.event.event_id,row.event.level==='ERROR'?'is-error':row.event.level==='WARN'?'is-warn':'',(row.event.ts?.split('T')[1]??'').slice(0,8)])}/>}</div>{!state.timeline.data.items.length&&<p className="result-empty" role="status">조건에 맞는 저장 이벤트 없음 · 오류가 없다는 뜻은 아님</p>}<Pages page={state.timeline.data.page} busy={state.timeline.loading} onPage={cursor=>void model.timeline(state.timelineFilters,cursor)}/></>}</Panel>}
    {state.view==='incidents'&&<Incidents api={api} jobId={job.job_id} alarmBins={summary?.alarm_histogram} onClear={()=>model.clearEvidence()} onEvidence={id=>void model.selectEvent(id)} onExecution={id=>void model.selectExecution(id)} onTimeline={id=>void model.openExecutionTimeline(id)}/>}
    {state.eventId&&<EvidencePresentation popup={state.view==='timeline'} onClose={()=>{const selected=document.querySelector<HTMLElement>('.actual-timeline [aria-selected="true"] .actual-log-source');model.clearEvidence();selected?.focus({preventScroll:true})}}><>{state.view==='timeline'?<TimelineSourceEvidence api={api} eventId={state.eventId} event={state.event} source={state.source} onEvent={id=>void model.selectEvent(id)} retry={()=>void model.selectEvent(state.eventId)}/>:<Panel title="실제 이벤트·원문 근거"><ReadState value={state.event} retry={()=>void model.selectEvent(state.eventId)}/>{event&&<>
      <p className="mono-2">{event.record.event.event_id} · {event.record.event.source_root} · {event.record.event.source_file}:{event.record.event.line_no}</p><p className="actual-message mono-2">{event.record.event.message}</p><p>시각 {show(event.record.event.ts)} · 파싱 {event.record.event.parse_status} · 사유 {show(event.record.event.unparsed_reason)}</p>
      <details><summary>연결 관계 {event.links.length}개</summary>{event.links.map((link,i)=><div key={i}><p>{link.link_type} · {link.certainty} · {link.reason}</p>{[link.from_event_id,link.to_event_id].map(id=><Button variant="link" key={id} onClick={()=>void model.selectEvent(id)}>{id}</Button>)}</div>)}</details>
      <div className="result-filter-row"><label>원문 앞 행<input type="number" min={0} max={15} value={before} onChange={e=>setBefore(e.target.valueAsNumber)}/></label><label>원문 뒤 행<input type="number" min={0} max={15} value={after} onChange={e=>setAfter(e.target.valueAsNumber)}/></label><Button variant="outline" disabled={state.source.loading||![before,after].every(n=>Number.isInteger(n)&&n>=0&&n<=15)} onClick={()=>void model.source(before,after)}>원문 다시 조회</Button></div><ReadState value={state.source} retry={()=>void model.source(before,after)}/>
      {source&&<><p>파일 상태: {source.state==='appended'?'추가 기록 있음 · 저장 당시 범위로 제한':'저장 당시와 일치'}</p>{source.truncated_before&&<p>앞 문맥 생략됨</p>}<div className="actual-source" role="region" aria-label="실제 원문 행" tabIndex={0}>{source.lines.map(line=><div key={line.line_no} className={line.is_target?'is-target':''}><span>{line.line_no}</span><code>{line.text}</code></div>)}</div>{source.truncated_after&&<p>뒤 문맥 생략됨</p>}</>}
    </>}</Panel>}</></EvidencePresentation>}
  </main></div>
}
// -319: level and near-errors apply at once; the rarely used filters sit behind one '필터' toggle
function TimelineForm({busy,onApply,initialFilters,actions}:{busy:boolean;onApply:(filters:TimelineFilters)=>void;initialFilters:TimelineFilters;actions:ReactNode}){
  const [filters,setFilters]=useState<TimelineFilters>(initialFilters),[error,setError]=useState('')
  const more=(['log_type','submodule','event_type','start','end'] as const).filter(key=>initialFilters[key]!==undefined).length
  const [open,setOpen]=useState(more>0)
  const types:ApiEventType[]=['process_run','process_end','process_result','process_note','step_run','function_run','function_end','subfunction_start','subfunction_end','runtime','param','error','alarm_act','alarm_clr','alarm_rcv','info']
  const apply=(next:TimelineFilters)=>{if(next.start&&next.end&&next.start>=next.end){setError('끝 시각은 시작 시각보다 뒤여야 함');return}setError('');onApply(next)}
  const quick=(next:TimelineFilters)=>{setFilters(next);apply(next)}
  return <form className="actual-timeline-filters" onSubmit={e=>{e.preventDefault();apply(filters)}}>
    <div className="result-filter-row actual-timeline-quick"><label>레벨<SherlogSelect value={filters.level||''} disabled={busy} onChange={e=>quick({...filters,level:(e.target.value||undefined) as ApiLevel|undefined})}><option value="">전체</option>{['ERROR','WARN','INFO','DEBUG'].map(s=><option key={s}>{s}</option>)}</SherlogSelect></label><label className="sl-check" title="오류·알람 앞뒤 15개 이벤트만"><input type="checkbox" disabled={busy} checked={Boolean(filters.near_errors)} onChange={e=>quick({...filters,near_errors:e.target.checked||undefined})}/>오류·알람 주변만</label><Button type="button" variant="outline" size="sm" aria-expanded={open} onClick={()=>setOpen(value=>!value)}><SlidersHorizontal aria-hidden="true"/>필터{more?` ${more}`:''}</Button><div className="actual-timeline-actions">{actions}</div></div>
    {open&&<div className="result-filter-row actual-timeline-more"><label>로그 종류<input value={filters.log_type||''} onChange={e=>setFilters({...filters,log_type:e.target.value||undefined})} placeholder="예: sequence"/></label><label>서브모듈<input value={filters.submodule||''} onChange={e=>setFilters({...filters,submodule:e.target.value||undefined})}/></label><label>이벤트 종류<SherlogSelect value={filters.event_type||''} onChange={e=>setFilters({...filters,event_type:(e.target.value||undefined) as ApiEventType|undefined})}><option value="">전체</option>{types.map(s=><option key={s}>{s}</option>)}</SherlogSelect></label><label>시작 시각<input type="datetime-local" step="any" value={filters.start||''} onChange={e=>setFilters({...filters,start:e.target.value||undefined})}/></label><label>끝 시각 · 미포함<input type="datetime-local" step="any" value={filters.end||''} onChange={e=>setFilters({...filters,end:e.target.value||undefined})}/></label><Button variant="outline" size="sm" type="submit" aria-label="타임라인 필터 적용" disabled={busy}>적용</Button><Button type="button" variant="ghost" size="sm" aria-label="타임라인 필터 초기화" disabled={busy} onClick={()=>{setFilters({});setError('');onApply({})}}>초기화</Button></div>}
    {error&&<p role="alert">{error}</p>}
  </form>
}
