import { Fragment, useEffect, useMemo, useState, useSyncExternalStore } from 'react'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { ApiJobProgress, ApiModuleCell } from '../../../../shared/api-types.ts'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { SherlogSelect } from '../../components/ui/select'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../../components/ui/dialog'
import { PlusIcon, RefreshCwIcon, XIcon } from 'lucide-react'
import { attribute } from '../backend/model.ts'
import { patchPercent, patchSeconds, stepLabel } from '../patch-comparison/presentation.ts'
import { moduleComparisonModel, scopeKey, usable } from './model.ts'
import '../module-comparison/style.css'
import './style.css'

const reasons:Record<string,string>={zero_stddev:'표준편차 0',missing_item:'관측 항목 없음',unit_mismatch:'단위 불일치',zero_reference:'비교 기준값 0',reference_unavailable:'첫 그룹에 기준 항목 없음'}
const reason=(x:string|null)=>x?reasons[x]??x:''
const bands:Record<string,string>={red:'큰 차이',orange:'주의',none:'차이 작음'}
const day=(value:string)=>/^\d{8}$/.test(value)?`${value.slice(0,4)}-${value.slice(4,6)}-${value.slice(6)}`:value
const clock=(value:string|null)=>value?.split('T')[1]??value??'—'
// 마지막으로 비교를 요청한 그룹 구성. 다른 메뉴에 다녀와도 같은 그룹이면 다시 요청하지 않고, 실패해도 같은 구성으로 되풀이하지 않는다
let requested=''

// -324: 모듈 비교는 분석 결과를 먼저 고르지 않아도 사이드바에서 바로 연다. 결과 화면에서 열면 그 분석을 그룹 추가 창의 첫 분석으로 고른다
export function ModuleComparisonScreen({api,job=null}:{api:BackendApi;job?:ApiJobProgress|null}){
 const [model]=useState(()=>moduleComparisonModel(api)),s=useSyncExternalStore(model.subscribe,model.snapshot)
 const [cell,setCell]=useState<ApiModuleCell|null>(null)
 const [pickerOpen,setPickerOpen]=useState(false),[display,setDisplay]=useState<'percent'|'seconds'>('percent')
 const jobId=job?.job_id
 useEffect(()=>{const preselect=()=>{const now=model.snapshot();if(jobId&&!now.groups.length&&!now.pick.job&&now.jobs?.items.some(x=>x.job_id===jobId))void model.pickJob(jobId)};if(model.snapshot().jobs)preselect();else void model.refreshJobs().then(preselect)},[model,jobId])
 // 모델이 앱 동안 남으므로 그룹 추가 창을 열 때마다 새로 끝난 분석까지 목록을 다시 읽는다(비교 결과는 그대로)
 const openPicker=()=>{setPickerOpen(true);void model.refreshJobs()}
 useEffect(()=>setCell(null),[s.modules])
 const requestKey=JSON.stringify([s.reference,...s.groups.map(group=>[group.job_id,group.recipe,group.process_type,group.profile,group.executions])])
 useEffect(()=>{if(s.groups.length<2){requested='';return}if(s.busy||requested===requestKey)return;requested=requestKey;void model.modules()},[requestKey,model,s.busy,s.groups.length])
 const moduleCells=new Map(s.modules?.cells.map(c=>[JSON.stringify([c.group_index,c.key,c.occurrence]),c]))
 const moduleRows=s.modules?[...new Map(s.modules.cells.map(c=>[JSON.stringify([c.key,c.occurrence]),{key:c.key,occurrence:c.occurrence}])).values()]:[]
 // 차이가 0인 칸(첫 그룹 기준이면 첫 그룹 전체)은 '차이가 큰 단계'에서 뺀다
 const ranked=useMemo(()=>s.modules?s.modules.cells.filter(c=>c.delta_percent!==null&&c.delta_percent!==0).sort((a,b)=>Math.abs(b.delta_percent??0)-Math.abs(a.delta_percent??0)).slice(0,4):[],[s.modules])
 const active=cell??ranked[0]??s.modules?.cells[0]??null
 const activeCells=active?s.modules?.cells.filter(c=>c.key===active.key&&c.occurrence===active.occurrence)??[]:[]
 const activeMax=Math.max(1,...activeCells.map(c=>c.mean_ms??0))
 const groupName=(index:number)=>s.groups[index]?`${s.groups[index].pm} · ${day(s.groups[index].date)}`:`그룹 ${index+1}`
 const delta=(c:ApiModuleCell)=>(display==='percent'?c.delta_percent:c.delta_ms)===null?reason(c.reason)||'—':display==='percent'?patchPercent(c.delta_percent):patchSeconds(c.delta_ms,true)
 const choose=(c:ApiModuleCell)=>{model.clearSource();setCell(c)}
 // 그룹 추가 창: 첫 그룹과 같은 날짜의 분석을 앞에(다른 PM 비교가 기본), 레시피·공정은 첫 그룹으로 고정
 const firstDate=s.groups[0]?.date,pick=s.pick
 const pickJobs=[...(s.jobs?.items??[])].sort((a,b)=>Number(b.target_date===firstDate)-Number(a.target_date===firstDate))
 const pickScopes=s.groups[0]?[scopeKey(s.groups[0])]:[...new Set((pick.runs??[]).map(x=>scopeKey(usable(x))).filter(Boolean))].sort()
 const pickRows=(pick.runs??[]).filter(x=>scopeKey(usable(x))===pick.scope)
 return <main className="selection-main result-main actual-comparison-main actual-module-comparison">
  <div className="actual-module-heading"><h1 className="title-1" tabIndex={-1}>모듈 비교</h1></div>
  <Card className="actual-module-summary" role="note"><div className="actual-module-summary-title"><strong>고른 공정의 Step 평균</strong><span>{s.groups[0]?`${s.groups[0].recipe} · ${s.groups[0].process_type} · ${s.groups[0].profile}`:'레시피·공정은 첫 그룹 기준'}</span></div><span className="caption">시작·끝이 기록된 정상 종료 공정만 · 여러 개면 평균 · 파라미터 비교 제외</span></Card>
  {s.busy&&<p role="status" className="actual-module-status">조회 중</p>}{s.error&&<div className="actual-module-error" role="alert"><p>{s.error}</p>{s.groups.length>=2&&!s.modules&&!s.busy&&<Button variant="outline" size="sm" onClick={()=>{requested=requestKey;void model.modules()}}>다시 비교</Button>}</div>}
  <Card className="result-panel comparison-groups actual-module-groups"><h2 className="title-3">비교 그룹</h2><p className="caption">PM · 날짜 · 고른 공정 수 · 그룹 2~6개</p><div className="comparison-group-list">{s.groups.map((group,index)=><div key={`${group.job_id}-${group.recipe}-${group.process_type}`} className="comparison-group"><strong>{groupName(index)}</strong><span>{group.recipe} · {group.process_type} · 공정 {group.executions.length}개</span><span className="caption">{s.modules?`평균에 쓴 공정 ${s.modules.groups[index]?.used_count??0}개`:'비교 전'}{index===0?' · 첫 그룹':''}</span><Button variant="ghost" size="icon" disabled={s.busy} aria-label={`${groupName(index)} 그룹 제거`} onClick={()=>model.removeGroup(index)}><XIcon size={15}/></Button></div>)}<Button variant="ghost" className="actual-module-add" disabled={s.busy||s.groups.length>=6} onClick={openPicker}><PlusIcon size={16}/>그룹 추가 {s.groups.length}/6</Button></div>{s.groups.length<2&&<p className="caption" role="status">그룹 2개 이상 필요</p>}</Card>
  <div className="comparison-options actual-module-options"><label>비교 기준<SherlogSelect value={s.reference} disabled={s.busy} onChange={e=>model.reference(e.target.value as 'median'|'first')}><option value="first">첫 그룹 평균</option><option value="median">그룹 평균의 중앙값</option></SherlogSelect></label><label>차이 표시<SherlogSelect value={display} onChange={e=>setDisplay(e.target.value as 'percent'|'seconds')}><option value="percent">차이 %</option><option value="seconds">차이 초</option></SherlogSelect></label><span className="caption">차이 5~10% 주황 · 10% 이상 빨강</span></div>
  {s.modules&&<div className="comparison-workspace actual-module-workspace"><Card className="result-panel actual-module-table-panel"><div className="result-panel-heading"><h2 className="title-3">단계별 수행 시간</h2><span className="caption">그룹마다 고른 공정의 평균</span></div><div className="result-table-scroll"><table className="sl-table comparison-table actual-module-table" aria-label="실제 모듈별 단계 평균 비교"><thead><tr><th scope="col" rowSpan={2}>단계</th><th scope="col" rowSpan={2}>기준</th>{s.groups.map((_,i)=><th key={i} scope="colgroup" colSpan={2}>{groupName(i)}</th>)}</tr><tr>{s.groups.map((_,i)=><Fragment key={i}><th scope="col">평균</th><th scope="col">{display==='percent'?'차이 %':'차이'}</th></Fragment>)}</tr></thead>
   <tbody>{moduleRows.map(row=>{const rowCells=s.groups.map((_,i)=>moduleCells.get(JSON.stringify([i,row.key,row.occurrence])));return <tr key={JSON.stringify(row)}><th scope="row">{stepLabel(row)}</th><td>{patchSeconds(rowCells.find(Boolean)?.reference_ms??null)}</td>{rowCells.map((c,i)=><Fragment key={i}><td>{c?<button type="button" className={`comparison-cell is-${c.band}${active===c?' is-selected':''}`} aria-pressed={active===c} aria-label={`${groupName(i)} ${stepLabel(row)} 평균 ${patchSeconds(c.mean_ms)}`} onClick={()=>choose(c)}>{patchSeconds(c.mean_ms)}</button>:'—'}</td><td className={c?`actual-module-delta is-${c.band}`:undefined} title={c?.reason?reason(c.reason):undefined}>{c?delta(c):'—'}</td></Fragment>)}</tr>})}</tbody></table>{!moduleRows.length&&<p className="result-empty">대응하는 Step 없음</p>}</div></Card>
    <Card className="result-panel comparison-detail actual-module-detail" role="region" aria-label="선택 비교 상세"><h2 className="title-3">차이가 큰 단계</h2><span className="caption">차이 큰 순 4개</span><div className="comparison-top">{ranked.map(c=><button key={`${c.group_index}-${c.key}-${c.occurrence}`} className={`is-${c.band}`} onClick={()=>choose(c)}><strong>{delta(c)}</strong><span>{groupName(c.group_index)} · {stepLabel(c)}</span></button>)}{!ranked.length&&<p>계산 가능한 차이 없음</p>}</div>{active&&<><h3>{stepLabel(active)}</h3><div className="comparison-bars" role="img" aria-label={`${stepLabel(active)} 그룹별 평균 수행 시간`}>{activeCells.map(c=><div key={c.group_index}><span>{groupName(c.group_index)}</span><div><i className={active.group_index===c.group_index?'is-selected':''} style={{width:`${Math.min(100,Math.max(0,(c.mean_ms??0)/activeMax*100))}%`}}/></div><strong>{patchSeconds(c.mean_ms)}</strong></div>)}</div><div className="comparison-selected"><strong>선택한 칸 · {groupName(active.group_index)}</strong><span>{s.modules.recipe} · {s.modules.process_type}</span><span>{s.reference==='median'?'그룹 평균의 중앙값':'첫 그룹 평균'} {patchSeconds(active.reference_ms)}</span><span>평균 {patchSeconds(active.mean_ms)} · 유효 {active.sample_count}회 · {bands[active.band]??'비교 불가'}</span>{active.reason&&<span>{reason(active.reason)}</span>}</div></>}</Card></div>}
  <Dialog open={pickerOpen} onOpenChange={setPickerOpen}><DialogContent className="actual-module-picker"><DialogHeader><DialogTitle>비교 그룹 추가</DialogTitle><DialogDescription>분석 → 레시피·공정 → 공정 선택</DialogDescription></DialogHeader>
   <div className="actual-module-picker-toolbar"><label>완료 분석<span className="actual-module-select-row"><SherlogSelect value={pick.job?.job_id??''} disabled={s.busy} onChange={e=>void model.pickJob(e.target.value)}><option value="">분석 선택</option>{pickJobs.map(x=><option key={x.job_id} value={x.job_id}>{day(x.target_date)} · {x.equipment_id} / {x.pm}</option>)}</SherlogSelect><Button variant="outline" size="icon" aria-label="완료 분석 목록 새로 조회" title="완료 분석 목록 새로 조회" disabled={s.busy} onClick={()=>void model.refreshJobs()}><RefreshCwIcon size={16}/></Button></span></label><label>레시피 · 공정<SherlogSelect value={pick.scope} disabled={s.busy||!!s.groups.length||!pickScopes.length} onChange={e=>model.pickScope(e.target.value)}><option value="">레시피·공정 선택</option>{pickScopes.map(x=><option key={x} value={x}>{x}</option>)}</SherlogSelect></label></div>
   {pick.job&&!pick.runs&&<p role="status">공정 목록 읽는 중</p>}
   {pick.runs&&pick.scope&&!pickRows.length&&<p>{pick.scope} 완료 공정 없음</p>}
   {pickRows.length>0&&<div className="actual-module-picker-list" role="group" aria-label="그룹에 넣을 공정"><div className="result-toolbar"><span>공정 {pick.ids.length}/{pickRows.length}개 선택</span><Button variant="outline" size="sm" disabled={s.busy} onClick={()=>model.pickAll()}>{pick.ids.length===pickRows.length?'모두 해제':'모두 선택'}</Button></div><table className="sl-table actual-module-picker-table"><thead><tr>{['선택','공정 ID','시작','소요'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{pickRows.map(x=><tr key={x.execution_id}><td><input type="checkbox" aria-label={`${clock(x.start_ts)} 공정 선택`} checked={pick.ids.includes(x.execution_id)} disabled={s.busy} onChange={()=>model.pickToggle(x.execution_id)}/></td><td>{attribute(x.attributes.process_key)}</td><td>{clock(x.start_ts)}</td><td>{patchSeconds(x.duration.value_ms)}</td></tr>)}</tbody></table></div>}
   <DialogFooter><Button variant="outline" onClick={()=>setPickerOpen(false)}>닫기</Button><Button disabled={s.busy||!pick.ids.length||s.groups.length>=6} onClick={()=>{model.addGroup();if(!model.snapshot().error)setPickerOpen(false)}}>그룹 추가 (공정 {pick.ids.length}개)</Button></DialogFooter></DialogContent></Dialog>
 </main>
}
