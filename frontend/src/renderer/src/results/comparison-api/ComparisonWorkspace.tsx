import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { ApiBaselineCell, ApiExecution, ApiJobListItem, ApiJobProgress } from '../../../../shared/api-types.ts'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { SherlogSelect } from '../../components/ui/select'
import { RefreshCwIcon } from 'lucide-react'
import { ComparisonModel } from './model.ts'
import { HeatmapLegend } from './HeatmapLegend'
import { heatmapBackground } from './heatmapPresentation.ts'
import { executionStatus } from '../backend/model.ts'
import { patchSeconds, stepLabel } from '../patch-comparison/presentation.ts'
import '../module-comparison/style.css'
import './style.css'

const number=(x:number|null)=>x===null?'계산 불가':x.toLocaleString('ko-KR',{maximumFractionDigits:3})
const reasons:Record<string,string>={zero_stddev:'표준편차 0',missing_item:'관측 항목 없음',unit_mismatch:'단위 불일치',zero_reference:'비교 기준값 0',reference_unavailable:'첫 그룹에 기준 항목 없음'}
const reason=(x:string|null)=>x?reasons[x]??x:''
const day=(value:string)=>/^\d{8}$/.test(value)?`${value.slice(0,4)}-${value.slice(4,6)}-${value.slice(6)}`:value
const clock=(value:string|null)=>value?.split('T')[1]??value??'—'
// -325: what a user can recognise instead of internal ids (LOT_PJ@time from -318, else the start time)
const processName=(x:ApiExecution)=>x.attributes.process_key?.state==='confirmed'&&x.attributes.process_key.value?x.attributes.process_key.value:`${clock(x.start_ts)} 시작`
const at=(iso:string)=>{const d=new Date(iso);return Number.isNaN(d.getTime())?iso:d.toLocaleString('ko-KR',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false})}
const jobLabel=(x:ApiJobListItem)=>`${day(x.target_date)} · ${x.equipment_id} / ${x.pm} (분석 ${at(x.created_at)})`
const fileLine=(eventId:string)=>eventId.split('/').pop()??eventId
const measured=(value:number|null,unit:string|undefined)=>unit==='ms'?patchSeconds(value):`${number(value)} ${unit??''}`.trim()
// -331: `job` only preselects the analysis; the sidebar opens the heatmap without one (it has its own select)
export function ComparisonWorkspace({api,mode,job}:{api:BackendApi;mode:'heatmap'|'comparison';job?:ApiJobProgress|null;onBack?:()=>void}){
 const [model]=useState(()=>new ComparisonModel(api)),s=useSyncExternalStore(model.subscribe,model.snapshot)
 const [cell,setCell]=useState<ApiBaselineCell|null>(null)
 useEffect(()=>{let active=true;void model.jobs().then(()=>{if(active&&job&&model.snapshot().jobs?.items.some(x=>x.job_id===job.job_id))void model.job(job.job_id)});return()=>{active=false;model.dispose()}},[model,job?.job_id])
 useEffect(()=>setCell(null),[s.heat])
 // -325: a new heatmap result is announced by moving to it
 const heatHeading=useRef<HTMLHeadingElement>(null)
 useEffect(()=>{if(mode==='heatmap'&&s.heat){heatHeading.current?.scrollIntoView({behavior:'smooth',block:'start'});heatHeading.current?.focus({preventScroll:true})}},[mode,s.heat])
 const b=s.baseline,heat=mode==='heatmap',title=heat?'기준 비교 · 실행별 히트맵':'모듈 비교'
 const page=(p:{previous_cursor:string|null;next_cursor:string|null}|undefined,load:(cursor:string)=>void)=>!p?.previous_cursor&&!p?.next_cursor?null:<div className="result-toolbar"><Button variant="outline" disabled={s.busy||!p?.previous_cursor} onClick={()=>load(p!.previous_cursor!)}>이전 페이지</Button><Button variant="outline" disabled={s.busy||!p?.next_cursor} onClick={()=>load(p!.next_cursor!)}>다음 페이지</Button></div>
 const executions=s.executions?.items??[]
 const columns=s.heat?[...new Map(s.heat.cells.map(c=>[JSON.stringify([c.key,c.occurrence]),{key:c.key,occurrence:c.occurrence}])).values()]:[]
 const heatCells=new Map(s.heat?.cells.map(c=>[JSON.stringify([c.execution.job_id,c.execution.execution_id,c.key,c.occurrence]),c]))
 const baselineItems=new Map(b?.items.map(x=>[JSON.stringify([x.key,x.occurrence]),x]))
 const parameterItems=new Map(b?.items.filter(x=>x.kind==='parameter').map(x=>[x.key,x]))
 return <main className="selection-main result-main actual-comparison-main"><div className="result-toolbar"><h1 className="title-1" tabIndex={-1}>{title}</h1></div>
 {s.busy&&<p role="status">확인 중</p>}{s.error&&<div role="alert"><p>{s.error}</p></div>}
 <Card className="actual-comparison-panel" role="region" aria-label="비교 대상 선택">
 <div className="actual-heat-select"><label>분석<SherlogSelect value={s.jobs?.items.some(x=>x.job_id===s.job?.job_id)?s.job?.job_id??'':''} disabled={s.busy} onChange={e=>void model.job(e.target.value)}><option value="">완료한 분석 선택</option>{s.jobs?.items.map(x=><option key={x.job_id} value={x.job_id}>{jobLabel(x)}</option>)}</SherlogSelect></label><Button variant="outline" size="icon" aria-label="분석 목록 다시 조회" title="분석 목록 다시 조회" disabled={s.busy} onClick={()=>void model.jobs()}><RefreshCwIcon size={16}/></Button></div>
 {s.jobs&&!s.jobs.items.length&&<p>완료한 분석 없음</p>}{page(s.jobs?.page,c=>void model.jobs(c))}
 {heat&&s.job&&s.catalog&&<><div className="actual-heat-select"><label>정상 기준<SherlogSelect disabled={s.busy} value={s.catalog.items.some(x=>x.baseline_id===b?.baseline_id)?b?.baseline_id??'':''} onChange={e=>void model.baseline(e.target.value)}><option value="">기준 선택</option>{s.catalog.items.map(x=><option key={x.baseline_id} value={x.baseline_id}>{x.recipe} · {x.process_type} · v{x.version} · 표본 {x.included_samples}개{x.deleted_sample_jobs?` · 학습 표본 분석 ${x.deleted_sample_jobs}개 삭제됨`:''}</option>)}</SherlogSelect></label><Button variant="outline" size="icon" aria-label="정상 기준 다시 조회" title="정상 기준 다시 조회" disabled={s.busy} onClick={()=>void model.job(s.job!.job_id)}><RefreshCwIcon size={16}/></Button></div>{!s.catalog.items.length&&<p>이 모듈·프로파일의 정상 기준 없음 · 새 분석 3단계에서 만들 수 있음</p>}{page(s.catalog.page,c=>void model.baselinePage(c))}</>}
 {b&&s.executions&&<><div className="result-toolbar"><p>{b.recipe} · {b.process_type} 공정 · {s.selected.length}개 선택 · 최대 200개</p><Button variant="outline" size="sm" disabled={s.busy||(!executions.length&&!s.executions.page.next_cursor)} title="모든 페이지의 공정을 선택합니다(최대 200개)" onClick={()=>void model.selectAll()}>전체 선택</Button><Button variant="outline" size="sm" disabled={s.busy||!s.selected.length} onClick={()=>model.clearSelection()}>선택 해제</Button></div><div className="actual-comparison-scroll"><table className="sl-table actual-heat-runs"><thead><tr><th scope="col">선택</th><th scope="col">공정 ID</th><th scope="col">시작</th><th scope="col">소요</th><th scope="col">상태</th></tr></thead><tbody>{executions.map(x=><tr key={x.execution_id}><td><input type="checkbox" aria-label={`${processName(x)} 비교에 넣기`} disabled={s.busy} checked={s.selected.some(a=>a.execution_id===x.execution_id)} onChange={()=>model.toggle(x)}/></td><th scope="row">{processName(x)}</th><td className="numeric">{clock(x.start_ts)}</td><td className="numeric">{patchSeconds(x.duration.value_ms)}</td><td>{executionStatus(x)}</td></tr>)}</tbody></table></div>{!executions.length&&<p>기준과 같은 레시피·공정 없음</p>}{page(s.executions.page,c=>void model.executionPage(c))}</>}
 <Button disabled={s.busy||!b||!s.selected.length} onClick={()=>void model.heat()}>히트맵 비교</Button>
 </Card>
 {heat&&s.heat&&b&&<Card className="actual-comparison-panel" role="region" aria-label="실제 히트맵"><div className="actual-heatmap-heading"><div className="actual-heatmap-heading-copy"><h2 className="title-3" ref={heatHeading} tabIndex={-1}>실행별 기준 편차</h2></div><HeatmapLegend/></div>{s.heat.warnings.map(x=><p key={x} role="note">기준 경고: {x}</p>)}<div className="actual-comparison-scroll"><table className="sl-table actual-api-heatmap"><thead><tr><th scope="col">공정 ID</th>{columns.map(x=><th scope="col" key={JSON.stringify(x)}>{stepLabel(x)}</th>)}</tr></thead><tbody>{s.selected.map(x=><tr key={x.execution_id}><th scope="row">{processName(x)}</th>{columns.map(col=>{const c=heatCells.get(JSON.stringify([x.job_id,x.execution_id,col.key,col.occurrence])),item=parameterItems.get(col.key)??baselineItems.get(JSON.stringify([col.key,col.occurrence]));return <td key={JSON.stringify(col)}>{c?<button type="button" className={`actual-api-cell ${c.sigma===null?'is-unavailable':''}`} style={{background:heatmapBackground(c.sigma)}} aria-pressed={cell===c} onClick={()=>{model.clearSource();setCell(c)}}><strong>{measured(c.value,item?.unit)}</strong><span>{c.sigma===null?'σ 계산 불가':`${number(c.sigma)}σ`}</span>{c.reason&&<span>{reason(c.reason)}</span>}</button>:<span>관측 항목 없음</span>}</td>})}</tr>)}</tbody></table></div>{!s.heat.cells.length&&<p>비교 결과 없음</p>}</Card>}
 {cell&&<Card className="actual-comparison-panel" role="region" aria-label="비교 선택 상세"><h2 className="title-3">{stepLabel(cell)}</h2><p className="caption">측정값의 원문 줄은 없음 · 공정 시작·끝 줄과 기준 학습 근거로 확인</p>
 <>{b?.items.filter(x=>x.key===cell.key&&(x.kind==='parameter'||x.occurrence===cell.occurrence)).map(x=><p key={x.key+':'+x.occurrence}>정상 기준 v{b.version}: 평균 {measured(x.mean,x.unit)} · 표준편차 {measured(x.stddev,x.unit)} · 범위 {measured(x.lower,x.unit)} ~ {measured(x.upper,x.unit)}</p>)}{s.selected.filter(x=>x.job_id===cell.execution.job_id&&x.execution_id===cell.execution.execution_id).map(x=><div key={x.execution_id} className="actual-heat-bounds"><span>{processName(x)} 시작·끝 줄</span>{([['시작',x.start_event_id],['끝',x.end_event_id]] as const).filter(([,id])=>!!id).map(([name,id])=><Button key={name} variant="outline" disabled={s.busy} onClick={()=>void model.source(x.job_id,id!)}>{name} 줄 · {fileLine(id!)}</Button>)}</div>)}<details><summary>기준 학습 원문 근거</summary>{!!b?.deleted_sample_jobs.length&&<p className="caption">학습 표본 분석 {b.deleted_sample_jobs.length}개 삭제됨 · 그 원문 근거 없음</p>}{b?.items.filter(x=>x.key===cell.key&&(x.kind==='parameter'||x.occurrence===cell.occurrence)).flatMap(x=>x.sample_refs).map((ref,i)=><Button key={i} variant="link" disabled={s.busy} onClick={()=>void model.source(ref.job_id,ref.event_id)}>{ref.source_file}:{ref.line_no} · {ref.ts??'—'}</Button>)}</details></>
 </Card>}
 {s.source&&<Card className="actual-comparison-panel" role="region" aria-label="비교 원문 근거"><h2 className="title-3">{s.source.source_file}</h2>{s.source.state==='appended'&&<p className="caption">분석 뒤 파일에 추가 기록 있음 · 분석 당시 범위만 표시</p>}<div className="actual-source">{s.source.lines.map(x=><div key={x.line_no} className={x.is_target?'is-target':''}><span>{x.line_no}</span><code>{x.text}</code></div>)}</div></Card>}
 </main>
}
