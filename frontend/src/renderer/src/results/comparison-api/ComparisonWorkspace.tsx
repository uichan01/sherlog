import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { ApiBaselineCell, ApiModuleCell, ApiJobProgress } from '../../../../shared/api-types.ts'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { SherlogSelect } from '../../components/ui/select'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../../components/ui/dialog'
import { ChartNoAxesCombinedIcon, PlusIcon, RefreshCwIcon, XIcon } from 'lucide-react'
import { ComparisonModel, scope, scopeKey, usable } from './model.ts'
import '../module-comparison/style.css'
import './style.css'

const number=(x:number|null)=>x===null?'계산 불가':x.toLocaleString('ko-KR',{maximumFractionDigits:3})
const seconds=(x:number|null)=>x===null?'계산 불가':`${number(x/1000)}s`
const reasons:Record<string,string>={zero_stddev:'표준편차가 0이에요',missing_item:'관측 항목 없음',unit_mismatch:'단위 불일치',zero_reference:'비교 기준값이 0이에요',reference_unavailable:'첫 그룹에 기준 항목이 없어요'}
const reason=(x:string|null)=>x?reasons[x]??x:''
const day=(value:string)=>/^\d{8}$/.test(value)?`${value.slice(0,4)}-${value.slice(4,6)}-${value.slice(6)}`:value
const clock=(value:string|null)=>value?.split('T')[1]??value??'—'
export function ComparisonWorkspace({api,mode,job,onBack,onHeatmap}:{api:BackendApi;mode:'heatmap'|'comparison';job:ApiJobProgress;onBack:()=>void;onHeatmap?:()=>void}){
 const [model]=useState(()=>new ComparisonModel(api)),s=useSyncExternalStore(model.subscribe,model.snapshot)
 const [cell,setCell]=useState<ApiBaselineCell|ApiModuleCell|null>(null)
 // 모듈 비교는 연 결과를 그룹 추가 창의 첫 분석으로 고른다(그룹은 자동으로 채우지 않음)
 useEffect(()=>{let active=true;void model.jobs().then(()=>{if(active&&model.snapshot().jobs?.items.some(x=>x.job_id===job.job_id))void (mode==='heatmap'?model.job(job.job_id):model.pickJob(job.job_id))});return()=>{active=false;model.dispose()}},[model,job.job_id,mode])
 useEffect(()=>setCell(null),[s.heat,s.modules])
 const b=s.baseline,heat=mode==='heatmap',title=heat?'정상 기준 · 실행별 히트맵':'모듈 비교'
 const page=(p:{previous_cursor:string|null;next_cursor:string|null}|undefined,load:(cursor:string)=>void)=><div className="result-toolbar"><Button variant="outline" disabled={s.busy||!p?.previous_cursor} onClick={()=>load(p!.previous_cursor!)}>이전 페이지</Button><Button variant="outline" disabled={s.busy||!p?.next_cursor} onClick={()=>load(p!.next_cursor!)}>다음 페이지</Button></div>
 const executions=s.executions?.items??[]
 const columns=s.heat?[...new Map(s.heat.cells.map(c=>[JSON.stringify([c.key,c.occurrence]),{key:c.key,occurrence:c.occurrence}])).values()]:[]
 const heatCells=new Map(s.heat?.cells.map(c=>[JSON.stringify([c.execution.job_id,c.execution.execution_id,c.key,c.occurrence]),c]))
 const baselineItems=new Map(b?.items.map(x=>[JSON.stringify([x.key,x.occurrence]),x]))
 const parameterItems=new Map(b?.items.filter(x=>x.kind==='parameter').map(x=>[x.key,x]))
 const groupName=(index:number)=>s.groups[index]?`${s.groups[index].pm} · ${day(s.groups[index].date)}`:`그룹 ${index+1}`
 return <main className="selection-main result-main actual-comparison-main"><div className="result-toolbar"><h1 className="title-1" tabIndex={-1}>{title}</h1><Button variant="outline" onClick={onBack}>실행 결과로</Button></div>
 <p>저장된 분석을 비교해요. 값과 편차는 서버 계산 결과이며, 계산 불가 항목은 사유를 표시해요.</p>
 {s.busy&&<p role="status">서버에서 확인 중이에요…</p>}{s.error&&<div role="alert"><p>{s.error}</p><p>입력을 확인하고 같은 조회·비교 버튼으로 다시 시도해 주세요.</p></div>}
 <Card className="actual-comparison-panel" role="region" aria-label="비교 대상 선택"><div className="result-toolbar"><h2 className="title-3">완료 분석 선택</h2><Button variant="outline" disabled={s.busy} onClick={()=>void model.jobs()}>작업 목록 새로 조회</Button></div>
 <label>분석 작업<SherlogSelect value={s.jobs?.items.some(x=>x.job_id===s.job?.job_id)?s.job?.job_id??'':''} disabled={s.busy} onChange={e=>void model.job(e.target.value)}><option value="">완료한 전체 분석 선택</option>{s.jobs?.items.map(x=><option key={x.job_id} value={x.job_id}>{x.equipment_id} / {x.pm} / {x.target_date} / {x.job_id}</option>)}</SherlogSelect></label>
 {s.jobs&&!s.jobs.items.length&&<p>완료한 전체 분석이 없어요.</p>}{page(s.jobs?.page,c=>void model.jobs(c))}
 {s.job&&<><p className="caption">선택 작업: {s.job.equipment_id} / {s.job.pm} / {s.job.target_date} / {s.job.profile_version}</p><Button variant="outline" disabled={s.busy} onClick={()=>void model.job(s.job!.job_id)}>공정·기준 다시 조회</Button></>}
 {heat&&s.catalog&&<><label>저장된 정상 기준<SherlogSelect disabled={s.busy} value={s.catalog.items.some(x=>x.baseline_id===b?.baseline_id)?b?.baseline_id??'':''} onChange={e=>void model.baseline(e.target.value)}><option value="">기준 선택</option>{s.catalog.items.map(x=><option key={x.baseline_id} value={x.baseline_id}>{x.recipe} / {x.process_type} / v{x.version} / {x.baseline_id}</option>)}</SherlogSelect></label>{!s.catalog.items.length&&<p>같은 모듈·프로파일의 기준이 없어요. 새 분석의 비교 기준 단계에서 먼저 저장해 주세요.</p>}{page(s.catalog.page,c=>void model.baselinePage(c))}</>}
 {s.executions&&<><p>{`비교 공정 ${s.selected.length}/200개 선택`}</p><div className="actual-comparison-scroll"><table className="sl-table"><thead><tr><th>선택</th><th>실행</th><th>Recipe / 공정</th><th>수행 시간 / 상태</th></tr></thead><tbody>{executions.map(x=>{const sc=scope(x),compatible=!!b&&sc?.recipe===b.recipe&&sc?.process_type===b.process_type;return <tr key={x.execution_id}><td><input type="checkbox" aria-label={`비교 공정 ${x.execution_id}`} disabled={s.busy||!compatible} checked={s.selected.some(a=>a.execution_id===x.execution_id)} onChange={()=>model.toggle(x)}/></td><th>{x.execution_id}</th><td>{sc?`${sc.recipe} / ${sc.process_type}`:'범위 미확정'}</td><td>{number(x.duration.value_ms)} ms / {x.pairing_status} / {x.end_status??'End 없음'}</td></tr>})}</tbody></table></div>{!s.executions.items.length&&<p>현재 페이지에 공정이 없어요.</p>}{page(s.executions.page,c=>void model.executionPage(c))}</>}
 <Button disabled={s.busy||!b||!s.selected.length} onClick={()=>void model.heat()}>히트맵 비교</Button>
 </Card>
 {heat&&s.heat&&b&&<Card className="actual-comparison-panel" role="region" aria-label="실제 히트맵"><h2 className="title-3">실행별 기준 편차</h2><p>색상: 낮음 −3σ → 기준 평균 → 높음 +3σ. 각 셀은 값·단위·σ·비교 불가 사유를 함께 표시해요.</p>{s.heat.warnings.map(x=><p key={x} role="note">기준 경고: {x}</p>)}<div className="actual-comparison-scroll"><table className="sl-table actual-api-heatmap"><thead><tr><th>공정 실행</th>{columns.map(x=><th key={JSON.stringify(x)}>{x.key} #{x.occurrence}</th>)}</tr></thead><tbody>{s.selected.map(x=><tr key={x.execution_id}><th>{x.execution_id}</th>{columns.map(col=>{const c=heatCells.get(JSON.stringify([x.job_id,x.execution_id,col.key,col.occurrence])),item=parameterItems.get(col.key)??baselineItems.get(JSON.stringify([col.key,col.occurrence]));return <td key={JSON.stringify(col)}>{c?<button type="button" className={`actual-api-cell ${c.sigma===null?'is-unavailable':c.sigma===0?'':`${c.sigma<0?'is-low':'is-high'} level-${Math.min(3,Math.ceil(Math.abs(c.sigma)))}`}`} aria-pressed={cell===c} onClick={()=>{model.clearSource();setCell(c)}}><strong>{number(c.value)} {item?.unit??''}</strong><span>{c.sigma===null?'σ 계산 불가':`${number(c.sigma)}σ`}</span>{c.reason&&<span>{reason(c.reason)}</span>}</button>:<span>해당 실행에 관측 항목 없음</span>}</td>})}</tr>)}</tbody></table></div>{!s.heat.cells.length&&<p>반환된 비교 셀이 없어요.</p>}</Card>}
 {cell&&<Card className="actual-comparison-panel" role="region" aria-label="비교 선택 상세"><h2 className="title-3">{cell.key} #{cell.occurrence}</h2><p>비교 API는 측정 셀의 원문 이벤트 참조를 제공하지 않아요. 아래는 실행 경계 또는 기준 학습 근거이며, 그룹 평균 전체의 직접 근거로 해석하지 않아요.</p>
 {'execution' in cell?<>{b?.items.filter(x=>x.key===cell.key&&(x.kind==='parameter'||x.occurrence===cell.occurrence)).map(x=><p key={x.key+':'+x.occurrence}>저장된 기준 v{b.version}: 평균 {number(x.mean)} {x.unit} / 표준편차 {number(x.stddev)} / 범위 {number(x.lower)} ~ {number(x.upper)} {x.unit}</p>)}{s.selected.filter(x=>x.job_id===cell.execution.job_id&&x.execution_id===cell.execution.execution_id).map(x=><div key={x.execution_id}><p>대상 실행 경계</p>{[x.start_event_id,x.end_event_id].filter((id):id is string=>!!id).map(id=><Button key={id} variant="outline" disabled={s.busy} onClick={()=>void model.source(x.job_id,id)}>{id} 원문</Button>)}</div>)}<details><summary>기준 학습 원문 근거</summary>{b?.items.filter(x=>x.key===cell.key&&(x.kind==='parameter'||x.occurrence===cell.occurrence)).flatMap(x=>x.sample_refs).map((ref,i)=><Button key={i} variant="link" disabled={s.busy} onClick={()=>void model.source(ref.job_id,ref.event_id)}>{ref.source_file}:{ref.line_no} / {ref.ts??'시각 미기록'}</Button>)}</details></>:<><p>그룹 {cell.group_index+1}: {groupName(cell.group_index)}</p><Button variant="outline" disabled={s.busy} onClick={()=>void model.groupContext(cell.group_index)}>그룹 실행 근거 탐색</Button>{s.context&&<><p>아래는 같은 범위의 완료 실행 경계예요. 선택 Step 평균의 직접 측정 근거 목록은 아니에요.</p>{s.context.items.filter(x=>x.end_status==='SUCCESS').map(x=><div key={x.execution_id}><span>{x.execution_id} </span>{x.start_event_id&&<Button variant="link" disabled={s.busy} onClick={()=>void model.source(x.job_id,x.start_event_id!)}>실행 시작 원문</Button>}</div>)}{page(s.context.page,c=>void model.groupContext(cell.group_index,c))}</>}</>}
 </Card>}
 {s.source&&<Card className="actual-comparison-panel" role="region" aria-label="비교 원문 근거"><h2 className="title-3">{s.source.source_file}</h2><p>파일 상태: {s.source.state}</p><div className="actual-source">{s.source.lines.map(x=><div key={x.line_no} className={x.is_target?'is-target':''}><span>{x.line_no}</span><code>{x.text}</code></div>)}</div></Card>}
 </main>
}
