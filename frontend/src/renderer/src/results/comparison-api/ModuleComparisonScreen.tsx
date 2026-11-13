import { useEffect, useMemo, useRef, useState, useSyncExternalStore, type CSSProperties } from 'react'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { ApiJobProgress, ApiModuleCell } from '../../../../shared/api-types.ts'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { SherlogSelect } from '../../components/ui/select'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '../../components/ui/dialog'
import { PlusIcon, RefreshCwIcon, XIcon } from 'lucide-react'
import { attribute, displayTime } from '../backend/model.ts'
import { patchPercent, patchSeconds, stepLabel } from '../patch-comparison/presentation.ts'
import { comparisonBandLabels } from '../comparisonBands.ts'
import { ComparisonLimitInputs } from '../ComparisonLimitInputs.tsx'
import { modulePresentation } from './modulePresentation.ts'
import { moduleComparisonModel, scopeKey, usable, type Picked } from './model.ts'
import { watchDeletedAnalyses } from '../deletedAnalyses.ts'
import { ErrorNotice } from '../../components/ErrorNotice'
import '../module-comparison/style.css'
import './style.css'

const reasons:Record<string,string>={zero_stddev:'표준편차 0',missing_item:'관측 항목 없음',unit_mismatch:'단위 불일치',zero_reference:'비교 기준값 0',reference_unavailable:'첫 공정에 기준 항목 없음'}
const reason=(x:string|null)=>x?reasons[x]??x:''
const day=(value:string)=>/^\d{8}$/.test(value)?`${value.slice(0,4)}-${value.slice(4,6)}-${value.slice(6)}`:value
const clock=(value:string|null)=>value?.split('T')[1]??value??'—'
// -530: 표 칸은 좁으니 초를 s로 줄여 칸마다 단위를 붙인다(차이 %는 그대로)
const sec=(ms:number|null,sign=false)=>ms===null?'—':`${patchSeconds(ms,sign).replace(/초$/,'')}s`
// -540: 긴 공정 ID는 _ - @ . / 뒤에서 먼저 줄을 바꾼다(밑줄은 브라우저가 줄바꿈 자리로 보지 않아 아무 글자에서나 끊겼다)
const processId=(p:Picked)=>attribute(p.run.attributes.process_key).split(/(?<=[_@./-])/).flatMap((part,i)=>i?[<wbr key={i}/>,part]:[part])
// -377: 열 이름은 PM · 시작 월-일 시각이면 고른 공정끼리 구분된다. 설비·날짜·공정 ID는 고른 공정 목록에 모두 보인다
const name=(p:Picked)=>`${p.job.pm} · ${displayTime(p.run.start_ts??'').slice(5)||day(p.job.target_date)}`
// 마지막으로 비교를 요청한 공정 구성. 다른 메뉴에 다녀와도 같은 구성이면 다시 요청하지 않고, 실패해도 같은 구성으로 되풀이하지 않는다
let requested=''
// -410: 차이 표시(%/초)도 고른 공정처럼 다른 메뉴에 다녀와도 유지
let shown:'percent'|'seconds'='percent'

// -324: 모듈 비교는 분석 결과를 먼저 고르지 않아도 사이드바에서 바로 연다. 결과 화면에서 열면 그 분석을 공정 고르기 창의 첫 분석으로 고른다
// -410: 전에 창에서 다른 분석을 봤어도 고른 공정이 없으면 지금 결과의 분석으로 바꾼다
// -377: 그룹 대신 공정을 고른다. 고른 공정 하나가 표의 한 열이다
export function ModuleComparisonScreen({api,job=null,refreshRequest=0}:{api:BackendApi;job?:ApiJobProgress|null;refreshRequest?:number}){
 const [model]=useState(()=>moduleComparisonModel(api)),s=useSyncExternalStore(model.subscribe,model.snapshot)
 const [cell,setCell]=useState<ApiModuleCell|null>(null)
 const [pickerOpen,setPickerOpen]=useState(false),[display,setDisplay]=useState<'percent'|'seconds'>(()=>shown),opener=useRef<HTMLButtonElement>(null)
 const refreshSeen=useRef(refreshRequest)
 const jobId=job?.job_id
 useEffect(()=>watchDeletedAnalyses(api,id=>model.removeJob(id)),[api,model])
 useEffect(()=>{const preselect=()=>{const now=model.snapshot();if(jobId&&!now.picks.length&&now.pick.job?.job_id!==jobId&&now.jobs?.items.some(x=>x.job_id===jobId))void model.pickJob(jobId)};if(model.snapshot().jobs)preselect();else void model.refreshJobs().then(preselect)},[model,jobId])
 useEffect(()=>{if(refreshSeen.current===refreshRequest)return;refreshSeen.current=refreshRequest;void model.refreshJobs()},[model,refreshRequest])
 // 모델이 앱 동안 남으므로 공정 고르기 창을 열 때마다 새로 끝난 분석까지 목록을 다시 읽는다(비교 결과는 그대로). 창을 닫으면 초점을 이 버튼으로 돌린다(창을 닫자마자 비교가 돌아도 비활성이 아니게 둔다)
 const openPicker=()=>{setPickerOpen(true);void model.refreshJobs()}
 useEffect(()=>setCell(null),[s.modules])
 const requestKey=JSON.stringify([s.reference,...s.picks.map(p=>[p.job.job_id,p.run.execution_id])])
 // 창에서 고르는 동안은 비교하지 않고 창을 닫으면 고른 공정으로 비교한다(체크할 때마다 요청하지 않게)
 useEffect(()=>{if(s.picks.length<2){requested='';return}if(pickerOpen||s.busy||requested===requestKey)return;requested=requestKey;void model.modules()},[requestKey,model,s.busy,s.picks.length,pickerOpen])
 const moduleCells=new Map(s.modules?.cells.map(c=>[JSON.stringify([c.group_index,c.key,c.occurrence]),c]))
 const moduleRows=s.modules?[...new Map(s.modules.cells.map(c=>[JSON.stringify([c.key,c.occurrence]),{key:c.key,occurrence:c.occurrence}])).values()]:[]
 const { bands, largest, top }=useMemo(()=>modulePresentation(s.modules?.cells??[],s.limits),[s.modules,s.limits])
 const band=(c:ApiModuleCell)=>bands.get(c)??'unavailable'
 const active=cell??largest??s.modules?.cells[0]??null
 const activeCells=active?s.modules?.cells.filter(c=>c.key===active.key&&c.occurrence===active.occurrence)??[]:[]
 const activeMax=Math.max(1,...activeCells.map(c=>c.mean_ms??0))
 const pickName=(index:number)=>s.picks[index]?name(s.picks[index]):`공정 ${index+1}`
 const delta=(c:ApiModuleCell)=>(display==='percent'?c.delta_percent:c.delta_ms)===null?reason(c.reason)||'—':display==='percent'?patchPercent(c.delta_percent):patchSeconds(c.delta_ms,true)
 const choose=(c:ApiModuleCell)=>{model.clearSource();setCell(c)}
 // 공정 고르기 창: 첫 공정과 같은 날짜의 분석을 앞에(다른 설비 비교가 기본), 레시피·공정은 첫 공정으로 고정
 const first=s.picks[0],firstScope=first?scopeKey(usable(first.run)):'',pick=s.pick
 const pickJobs=[...(s.jobs?.items??[])].sort((a,b)=>Number(b.target_date===first?.job.target_date)-Number(a.target_date===first?.job.target_date))
 const pickScopes=first?[firstScope]:[...new Set((pick.runs??[]).map(x=>scopeKey(usable(x))).filter(Boolean))].sort()
 const pickRows=(pick.runs??[]).filter(x=>scopeKey(usable(x))===pick.scope)
 const otherProfile=!!first&&!!pick.job&&pick.job.profile_version!==first.job.profile_version
 const picked=(id:string)=>s.picks.some(p=>p.job.job_id===pick.job?.job_id&&p.run.execution_id===id)
 return <main className="selection-main result-main actual-comparison-main actual-module-comparison">
  <div className="actual-module-heading"><h1 className="title-1" tabIndex={-1}>모듈 비교</h1></div>
  {s.busy&&<p role="status" className="actual-module-status">조회 중</p>}{s.error&&<div className="actual-module-error" role="alert"><ErrorNotice announce={false} text={s.error}/>{s.picks.length>=2&&!s.modules&&!s.busy&&<Button variant="outline" size="sm" onClick={()=>{requested=requestKey;void model.modules()}}>다시 비교</Button>}</div>}
  <Card className="result-panel comparison-groups actual-module-groups"><h2 className="title-3">비교할 공정</h2><div className="comparison-group-list">{s.picks.map((p,index)=><div key={`${p.job.job_id}-${p.run.execution_id}`} className="comparison-group"><strong title={attribute(p.run.attributes.process_key)}>{processId(p)}</strong><span>{p.job.equipment_id} / {p.job.pm}</span><span>{displayTime(p.run.start_ts??'').slice(5)||day(p.job.target_date)}{index===0?' · 첫 공정':''}</span><Button variant="ghost" size="icon" disabled={s.busy} aria-label={`${name(p)} 공정 빼기`} onClick={()=>{model.remove(index);opener.current?.focus()}}><XIcon size={15}/></Button></div>)}<Button ref={opener} variant="ghost" className="actual-module-add" onClick={openPicker}><PlusIcon size={16}/>공정 고르기 {s.picks.length}/6</Button></div>{s.picks.length<2&&<p className="caption" role="status">공정 2개 이상 필요</p>}</Card>
  <div className="comparison-options actual-module-options"><label>비교 기준<SherlogSelect value={s.reference} disabled={s.busy} onChange={e=>model.reference(e.target.value as 'median'|'first')}><option value="first">첫 공정</option><option value="median">고른 공정의 중앙값</option></SherlogSelect></label><label>차이 표시<SherlogSelect value={display} onChange={e=>{shown=e.target.value as 'percent'|'seconds';setDisplay(shown)}}><option value="percent">차이 %</option><option value="seconds">차이 초</option></SherlogSelect></label></div>
  {s.modules&&<div className="comparison-workspace actual-module-workspace"><Card className="result-panel actual-module-table-panel"><div className="result-panel-heading"><h2 className="title-3">단계별 수행 시간</h2><ComparisonLimitInputs ordered limits={s.limits} onChange={(key,value)=>model.setLimit(key,value)}/></div>
   <p className="caption actual-module-limit-help">주의 경계는 큰 차이 경계 이하여야 합니다.</p>
   <ul className="actual-module-legend caption" aria-label="차이 판정 범례">
    <li className="is-none">차이 작음: {s.limits.orange}% 미만</li>
    <li className="is-orange">주의: {s.limits.orange}% 이상, {s.limits.red}% 미만</li>
    <li className="is-red">큰 차이: {s.limits.red}% 이상</li>
    <li className="is-unavailable">비교 불가</li>
   </ul><div className="result-table-scroll"><table className="sl-table comparison-table actual-module-table" aria-label="고른 공정별 단계 수행 시간 비교" style={{'--picks':s.picks.length} as CSSProperties}><colgroup><col className="is-step"/><col className="is-ref"/>{s.picks.map((_,i)=><col key={i}/>)}</colgroup><thead><tr><th scope="col">단계</th><th scope="col">기준</th>{s.picks.map((p,i)=><th key={i} scope="col" title={`${p.job.equipment_id} / ${name(p)}`}>{processId(p)}</th>)}</tr></thead>
   <tbody>{moduleRows.map(row=>{const rowCells=s.picks.map((_,i)=>moduleCells.get(JSON.stringify([i,row.key,row.occurrence])));return <tr key={JSON.stringify(row)}><th scope="row">{stepLabel(row)}</th><td>{sec(rowCells.find(Boolean)?.reference_ms??null)}</td>{rowCells.map((c,i)=><td key={i}>{c?<button type="button" className={`comparison-cell is-${band(c)}${active===c?' is-selected':''}`} aria-pressed={active===c} aria-label={`${pickName(i)} ${stepLabel(row)} 수행 시간 ${patchSeconds(c.mean_ms)} · 차이 ${delta(c)} · ${comparisonBandLabels[band(c)]}`} title={c.reason?reason(c.reason):undefined} onClick={()=>choose(c)}><span>{sec(c.mean_ms)}</span><span className="actual-module-delta">{display==='seconds'&&c.delta_ms!==null?sec(c.delta_ms,true):delta(c)}</span></button>:'—'}</td>)}</tr>})}</tbody></table>{!moduleRows.length&&<p className="result-empty">대응하는 Step 없음</p>}</div></Card>
    <Card className="result-panel comparison-detail actual-module-detail" role="region" aria-label="선택 비교 상세">{active&&<><h2 className="title-3">{stepLabel(active)}</h2><div className="comparison-bars" role="img" aria-label={`${stepLabel(active)} 공정별 수행 시간`}>{activeCells.map(c=><div key={c.group_index} className={`is-${band(c)}${active.group_index===c.group_index?' is-selected':''}`}><span>{pickName(c.group_index)}</span><div><i style={{width:`${Math.min(100,Math.max(0,(c.mean_ms??0)/activeMax*100))}%`}}/></div><strong>{patchSeconds(c.mean_ms)}</strong></div>)}</div><div className={`comparison-selected is-${band(active)}`}><strong>선택한 칸 · {pickName(active.group_index)}</strong><span>{s.modules.recipe} · {s.modules.process_type}</span><span>{s.reference==='median'?'고른 공정의 중앙값':'첫 공정'} {patchSeconds(active.reference_ms)}</span><span>수행 시간 {patchSeconds(active.mean_ms)} · {comparisonBandLabels[band(active)]}</span>{active.reason&&<span>{reason(active.reason)}</span>}</div></>}
     <section aria-label="차이가 큰 단계" className="actual-module-top"><h3 className="title-4">차이가 큰 단계</h3>
      <p className="caption">주의 이상 · 절대 편차율 상위 4개 단계</p>
      <div className="comparison-top">{top.map(c=><button type="button" key={JSON.stringify([c.key,c.occurrence])} className={`is-${band(c)}`} onClick={()=>choose(c)}>
       <strong>{delta(c)}</strong><span>{stepLabel(c)} · {pickName(c.group_index)} · {comparisonBandLabels[band(c)]}</span>
      </button>)}</div>
      {!top.length&&<p className="caption">현재 경계에서 주의 이상의 단계가 없습니다.</p>}
     </section>
    </Card></div>}
  <Dialog open={pickerOpen} onOpenChange={setPickerOpen}><DialogContent className="actual-module-picker" aria-describedby={undefined} onCloseAutoFocus={event=>{event.preventDefault();opener.current?.focus()}}><DialogHeader><DialogTitle>비교할 공정 고르기</DialogTitle></DialogHeader>
   <div className="actual-module-picker-toolbar"><label>완료 분석<span className="actual-module-select-row"><SherlogSelect value={pick.job?.job_id??''} disabled={s.busy||!pickJobs.length} onChange={e=>void model.pickJob(e.target.value)}><option value="">분석 선택</option>{pickJobs.map(x=><option key={x.job_id} value={x.job_id}>{day(x.target_date)} · {x.equipment_id} / {x.pm}</option>)}</SherlogSelect><Button variant="outline" size="icon" aria-label="완료 분석 목록 새로 조회"disabled={s.busy} onClick={()=>void model.refreshJobs()}><RefreshCwIcon size={16}/></Button></span></label><label>레시피 · 공정<SherlogSelect value={pick.scope} disabled={s.busy||!!first||!pickScopes.length} onChange={e=>model.pickScope(e.target.value)}><option value="">레시피·공정 선택</option>{pickScopes.map(x=><option key={x} value={x}>{x}</option>)}</SherlogSelect></label></div>
   {s.jobs&&!s.jobs.items.length&&<p role="status">완료한 분석 없음</p>}
   {s.error&&<div className="actual-module-error" role="alert"><ErrorNotice announce={false} text={s.error}/></div>}
   {otherProfile&&<p role="status">프로파일 달라 선택 불가</p>}
   {pick.job&&!pick.runs&&<p role="status">공정 목록 읽는 중</p>}
   {pick.runs&&pick.scope&&!pickRows.length&&<p>{pick.scope} 완료 공정 없음</p>}
   {pickRows.length>0&&!otherProfile&&<div className="actual-module-picker-list" role="group" aria-label="비교에 넣을 공정"><table className="sl-table actual-module-picker-table"><thead><tr>{['선택','공정 ID','시작','소요'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{pickRows.map(x=>{const on=picked(x.execution_id),disabled=s.busy||(!on&&s.picks.length>=6);return <tr key={x.execution_id} aria-disabled={disabled} onClick={()=>{if(!disabled)model.pickToggle(x.execution_id)}}><td><input type="checkbox" aria-label={`${clock(x.start_ts)} 공정 선택`} checked={on} disabled={disabled} onClick={event=>event.stopPropagation()} onChange={()=>model.pickToggle(x.execution_id)}/></td><td>{attribute(x.attributes.process_key)}</td><td>{clock(x.start_ts)}</td><td>{patchSeconds(x.duration.value_ms)}</td></tr>})}</tbody></table></div>}
   {s.picks.length>=6&&<p role="status" className="caption">공정 6개 선택됨</p>}
   <DialogFooter><span className="caption actual-module-picked-count">고른 공정 {s.picks.length}/6</span><Button onClick={()=>setPickerOpen(false)}>확인</Button></DialogFooter></DialogContent></Dialog>
 </main>
}
