import { useEffect, useId, useRef, useState, useSyncExternalStore } from 'react'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { ApiBaseline, ApiBaselineCell, ApiExecution, ApiJobListItem, ApiJobProgress } from '../../../../shared/api-types.ts'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { SherlogSelect } from '../../components/ui/select'
import { ChevronDownIcon, ChevronUpIcon, Plus, RefreshCwIcon } from 'lucide-react'
import { Dialog, DialogContent, DialogTitle } from '../../components/ui/dialog'
import { StandaloneBaselineCreator } from '../../baseline-selection/backend/StandaloneBaselineCreator'
import { ComparisonModel } from './model.ts'
import { watchDeletedAnalyses } from '../deletedAnalyses.ts'
import { HeatmapLegend } from './HeatmapLegend'
import { HeatmapGrid } from './HeatmapGrid'
import { HeatCellDetail } from './HeatCellDetail'
import { heatColumnLabel, newFindings, newFindingWarning } from './heatmapPresentation.ts'
import { Badge } from '../../components/ui/badge'
import { executionStatus } from '../backend/model.ts'
import { patchSeconds } from '../patch-comparison/presentation.ts'
import '../module-comparison/style.css'
import '../patch-comparison/backend.css'
import './style.css'

const number=(x:number|null)=>x===null?'계산 불가':x.toLocaleString('ko-KR',{maximumFractionDigits:3})
const reasons:Record<string,string>={zero_stddev:'표준편차 0',missing_item:'관측 항목 없음',unit_mismatch:'단위 불일치',zero_reference:'비교 기준값 0',reference_unavailable:'첫 공정에 기준 항목 없음'}
const reason=(x:string|null)=>x?reasons[x]??x:''
const day=(value:string)=>/^\d{8}$/.test(value)?`${value.slice(0,4)}-${value.slice(4,6)}-${value.slice(6)}`:value
const clock=(value:string|null)=>value?.split('T')[1]??value??'—'
// -325: what a user can recognise instead of internal ids (LOT_PJ@time from -318, else the start time)
const processName=(x:ApiExecution)=>x.attributes.process_key?.state==='confirmed'&&x.attributes.process_key.value?x.attributes.process_key.value:`${clock(x.start_ts)} 시작`
const at=(iso:string)=>{const d=new Date(iso);return Number.isNaN(d.getTime())?iso:d.toLocaleString('ko-KR',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false})}
const jobLabel=(x:ApiJobListItem)=>`${day(x.target_date)} · ${x.equipment_id} / ${x.pm} (분석 ${at(x.created_at)})`
const measured=(value:number|null,unit:string|undefined)=>unit==='ms'?patchSeconds(value):`${number(value)} ${unit&&unit!=='unknown'?unit:''}`.trim()  // -494: 기록되지 않은 단위(unknown)는 붙이지 않는다
// -331: `job` only preselects the analysis; the sidebar opens the heatmap without one (it has its own select)
// -541: notify = app toast (JobWatchModel)
export function ComparisonWorkspace({api,mode,job,refreshRequest=0,notify}:{api:BackendApi;mode:'heatmap'|'comparison';job?:ApiJobProgress|null;onBack?:()=>void;refreshRequest?:number;notify?:(text:string)=>void}){
 const [model]=useState(()=>new ComparisonModel(api)),s=useSyncExternalStore(model.subscribe,model.snapshot)
 const [pick,setPick]=useState<[number,number]|null>(null)  // -494: 고른 칸(공정 행, 항목 열)
 const [view,setView]=useState('duration')  // -494: 히트맵 항목. 기본은 공정·Step 수행 시간, 센서 파라미터는 하나씩 골라 본다
 const [creatorJob,setCreatorJob]=useState<ApiJobListItem|null>(null),[creating,setCreating]=useState(false),[choosingAnalysis,setChoosingAnalysis]=useState(false),[saved,setSaved]=useState<ApiBaseline|null>(null)
 const creationTrigger=useRef<HTMLButtonElement>(null)
 const refreshSeen=useRef(refreshRequest)
 useEffect(()=>watchDeletedAnalyses(api,id=>model.removeJob(id)),[api,model])
 const openCreator=(target=s.job)=>{if(!target){setChoosingAnalysis(true);return}setCreatorJob(target);setCreating(true)}
 const created=(baseline:ApiBaseline)=>{setSaved(baseline);notify?.(`정상 기준 v${baseline.version}을 저장했어요`);void model.createdBaseline(baseline)}
 // -541: 패치 비교 '비교 대상'처럼 히트맵을 만들면 설정을 접는다
 const pickerId=useId(),[pickerOpen,setPickerOpen]=useState(true)
 useEffect(()=>{if(!s.heat)setPickerOpen(true)},[s.heat])
 useEffect(()=>{let active=true;void model.jobs().then(()=>{if(active&&job&&model.snapshot().jobs?.items.some(x=>x.job_id===job.job_id))void model.job(job.job_id)});return()=>{active=false;model.dispose()}},[model,job?.job_id])
 useEffect(()=>{setPick(null);setView('duration')},[s.heat])
 useEffect(()=>{if(refreshSeen.current===refreshRequest)return;refreshSeen.current=refreshRequest;void model.jobs()},[model,refreshRequest])
 // -325: a new heatmap result is announced by moving to it
 const heatHeading=useRef<HTMLHeadingElement>(null)
 useEffect(()=>{if(mode==='heatmap'&&s.heat){heatHeading.current?.scrollIntoView({behavior:'smooth',block:'start'});heatHeading.current?.focus({preventScroll:true})}},[mode,s.heat])
 const b=s.baseline,heat=mode==='heatmap',done=heat&&!!s.heat,title=heat?'기준 비교 · 실행별 히트맵':'모듈 비교'
 const page=(p:{previous_cursor:string|null;next_cursor:string|null}|undefined,load:(cursor:string)=>void)=>!p?.previous_cursor&&!p?.next_cursor?null:<div className="result-toolbar"><Button variant="outline" disabled={s.busy||!p?.previous_cursor} onClick={()=>load(p!.previous_cursor!)}>이전 페이지</Button><Button variant="outline" disabled={s.busy||!p?.next_cursor} onClick={()=>load(p!.next_cursor!)}>다음 페이지</Button></div>
 const executions=s.executions?.items??[]
 const allColumns=s.heat?[...new Map(s.heat.cells.map(c=>[JSON.stringify([c.key,c.occurrence]),{key:c.key,occurrence:c.occurrence}])).values()]:[]
 const isParam=(key:string)=>key.startsWith('param:'),params=[...new Set(allColumns.filter(c=>isParam(c.key)).map(c=>c.key))],hasDuration=allColumns.some(c=>!isParam(c.key))
 const shown=view==='duration'?(hasDuration?'duration':params[0]??'duration'):params.includes(view)?view:'duration'
 const inView=(key:string)=>shown==='duration'?!isParam(key):key===shown
 const columns=allColumns.filter(c=>inView(c.key))
 const heatCells=new Map(s.heat?.cells.map(c=>[JSON.stringify([c.execution.job_id,c.execution.execution_id,c.key,c.occurrence]),c]))
 const baselineItems=new Map(b?.items.map(x=>[JSON.stringify([x.key,x.occurrence]),x]))
 const parameterItems=new Map(b?.items.filter(x=>x.kind==='parameter').map(x=>[x.key,x]))
 const itemOf=(col:{key:string;occurrence:number})=>parameterItems.get(col.key)??baselineItems.get(JSON.stringify([col.key,col.occurrence]))
 const cellAt=(r:number,i:number)=>{const x=s.selected[r],col=columns[i];return x&&col?heatCells.get(JSON.stringify([x.job_id,x.execution_id,col.key,col.occurrence])):undefined}
 const describe=(c:ApiBaselineCell,col:{key:string;occurrence:number})=>`${measured(c.value,itemOf(col)?.unit)} · ${c.sigma===null?'σ 계산 불가':`${number(c.sigma)}σ`}${c.reason?` · ${reason(c.reason)}`:''}`
 const cell=pick?cellAt(pick[0],pick[1])??null:null,run=pick?s.selected[pick[0]]:undefined
 const item=cell?b?.items.find(x=>x.key===cell.key&&(x.kind==='parameter'||x.occurrence===cell.occurrence)):undefined
 const choose=(r:number,i:number)=>setPick([r,i])
 // -494: 칸에 글자가 없으니 σ 계산 불가 칸의 이유는 맵 위에 모아 보인다(고르기 전에는 숨지 않게)
 // -545: 히트맵과 같은 응답의 새로 뜬 알람·로그. 원문은 행의 버튼을 누를 때만 읽는다(-537처럼 자동으로 열지 않음)
 const findings=s.heat?newFindings(s.heat):[],warned=s.heat?s.heat.warnings.map(newFindingWarning).filter((x):x is string=>!!x):[]
 const unavailable=s.heat?Object.entries(s.heat.cells.reduce<Record<string,number>>((all,c)=>{if(c.sigma===null&&inView(c.key)){const k=reason(c.reason)||'이유 없음';all[k]=(all[k]??0)+1}return all},{})):[]
 return <main className="selection-main result-main actual-comparison-main"><div className="result-toolbar"><h1 className="title-1" tabIndex={-1}>{title}</h1>{heat&&<Button ref={creationTrigger} className="baseline-create-entry" disabled={s.busy} onClick={()=>openCreator()}><Plus aria-hidden="true"/>정상 기준 만들기</Button>}</div>
 {s.busy&&<p role="status" className="actual-busy">확인 중</p>}{/* -494: 화면 흐름 밖(오른쪽 아래)에 띄워 칸을 고를 때 내용이 밀리지 않게 */}{s.error&&<div role="alert"><p>{s.error}</p>{heat&&saved&&saved.module_id===s.job?.module_id&&saved.profile_version===s.job?.profile_version&&<Button variant="outline" disabled={s.busy} onClick={()=>void model.createdBaseline(saved)}>저장한 기준 다시 불러오기</Button>}</div>}
 <Card className={`actual-comparison-panel backend-patch-picker${done?' is-compact':''}`} role="region" aria-label="비교 대상 선택"><div className="result-toolbar"><h2 className="title-3">비교 대상</h2>{done&&<Button variant="outline" disabled={s.busy} aria-expanded={pickerOpen} aria-controls={`${pickerId}-targets`} onClick={()=>setPickerOpen(open=>!open)}>{pickerOpen?<ChevronUpIcon aria-hidden="true"/>:<ChevronDownIcon aria-hidden="true"/>}{pickerOpen?'접기':'비교 대상 수정'}</Button>}</div>
 {done&&!pickerOpen&&b&&<dl className="backend-patch-compact-summary" aria-label="선택한 비교 대상 요약"><div><dt>분석</dt><dd>{s.job&&jobLabel(s.job)}</dd></div><div><dt>정상 기준</dt><dd>{b.recipe} · {b.process_type} · v{b.version}</dd></div><div><dt>공정</dt><dd>{s.selected.length}개</dd></div></dl>}
 <div id={`${pickerId}-targets`} className="actual-comparison-picker-content" hidden={done&&!pickerOpen}>
 <div className="actual-heat-select"><label>분석<SherlogSelect value={s.jobs?.items.some(x=>x.job_id===s.job?.job_id)?s.job?.job_id??'':''} disabled={s.busy} onChange={e=>{setSaved(null);void model.job(e.target.value)}}><option value="">완료한 분석 선택</option>{s.jobs?.items.map(x=><option key={x.job_id} value={x.job_id}>{jobLabel(x)}</option>)}</SherlogSelect></label><Button variant="outline" size="icon" aria-label="분석 목록 다시 조회"disabled={s.busy} onClick={()=>void model.jobs()}><RefreshCwIcon size={16}/></Button></div>
 {s.jobs&&!s.jobs.items.length&&<p>완료한 분석 없음</p>}{page(s.jobs?.page,c=>void model.jobs(c))}
 {heat&&s.job&&s.catalog&&<><div className="actual-heat-select"><label>정상 기준<SherlogSelect disabled={s.busy} value={b?.baseline_id??''} onChange={e=>void model.baseline(e.target.value)}><option value="">기준 선택</option>{b&&!s.catalog.items.some(x=>x.baseline_id===b.baseline_id)&&<option value={b.baseline_id}>{b.recipe} · {b.process_type} · v{b.version} · {saved?.baseline_id===b.baseline_id?'방금 만든 기준':'선택한 기준'}</option>}{s.catalog.items.map(x=><option key={x.baseline_id} value={x.baseline_id}>{x.recipe} · {x.process_type} · v{x.version} · 표본 {x.included_samples}개{x.deleted_sample_jobs?` · 표본 ${x.deleted_sample_jobs}개 삭제`:''}</option>)}</SherlogSelect></label><Button variant="outline" size="icon" aria-label="정상 기준 다시 조회"disabled={s.busy} onClick={()=>void model.job(s.job!.job_id)}><RefreshCwIcon size={16}/></Button></div>{!s.catalog.items.length&&<div className="baseline-empty-entry"><p>정상 기준 없음</p><Button variant="outline" disabled={s.busy} onClick={()=>openCreator()}><Plus aria-hidden="true"/>정상 기준 만들기</Button></div>}{page(s.catalog.page,c=>void model.baselinePage(c))}</>}
 {b&&s.executions&&<><div className="result-toolbar"><p>{b.recipe} · {b.process_type} 공정 · {s.selected.length}개 선택</p><Button variant="outline" size="sm" disabled={s.busy||(!executions.length&&!s.executions.page.next_cursor)} onClick={()=>void model.selectAll()}>전체 선택</Button><Button variant="outline" size="sm" disabled={s.busy||!s.selected.length} onClick={()=>model.clearSelection()}>선택 해제</Button></div><div className="actual-comparison-scroll"><table className="sl-table actual-heat-runs"><thead><tr><th scope="col">선택</th><th scope="col">공정 ID</th><th scope="col">시작</th><th scope="col">소요</th><th scope="col">상태</th></tr></thead><tbody>{executions.map(x=><tr key={x.execution_id}><td><input type="checkbox" aria-label={`${processName(x)} 비교에 넣기`} disabled={s.busy} checked={s.selected.some(a=>a.execution_id===x.execution_id)} onChange={()=>model.toggle(x)}/></td><th scope="row">{processName(x)}</th><td className="numeric">{clock(x.start_ts)}</td><td className="numeric">{patchSeconds(x.duration.value_ms)}</td><td>{executionStatus(x)}</td></tr>)}</tbody></table></div>{!executions.length&&<p>기준과 같은 레시피·공정 없음</p>}{page(s.executions.page,c=>void model.executionPage(c))}</>}
 <Button disabled={s.busy||!b||!s.selected.length} onClick={async()=>{await model.heat();if(model.snapshot().heat)setPickerOpen(false)}}>히트맵 비교</Button>
 </div></Card>
 {heat&&s.heat&&b&&<Card className="actual-comparison-panel" role="region" aria-label="실제 히트맵"><div className="actual-heatmap-heading"><div className="actual-heatmap-heading-copy"><h2 className="title-3" ref={heatHeading} tabIndex={-1}>실행별 기준 편차</h2><p className="caption">{b.recipe} · {b.process_type} · 정상 기준 v{b.version}</p></div></div>{/* -500: warnings는 항목마다 하나(low_sample_count:KEY#n)라 줄로 찍으면 히트맵 위에 쌓인다. 표본 부족은 고른 칸 상세에 */}{unavailable.length>0&&<p className="caption" role="note">σ 계산 불가 {unavailable.reduce((n,[,k])=>n+k,0)}칸 · {unavailable.map(([k,n])=>`${k} ${n}칸`).join(' · ')}</p>}
 {s.heat.cells.length?<div className="heat-layout"><div className="heat-main"><HeatmapGrid rows={s.selected.map(x=>({id:x.execution_id,label:processName(x)}))} columns={columns.map(x=>({...x,label:heatColumnLabel(x)}))} cellAt={cellAt} describe={(c,i)=>describe(c,columns[i])} selected={pick} onSelect={choose} after={<HeatmapLegend/>}
  before={params.length>0&&<label className="heat-view-select">히트맵 항목<SherlogSelect value={shown} onChange={e=>{model.clearSource();setPick(null);setView(e.target.value)}}>{hasDuration&&<option value="duration">수행 시간 (공정 · Step)</option>}{params.map(k=><option key={k} value={k}>센서 · {k.slice(6).split(':').join(' ')}</option>)}</SherlogSelect></label>}/>
 </div>
 <aside className="heat-detail"><div className="heat-detail-scroll">{cell&&run?<HeatCellDetail process={processName(run)} column={heatColumnLabel(cell)} cell={cell} item={item} version={b.version} format={v=>measured(v,item?.unit)} delta={v=>item?.unit==='ms'?patchSeconds(v,true):`${v>0?'+':''}${number(v)}`} reason={reason} deleted={b.deleted_sample_jobs.length} few={!!item&&s.heat.warnings.includes(`low_sample_count:${item.key}#${item.occurrence}`)}/>:pick?<p className="caption">관측값 없음</p>:null}</div></aside>
 </div>:<p>비교 결과 없음</p>}</Card>}
 {heat&&s.heat&&b&&<Card className="actual-comparison-panel heat-new-findings" role="region" aria-label="정상 기준에 없던 알람·로그"><div className="actual-heatmap-heading-copy"><h2 className="title-3">정상 기준에 없던 알람·로그</h2><p className="caption">정상 기준 표본 공정 {s.heat.baseline_processes??0}개에서는 한 번도 없었고, 고른 공정 {s.selected.length}개 안에서 나온 것</p></div>
  {warned.length>0&&<p className="caption" role="note">{warned.join(' · ')}</p>}
  {findings.length?<ul className="backend-patch-change-list">{findings.map(x=>{const open=s.source?.job_id===x.job_id&&s.source.event_id===x.event_id;return <li key={`${x.kind}:${x.context}:${x.title}`} className="backend-patch-change-item"><div className="backend-patch-change-heading"><strong>{x.title}</strong><Badge variant="outline" className="is-added">{x.kind}</Badge></div><p className="backend-patch-change-context">{x.context} · {x.count.toLocaleString('ko-KR')}회 · 공정 {x.processes}/{s.selected.length}개</p><Button variant="outline" size="sm" aria-expanded={open} onClick={()=>open?model.clearSource():void model.source(x.job_id,x.event_id)}>{open?'원문 닫기':'원문 보기'}</Button>{open&&<div className="actual-source">{s.source!.lines.map(l=><div key={l.line_no} className={l.is_target?'is-target':''}><span>{l.line_no}</span><code>{l.text}</code></div>)}</div>}</li>})}</ul>:<p>{s.heat.baseline_processes?'정상 기준에 없던 알람·로그 없음':'비교할 정상 기준 표본 없음'}</p>}
 </Card>}
 {!heat&&s.source&&<Card className="actual-comparison-panel" role="region" aria-label="비교 원문 근거"><h2 className="title-3">{s.source.source_file}</h2><div className="actual-source">{s.source.lines.map(x=><div key={x.line_no} className={x.is_target?'is-target':''}><span>{x.line_no}</span><code>{x.text}</code></div>)}</div></Card>}
 {heat&&<Dialog open={choosingAnalysis} onOpenChange={setChoosingAnalysis}><DialogContent className="baseline-analysis-picker" aria-describedby={undefined} onCloseAutoFocus={event=>{event.preventDefault();if(!creating)creationTrigger.current?.focus()}}><DialogTitle>학습할 분석 선택</DialogTitle>{s.error&&<p role="alert">{s.error}</p>}<label>학습할 분석<SherlogSelect disabled={s.busy} value="" onChange={e=>{const target=s.jobs?.items.find(x=>x.job_id===e.target.value);if(target){setSaved(null);void model.job(target.job_id);setChoosingAnalysis(false);openCreator(target)}}}><option value="">완료한 분석 선택</option>{s.jobs?.items.map(x=><option key={x.job_id} value={x.job_id}>{jobLabel(x)}</option>)}</SherlogSelect></label>{s.jobs&&!s.jobs.items.length&&<p role="status">완료한 분석 없음</p>}<Button variant="outline" disabled={s.busy} onClick={()=>void model.jobs()}>분석 목록 다시 조회</Button>{page(s.jobs?.page,c=>void model.jobs(c))}</DialogContent></Dialog>}
 {heat&&creatorJob&&<StandaloneBaselineCreator key={creatorJob.job_id} api={api} job={creatorJob} open={creating} onOpenChange={setCreating} onSaved={created} returnFocus={creationTrigger}/>}
 </main>
}
