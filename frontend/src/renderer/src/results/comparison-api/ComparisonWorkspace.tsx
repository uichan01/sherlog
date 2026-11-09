import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { ApiBaseline, ApiBaselineCell, ApiCitation, ApiExecution, ApiJobListItem, ApiJobProgress, ApiSourceExcerpt } from '../../../../shared/api-types.ts'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { SherlogSelect } from '../../components/ui/select'
import { Plus, RefreshCwIcon } from 'lucide-react'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '../../components/ui/dialog'
import { StandaloneBaselineCreator } from '../../baseline-selection/backend/StandaloneBaselineCreator'
import { ComparisonModel } from './model.ts'
import { HeatmapLegend } from './HeatmapLegend'
import { HeatmapGrid } from './HeatmapGrid'
import { HeatCellDetail } from './HeatCellDetail'
import { heatColumnLabel } from './heatmapPresentation.ts'
import { executionStatus } from '../backend/model.ts'
import { patchSeconds } from '../patch-comparison/presentation.ts'
import '../module-comparison/style.css'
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
const fileLine=(eventId:string)=>eventId.split('/').pop()??eventId
const lineLabel=(eventId:string)=>{const [file,line]=fileLine(eventId).split(/:(?=\d+$)/);return line?`${file} ${line}행`:file}  // -494: 파일 이름 · n행
const measured=(value:number|null,unit:string|undefined)=>unit==='ms'?patchSeconds(value):`${number(value)} ${unit&&unit!=='unknown'?unit:''}`.trim()  // -494: 기록되지 않은 단위(unknown)는 붙이지 않는다
// -331: `job` only preselects the analysis; the sidebar opens the heatmap without one (it has its own select)
export function ComparisonWorkspace({api,mode,job,refreshRequest=0}:{api:BackendApi;mode:'heatmap'|'comparison';job?:ApiJobProgress|null;onBack?:()=>void;refreshRequest?:number}){
 const [model]=useState(()=>new ComparisonModel(api)),s=useSyncExternalStore(model.subscribe,model.snapshot)
 const [pick,setPick]=useState<[number,number]|null>(null)  // -494: 고른 칸(공정 행, 항목 열)
 const [view,setView]=useState('duration')  // -494: 히트맵 항목. 기본은 공정·Step 수행 시간, 센서 파라미터는 하나씩 골라 본다
 const [creatorJob,setCreatorJob]=useState<ApiJobListItem|null>(null),[creating,setCreating]=useState(false),[choosingAnalysis,setChoosingAnalysis]=useState(false),[saved,setSaved]=useState<ApiBaseline|null>(null)
 const creationTrigger=useRef<HTMLButtonElement>(null)
 const refreshSeen=useRef(refreshRequest)
 const openCreator=(target=s.job)=>{if(!target){setChoosingAnalysis(true);return}setCreatorJob(target);setCreating(true)}
 const created=(baseline:ApiBaseline)=>{setSaved(baseline);void model.createdBaseline(baseline)}
 useEffect(()=>{let active=true;void model.jobs().then(()=>{if(active&&job&&model.snapshot().jobs?.items.some(x=>x.job_id===job.job_id))void model.job(job.job_id)});return()=>{active=false;model.dispose()}},[model,job?.job_id])
 useEffect(()=>{setPick(null);setView('duration')},[s.heat])
 useEffect(()=>{if(refreshSeen.current===refreshRequest)return;refreshSeen.current=refreshRequest;void model.jobs()},[model,refreshRequest])
 // -325: a new heatmap result is announced by moving to it
 const heatHeading=useRef<HTMLHeadingElement>(null)
 useEffect(()=>{if(mode==='heatmap'&&s.heat){heatHeading.current?.scrollIntoView({behavior:'smooth',block:'start'});heatHeading.current?.focus({preventScroll:true})}},[mode,s.heat])
 const b=s.baseline,heat=mode==='heatmap',title=heat?'기준 비교 · 실행별 히트맵':'모듈 비교'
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
 // -494: 칸을 고르면 그 칸 값의 원문 줄(event_ids 첫 줄)을 맵 아래 원문 영역에 바로 연다
 // -494: 정상 기준 표본 원문. 표본(공정)마다 그 항목 값을 읽은 줄이 이어져 오므로 같은 분석·파일로 이어진 줄을 표본 하나로 묶는다
 const samplesOf=(x:typeof item)=>(x?.sample_refs??[]).reduce<ApiCitation[][]>((all,ref)=>{const last=all.at(-1);if(last&&last[0].job_id===ref.job_id&&last[0].source_file===ref.source_file)last.push(ref);else all.push([ref]);return all},[])
 const samples=samplesOf(item),[sampleAt,setSampleAt]=useState(0),sample=samples[Math.min(sampleAt,samples.length-1)]
 const pickSample=(group:ApiCitation[]|undefined)=>{if(group)void model.sampleSource(group[0].job_id,group[0].event_id)}
 // -494: 칸을 고르면 그 칸 값의 원문 줄(event_ids 첫 줄)과 같은 항목의 정상 기준 표본 원문을 함께 연다
 const choose=(r:number,i:number)=>{setPick([r,i]);setSampleAt(0);const c=cellAt(r,i),id=c?.event_ids?.[0];if(c&&id)void model.source(c.execution.job_id,id);const col=columns[i];pickSample(samplesOf(col?b?.items.find(x=>x.key===col.key&&(x.kind==='parameter'||x.occurrence===col.occurrence)):undefined)[0])}
 const marked=(line:number)=>!!s.source&&!!cell?.event_ids?.some(id=>id.endsWith(`/${s.source!.source_file}:${line}`))
 const sampleMarked=(line:number)=>!!s.sample&&!!sample?.some(ref=>ref.source_file===s.sample!.source_file&&ref.line_no===line)
 const excerpt=(x:ApiSourceExcerpt,mark:(line:number)=>boolean)=><><p className="heat-source-file mono-2">{x.source_file}{x.state==='appended'&&<span className="caption"> · 분석 뒤 추가 기록 있음, 분석 당시 범위만 표시</span>}</p><div className="actual-source">{x.lines.map(l=><div key={l.line_no} className={l.is_target||mark(l.line_no)?'is-target':''}><span>{l.line_no}</span><code>{l.text}</code></div>)}</div></>
 // -494: 칸에 글자가 없으니 σ 계산 불가 칸의 이유는 맵 위에 모아 보인다(고르기 전에는 숨지 않게)
 const unavailable=s.heat?Object.entries(s.heat.cells.reduce<Record<string,number>>((all,c)=>{if(c.sigma===null&&inView(c.key)){const k=reason(c.reason)||'이유 없음';all[k]=(all[k]??0)+1}return all},{})):[]
 return <main className="selection-main result-main actual-comparison-main"><div className="result-toolbar"><h1 className="title-1" tabIndex={-1}>{title}</h1>{heat&&<Button ref={creationTrigger} className="baseline-create-entry" disabled={s.busy} onClick={()=>openCreator()}><Plus aria-hidden="true"/>정상 기준 만들기</Button>}</div>
 {heat&&saved&&saved.module_id===s.job?.module_id&&saved.profile_version===s.job?.profile_version&&<div className="baseline-created-entry" role="status"><p>정상 기준 v{saved.version}을 저장했습니다.{b?.baseline_id===saved.baseline_id?' 새 기준이 선택됐습니다.':''}</p>{s.error&&<Button variant="outline" disabled={s.busy} onClick={()=>void model.createdBaseline(saved)}>저장한 기준 다시 불러오기</Button>}</div>}
 {s.busy&&<p role="status" className="actual-busy">확인 중</p>}{/* -494: 화면 흐름 밖(오른쪽 아래)에 띄워 칸을 고를 때 내용이 밀리지 않게 */}{s.error&&<div role="alert"><p>{s.error}</p></div>}
 <Card className="actual-comparison-panel" role="region" aria-label="비교 대상 선택">
 <div className="actual-heat-select"><label>분석<SherlogSelect value={s.jobs?.items.some(x=>x.job_id===s.job?.job_id)?s.job?.job_id??'':''} disabled={s.busy} onChange={e=>{setSaved(null);void model.job(e.target.value)}}><option value="">완료한 분석 선택</option>{s.jobs?.items.map(x=><option key={x.job_id} value={x.job_id}>{jobLabel(x)}</option>)}</SherlogSelect></label><Button variant="outline" size="icon" aria-label="분석 목록 다시 조회" title="분석 목록 다시 조회" disabled={s.busy} onClick={()=>void model.jobs()}><RefreshCwIcon size={16}/></Button></div>
 {s.jobs&&!s.jobs.items.length&&<p>완료한 분석 없음</p>}{page(s.jobs?.page,c=>void model.jobs(c))}
 {heat&&s.job&&s.catalog&&<><div className="actual-heat-select"><label>정상 기준<SherlogSelect disabled={s.busy} value={b?.baseline_id??''} onChange={e=>void model.baseline(e.target.value)}><option value="">기준 선택</option>{b&&!s.catalog.items.some(x=>x.baseline_id===b.baseline_id)&&<option value={b.baseline_id}>{b.recipe} · {b.process_type} · v{b.version} · {saved?.baseline_id===b.baseline_id?'방금 만든 기준':'선택한 기준'}</option>}{s.catalog.items.map(x=><option key={x.baseline_id} value={x.baseline_id}>{x.recipe} · {x.process_type} · v{x.version} · 표본 {x.included_samples}개{x.deleted_sample_jobs?` · 학습 표본 분석 ${x.deleted_sample_jobs}개 삭제됨`:''}</option>)}</SherlogSelect></label><Button variant="outline" size="icon" aria-label="정상 기준 다시 조회" title="정상 기준 다시 조회" disabled={s.busy} onClick={()=>void model.job(s.job!.job_id)}><RefreshCwIcon size={16}/></Button></div>{!s.catalog.items.length&&<div className="baseline-empty-entry"><p>이 분석에 사용할 정상 기준이 없습니다.</p><Button variant="outline" disabled={s.busy} onClick={()=>openCreator()}><Plus aria-hidden="true"/>정상 기준 만들기</Button></div>}{page(s.catalog.page,c=>void model.baselinePage(c))}</>}
 {b&&s.executions&&<><div className="result-toolbar"><p>{b.recipe} · {b.process_type} 공정 · {s.selected.length}개 선택 · 최대 200개</p><Button variant="outline" size="sm" disabled={s.busy||(!executions.length&&!s.executions.page.next_cursor)} title="모든 페이지의 공정을 선택합니다(최대 200개)" onClick={()=>void model.selectAll()}>전체 선택</Button><Button variant="outline" size="sm" disabled={s.busy||!s.selected.length} onClick={()=>model.clearSelection()}>선택 해제</Button></div><div className="actual-comparison-scroll"><table className="sl-table actual-heat-runs"><thead><tr><th scope="col">선택</th><th scope="col">공정 ID</th><th scope="col">시작</th><th scope="col">소요</th><th scope="col">상태</th></tr></thead><tbody>{executions.map(x=><tr key={x.execution_id}><td><input type="checkbox" aria-label={`${processName(x)} 비교에 넣기`} disabled={s.busy} checked={s.selected.some(a=>a.execution_id===x.execution_id)} onChange={()=>model.toggle(x)}/></td><th scope="row">{processName(x)}</th><td className="numeric">{clock(x.start_ts)}</td><td className="numeric">{patchSeconds(x.duration.value_ms)}</td><td>{executionStatus(x)}</td></tr>)}</tbody></table></div>{!executions.length&&<p>기준과 같은 레시피·공정 없음</p>}{page(s.executions.page,c=>void model.executionPage(c))}</>}
 <Button disabled={s.busy||!b||!s.selected.length} onClick={()=>void model.heat()}>히트맵 비교</Button>
 </Card>
 {heat&&s.heat&&b&&<Card className="actual-comparison-panel" role="region" aria-label="실제 히트맵"><div className="actual-heatmap-heading"><div className="actual-heatmap-heading-copy"><h2 className="title-3" ref={heatHeading} tabIndex={-1}>실행별 기준 편차</h2><p className="caption">{b.recipe} · {b.process_type} · 정상 기준 v{b.version}</p></div></div>{/* -500: warnings는 항목마다 하나(low_sample_count:KEY#n)라 줄로 찍으면 히트맵 위에 쌓인다. 표본 부족은 고른 칸 상세에 */}{unavailable.length>0&&<p className="caption" role="note">σ 계산 불가 {unavailable.reduce((n,[,k])=>n+k,0)}칸 · {unavailable.map(([k,n])=>`${k} ${n}칸`).join(' · ')}</p>}
 {s.heat.cells.length?<div className="heat-layout"><div className="heat-main"><HeatmapGrid rows={s.selected.map(x=>({id:x.execution_id,label:processName(x)}))} columns={columns.map(x=>({...x,label:heatColumnLabel(x)}))} cellAt={cellAt} describe={(c,i)=>describe(c,columns[i])} selected={pick} onSelect={choose} after={<HeatmapLegend/>}
  before={params.length>0&&<label className="heat-view-select">히트맵 항목<SherlogSelect value={shown} onChange={e=>{model.clearSource();setPick(null);setView(e.target.value)}}>{hasDuration&&<option value="duration">수행 시간 (공정 · Step)</option>}{params.map(k=><option key={k} value={k}>센서 · {k.slice(6).split(':').join(' ')}</option>)}</SherlogSelect></label>}/>
 </div>
 <aside className="heat-detail"><div className="heat-detail-scroll">{cell&&run?<HeatCellDetail process={processName(run)} column={heatColumnLabel(cell)} cell={cell} item={item} version={b.version} format={v=>measured(v,item?.unit)} delta={v=>item?.unit==='ms'?patchSeconds(v,true):`${v>0?'+':''}${number(v)}`} reason={reason} deleted={b.deleted_sample_jobs.length} few={!!item&&s.heat.warnings.includes(`low_sample_count:${item.key}#${item.occurrence}`)}/>:<p className="caption">{pick?'이 칸은 이 공정에서 관측된 값이 없습니다.':'칸을 고르면 그 칸의 값과, 정상 기준과 얼마나 달라 그 색인지가 여기에 나옵니다.'}</p>}</div></aside>
 {/* -498: 원문은 히트맵·상세 아래 전체 폭. 왼쪽 열에 두면 그 높이만큼 늘어난 상세 상자 아래가 빈다 */}{cell&&run&&<section className="heat-source" role="region" aria-label="비교 원문 근거"><div className="heat-source-pane"><div className="heat-source-head"><strong>이 공정</strong><span className="mono-2">{processName(run)}</span>{(cell.event_ids?.length??0)>1&&cell.event_ids.map(id=><button key={id} type="button" className="heat-source-line" aria-pressed={s.source?.event_id===id} onClick={()=>void model.source(cell.execution.job_id,id)}>{lineLabel(id)}</button>)}</div>{!cell.event_ids?.length?<p className="caption">관측된 값이 없어 원문 줄이 없습니다</p>:s.source&&excerpt(s.source,marked)}</div><div className="heat-source-pane"><div className="heat-source-head"><strong>정상 기준 표본</strong>{samples.length?<SherlogSelect aria-label="정상 기준 표본 고르기" value={String(samples.indexOf(sample))} onChange={e=>{const k=Number(e.target.value);setSampleAt(k);pickSample(samples[k])}}>{samples.map((g,k)=><option key={k} value={String(k)}>표본 {k+1}/{samples.length} · {g[0].ts?.slice(5,16).replace('T',' ')??'—'} · {g[0].source_file.split('/').pop()}</option>)}</SherlogSelect>:null}</div>{!samples.length?<p className="caption">{b.deleted_sample_jobs.length?'학습 표본 분석이 삭제돼 표본 원문이 없습니다':'이 항목의 표본 원문이 없습니다'}</p>:s.sample&&excerpt(s.sample,sampleMarked)}</div></section>}</div>:<p>비교 결과 없음</p>}</Card>}
 {!heat&&s.source&&<Card className="actual-comparison-panel" role="region" aria-label="비교 원문 근거"><h2 className="title-3">{s.source.source_file}</h2>{s.source.state==='appended'&&<p className="caption">분석 뒤 파일에 추가 기록 있음 · 분석 당시 범위만 표시</p>}<div className="actual-source">{s.source.lines.map(x=><div key={x.line_no} className={x.is_target?'is-target':''}><span>{x.line_no}</span><code>{x.text}</code></div>)}</div></Card>}
 {heat&&<Dialog open={choosingAnalysis} onOpenChange={setChoosingAnalysis}><DialogContent className="baseline-analysis-picker" onCloseAutoFocus={event=>{event.preventDefault();if(!creating)creationTrigger.current?.focus()}}><DialogTitle>학습할 분석 선택</DialogTitle><DialogDescription>정상 기준을 만들 완료된 분석을 선택해 주세요. 선택한 분석의 설비·모듈과 파싱 프로파일을 사용합니다.</DialogDescription>{s.error&&<p role="alert">{s.error}</p>}<label>학습할 분석<SherlogSelect disabled={s.busy} value="" onChange={e=>{const target=s.jobs?.items.find(x=>x.job_id===e.target.value);if(target){setSaved(null);void model.job(target.job_id);setChoosingAnalysis(false);openCreator(target)}}}><option value="">완료한 분석 선택</option>{s.jobs?.items.map(x=><option key={x.job_id} value={x.job_id}>{jobLabel(x)}</option>)}</SherlogSelect></label>{s.jobs&&!s.jobs.items.length&&<p role="status">학습에 사용할 완료된 분석이 없습니다. 먼저 로그 분석을 완료해 주세요.</p>}<Button variant="outline" disabled={s.busy} onClick={()=>void model.jobs()}>분석 목록 다시 조회</Button>{page(s.jobs?.page,c=>void model.jobs(c))}</DialogContent></Dialog>}
 {heat&&creatorJob&&<StandaloneBaselineCreator key={creatorJob.job_id} api={api} job={creatorJob} open={creating} onOpenChange={setCreating} onSaved={created} returnFocus={creationTrigger}/>}
 </main>
}
