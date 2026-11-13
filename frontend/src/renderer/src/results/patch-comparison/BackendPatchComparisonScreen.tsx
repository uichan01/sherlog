import { useEffect, useId, useMemo, useRef, useState, useSyncExternalStore } from 'react'
import { ChevronDownIcon, ChevronUpIcon, InfoIcon, RefreshCwIcon } from 'lucide-react'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { ApiJobListItem, ApiJobProgress, ApiPatchAlarmRow, ApiPatchEventRow, ApiPatchIncidentRow, ApiPatchStepRow } from '../../../../shared/api-types.ts'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { Badge } from '../../components/ui/badge'
import { SherlogSelect } from '../../components/ui/select'
import { SelectableTableRow } from '../../components/ui/selectable-table-row'
import { patchBlocked, patchModel, patchOptions, patchScope, type PatchSide } from './backendModel.ts'
import { watchDeletedAnalyses } from '../deletedAnalyses.ts'
import { byChange, byStepOrder, patchBand, patchBands, patchChanges as changes, patchPercent, patchReason, patchSeconds, patchWarning, stepLabel, type PatchChange } from './presentation.ts'
import { ErrorNotice } from '../../components/ErrorNotice'
import './style.css'
import './backend.css'

const count=(value:number)=>value.toLocaleString('ko-KR')
const short=(value:number|null)=>value===null?'—':value.toLocaleString('ko-KR',{maximumFractionDigits:3})
const clock=(value:string|null)=>value?.split('T')[1]??value??'—'
const day=(value:string)=>/^\d{8}$/.test(value)?`${value.slice(0,4)}-${value.slice(4,6)}-${value.slice(6)}`:value
const at=(iso:string)=>{const d=new Date(iso);return Number.isNaN(d.getTime())?iso:d.toLocaleString('ko-KR',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'})}
const label=(job:ApiJobListItem)=>`${day(job.target_date)} · ${job.equipment_id} / ${job.pm} (분석 ${at(job.created_at)})`
const sides:{side:PatchSide;name:string;title:string}[]=[{side:'before',name:'A',title:'패치 버전 A'},{side:'after',name:'B',title:'패치 버전 B'}]
type Row=ApiPatchIncidentRow|ApiPatchAlarmRow|ApiPatchEventRow
const tally=(rows:Row[],...kinds:PatchChange[])=>rows.filter(x=>kinds.includes(x.change)).length
// A·B를 같은 눈금(둘 중 최댓값)으로 그린다. 값이 없는 항목은 0으로 그리지 않고 선을 끊는다
const chartPoints=(rows:ApiPatchStepRow[],side:'before'|'after',maximum:number)=>rows.flatMap((row,index)=>{const value=side==='before'?row.before_ms:row.after_ms;return value===null?[]:[{index,x:rows.length===1?380:index/(rows.length-1)*760,y:178-value/maximum*166}]})
const chartPath=(points:{index:number;x:number;y:number}[])=>points.map((p,i)=>`${i&&points[i-1].index===p.index-1?'L':'M'}${p.x},${p.y}`).join(' ')

export function BackendPatchComparisonScreen({api,job,refreshRequest=0}:{api:BackendApi;job?:ApiJobProgress|null;refreshRequest?:number}){
 const [model]=useState(()=>patchModel(api)),s=useSyncExternalStore(model.subscribe,model.snapshot)
 const refreshSeen=useRef(refreshRequest)
 useEffect(()=>watchDeletedAnalyses(api,id=>model.removeJob(id)),[api,model])
 useEffect(()=>{void model.initialize(job)},[model,job])
 useEffect(()=>{if(refreshSeen.current===refreshRequest)return;refreshSeen.current=refreshRequest;void model.jobs()},[model,refreshRequest])
 const id=useId(),resultHeading=useRef<HTMLElement>(null),[jump,setJump]=useState(0),[pickerOpen,setPickerOpen]=useState(()=>!model.snapshot().result)
 // 실행 뒤 결과가 아래에 붙기만 하면 못 볼 수 있어 결과 제목으로 옮긴다
 useEffect(()=>{if(jump){resultHeading.current?.scrollIntoView({behavior:'smooth',block:'start'});resultHeading.current?.focus({preventScroll:true})}},[jump])
 const result=s.result,blocked=patchBlocked(s),limits=s.limits
 const [changeTab,setChangeTab]=useState('events')
 useEffect(()=>{if(result)setChangeTab(result.events.length?'events':result.alarms.length?'alarms':result.incidents.length?'incidents':'events')},[result])
 useEffect(()=>{if(!result)setPickerOpen(true)},[result])
 const choose=({side,title}:typeof sides[number])=>{const chosen=s[side],rows=patchOptions(s,side);return <label><span id={`${id}-${side}`}>{title}</span><SherlogSelect aria-labelledby={`${id}-${side}`} value={chosen?.job_id??''} disabled={s.busy||!rows.length||(side==='after'&&!s.before)} onChange={e=>void model.choose(side,e.target.value)}><option value="">{side==='after'&&!s.before?'A를 먼저 선택':side==='after'&&!rows.length?'같은 프로파일의 이후 분석 없음':'분석 선택'}</option>{[...(chosen&&!rows.some(x=>x.job_id===chosen.job_id)?[chosen]:[]),...rows].map(x=><option key={x.job_id} value={x.job_id}>{label(x)}</option>)}</SherlogSelect></label>}
 const scopeCount=(side:PatchSide,key:string)=>(s.runs[side]??[]).filter(x=>patchScope(x)===key).length
 const scopes=[...new Set([...(s.runs.before??[]),...(s.runs.after??[])].map(patchScope).filter(Boolean))].sort()
 const runs=({side,name}:typeof sides[number])=>{const rows=(s.runs[side]??[]).filter(x=>patchScope(x)===s.scope),picked=s.picked[side];return <div className="backend-patch-runs" role="group" aria-label={`${name} 비교 공정`}><div className="backend-patch-runs-header"><p className="title-4">{name} 공정 {picked.length}개 선택</p><div className="backend-patch-runs-actions"><Button variant="outline" size="sm" aria-label={`${name} 공정 전체 선택`} disabled={s.busy||!rows.length||rows.every(x=>picked.includes(x.execution_id))} onClick={()=>model.pickAll(side,true)}>전체 선택</Button><Button variant="outline" size="sm" aria-label={`${name} 공정 전체 해제`} disabled={s.busy||!picked.length} onClick={()=>model.pickAll(side,false)}>전체 해제</Button></div></div>
  {s[side]&&!s.runs[side]&&<p role="status">공정 목록 읽는 중</p>}
  {s.runs[side]&&!rows.length&&<p>{s.scope} 완료 공정 없음</p>}
  {rows.length>0&&<div className="patch-table-scroll"><table className="sl-table"><thead><tr>{['선택','시작','웨이퍼 / 슬롯','결과','소요'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{rows.map(x=>{const on=picked.includes(x.execution_id);return <SelectableTableRow key={x.execution_id} aria-selected={on} disabled={s.busy} onSelect={()=>model.pick(side,x.execution_id)}><td><input type="checkbox" aria-label={`${name} ${clock(x.start_ts)} 공정 선택`} checked={on} disabled={s.busy} onChange={()=>model.pick(side,x.execution_id)}/></td><td className="mono-2">{clock(x.start_ts)}</td><td>{x.attributes.wafer.value??'미기록'} / {x.attributes.slot.value??'미기록'}</td><td>{x.end_status??'미기록'}</td><td className="is-num">{patchSeconds(x.duration.value_ms)}</td></SelectableTableRow>})}</tbody></table></div>}
 </div>}
 const orderedSteps=useMemo(()=>result?byStepOrder(result.steps):[],[result])
 const steps=orderedSteps.map(x=>({...x,band:patchBand(x,limits.orange,limits.red)}))
 const all:Row[]=result?[...result.events,...result.alarms,...result.incidents]:[]
 const breakdown=(...kinds:PatchChange[])=>result?`로그 ${tally(result.events,...kinds)} · 알람 ${tally(result.alarms,...kinds)} · 사건 ${tally(result.incidents,...kinds)}`:''
 const summary=result?[['새로 생김',tally(all,'added'),breakdown('added')],['사라짐',tally(all,'removed'),breakdown('removed')],['횟수 증가·감소',tally(all,'increased','decreased'),breakdown('increased','decreased')],['수행 시간 큰 차이',steps.filter(x=>x.band==='red').length,`주의 ${steps.filter(x=>x.band==='orange').length}`]] as const:[]
 const frequencyRows=useMemo(()=>result?[...result.alarms.map(row=>({id:`alarm:${row.pm}:${row.alarm_id}`,label:`${row.pm??'PM 미기록'} · 알람 ${row.alarm_id??'ID 미기록'}`,before:row.before_per_process,after:row.after_per_process})),...result.events.filter(row=>row.level==='ERROR').map(row=>({id:`event:${row.pm}:${row.submodule}:${row.template}`,label:row.template,before:row.before_per_process,after:row.after_per_process}))].sort((a,b)=>Math.max(b.before,b.after)-Math.max(a.before,a.after)):[],[result])
 const frequencyMax=Math.max(1,...frequencyRows.flatMap(row=>[row.before,row.after]))
 const chartRows=useMemo(()=>orderedSteps.filter(row=>row.before_ms!==null||row.after_ms!==null).slice(0,16),[orderedSteps])
 const chartMax=Math.max(1,...chartRows.flatMap(row=>[row.before_ms??0,row.after_ms??0]))
 const chartSides=(['before','after'] as const).map(side=>({side,points:chartPoints(chartRows,side,chartMax)}))
 const limit=(key:'orange'|'red',text:string)=><label>{text}<input type="number" min={0} step={1} value={limits[key]} aria-label={`${text} 경계 %`} onChange={e=>{if(e.target.value!=='')model.setLimit(key,Number(e.target.value))}}/>%</label>
 const changeList=<T extends Row>(title:string,name:string,rows:T[],identity:(x:T)=>{title:string;context:string})=><div role="region" aria-label={name} className="backend-patch-change-content"><ul className="backend-patch-change-list">{byChange(rows).map((x,i)=>{const item=identity(x);return <li key={i} className="backend-patch-change-item"><div className="backend-patch-change-heading"><strong>{item.title}</strong><Badge variant="outline" className={'is-'+x.change}>{changes[x.change]}</Badge></div><p className="backend-patch-change-context">{item.context}</p><p className="backend-patch-change-counts"><span>패치 전 <b>{count(x.before)}회</b></span><span aria-hidden="true">→</span><span>패치 후 <b>{count(x.after)}회</b></span></p><p className="backend-patch-change-context backend-patch-seen">발생 공정 {x.before_seen}/{result!.before_processes} → {x.after_seen}/{result!.after_processes}</p>{(x.change==='increased'||x.change==='decreased')&&<p className="backend-patch-change-context">공정당 {short(x.before_per_process)}회 → {short(x.after_per_process)}회</p>}</li>})}</ul>{!rows.length&&<p className="backend-patch-tab-empty">{title} 없음</p>}</div>

 return <main className="selection-main result-main actual-result-main backend-patch-main"><section className="patch-comparison backend-patch" aria-label="실제 패치 버전 비교">
  <header className="patch-heading actual-result-header"><h1 className="title-1" tabIndex={-1}>패치 비교</h1></header>
  <Card className={`result-panel backend-patch-picker${result?' is-compact':''}`} role="region" aria-label="실제 패치 비교 대상"><div className="result-toolbar"><h2 className="title-3">비교 대상</h2><div className="backend-patch-target-actions">{pickerOpen&&<Button variant="outline" disabled={s.busy} onClick={()=>void model.jobs()}><RefreshCwIcon aria-hidden="true"/>목록 새로 조회</Button>}{result&&<Button variant="outline" disabled={s.busy} aria-expanded={pickerOpen} aria-controls={`${id}-targets`} onClick={()=>setPickerOpen(open=>!open)}>{pickerOpen?<ChevronUpIcon aria-hidden="true"/>:<ChevronDownIcon aria-hidden="true"/>}{pickerOpen?'접기':'비교 대상 수정'}</Button>}</div></div>{!pickerOpen&&result&&<dl className="backend-patch-compact-summary" aria-label="선택한 비교 대상 요약"><div><dt>레시피 · 공정</dt><dd>{s.scope}</dd></div>{sides.map(({side,name})=><div key={side}><dt>패치 버전 {name}</dt><dd>{s[side]&&<><span>{day(s[side]!.target_date)} <span className="backend-patch-target-module">{s[side]!.equipment_id}:{s[side]!.pm}</span></span><small>{s.before?.target_date===s.after?.target_date?`분석 ${at(s[side]!.created_at)} · `:''}공정 {s.picked[side].length}개</small></>}</dd></div>)}</dl>}<div id={`${id}-targets`} className="backend-patch-picker-content" hidden={!pickerOpen}><div className="backend-patch-inputs">{sides.map(choose)}</div>
   <label className="backend-patch-scope"><span id={`${id}-scope`}>레시피 · 공정</span><SherlogSelect aria-labelledby={`${id}-scope`} value={s.scope} disabled={s.busy||!scopes.length} onChange={e=>model.setScope(e.target.value)}><option value="">레시피·공정 선택</option>{scopes.map(x=><option key={x} value={x}>{`${x} (A ${scopeCount('before',x)}개 / B ${scopeCount('after',x)}개)`}</option>)}</SherlogSelect></label>
   {s.scope&&<div className="backend-patch-inputs">{sides.map(runs)}</div>}
   <div className="backend-patch-picker-actions">{s.jobs?.page.previous_cursor&&<Button variant="outline" disabled={s.busy} onClick={()=>void model.jobs(s.jobs!.page.previous_cursor!)}>이전 목록</Button>}{s.jobs?.page.next_cursor&&<Button variant="outline" disabled={s.busy} onClick={()=>void model.jobs(s.jobs!.page.next_cursor!)}>다음 목록</Button>}<Button disabled={s.busy||!!blocked} onClick={async()=>{if(await model.compare()){setPickerOpen(false);setJump(n=>n+1)}}}>패치 비교 실행</Button></div>
   {blocked&&s.before&&s.after&&s.scope&&<p className="backend-patch-blocked" role="status">{blocked}</p>}{s.jobs&&!s.jobs.items.length&&<p>완료한 전체 분석 없음</p>}</div>
  </Card>
  {s.busy&&<p className="backend-patch-status" role="status">조회 중</p>}{s.error&&<ErrorNotice className="backend-patch-error" text={s.error}/>}
  {result&&<section ref={resultHeading} tabIndex={-1} className="backend-patch-results" aria-label="패치 비교 결과">
   {!!result.warnings.length&&<div className="patch-disclosure backend-patch-notice" role="note"><InfoIcon aria-hidden="true"/><div>
    <p className="backend-patch-notice-warning" role="region" aria-label="패치 비교 경고"><strong>확인할 점</strong> {result.warnings.map(x=>patchWarning(x)).join(' · ')}</p>
   </div></div>}
     <div className="patch-summary" aria-label="실제 패치 비교 요약">{summary.map(([text,value])=><Card key={text} className="patch-summary-card"><span>{text}</span><strong>{value}<small>종류</small></strong></Card>)}</div>
   <div className="backend-patch-dashboard">
    <div className="backend-patch-primary">
     <Card className="result-panel patch-panel" role="region" aria-label="실제 패치 수행 시간"><header><h2 className="title-3">공정·Step 수행 시간</h2><div className="backend-patch-limits">{limit('orange','주의')}{limit('red','큰 차이')}</div></header><div className="patch-table-scroll"><table className="sl-table"><thead><tr>{['항목','A 평균','B 평균','차이','판정'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{steps.map((x,i)=><tr key={i} className={"backend-patch-duration-row is-"+x.band}><th scope="row">{stepLabel(x)}<br/><span className="caption">{x.recipe} · {x.process_type}</span></th><td className="is-num">{patchSeconds(x.before_ms)}<br/><span className="caption">{x.before_count}개</span></td><td className="is-num">{patchSeconds(x.after_ms)}<br/><span className="caption">{x.after_count}개</span></td><td className="is-num">{patchSeconds(x.delta_ms,true)}<br/>{patchPercent(x.delta_percent)}</td><td className={`backend-patch-band is-${x.band}`}>{patchBands[x.band]}{x.reason&&<p className="caption">{patchReason(x.reason)}</p>}</td></tr>)}</tbody></table></div>{!steps.length&&<p role="status" className="backend-patch-empty">해당 없음</p>}</Card>
    </div>
    <aside className="backend-patch-secondary" aria-label="패치 비교 보조 정보">
     <Card className="result-panel patch-panel backend-patch-chart" role="region" aria-label="실제 패치 수행 시간 그래프"><header><h2 className="title-3">수행 시간 겹쳐 보기</h2></header><div className="backend-patch-chart-legend"><span><i className="is-before"/>A 평균</span><span><i className="is-after"/>B 평균</span></div><div className="backend-patch-chart-wrap">{chartRows.length?<svg viewBox="0 0 760 190" role="img" aria-label="패치 버전별 수행 시간 평균 비교"><g className="grid"><line x1="0" y1="12" x2="760" y2="12"/><line x1="0" y1="95" x2="760" y2="95"/><line x1="0" y1="178" x2="760" y2="178"/></g>{chartSides.map(({side,points})=><g key={side} className={side}><path d={chartPath(points)}/>{points.map(p=><circle key={p.index} cx={p.x} cy={p.y} r={4}/>)}</g>)}</svg>:<p>해당 없음</p>}</div></Card>
     <Card className="result-panel patch-panel backend-patch-frequency" role="region" aria-label="실제 패치 알람·오류 빈도"><header><h2 className="title-3">알람·ERROR 빈도</h2><span className="patch-mini-legend"><i className="is-before"/>A <i className="is-after"/>B</span></header><div className="patch-frequency-list">{frequencyRows.map(row=><div className="patch-frequency-row" key={row.id}><strong>{row.label}</strong><div className="patch-frequency-bars"><div><span className="is-before" style={{width:`${row.before/frequencyMax*100}%`}}/><em>{short(row.before)}</em></div><div><span className="is-after" style={{width:`${row.after/frequencyMax*100}%`}}/><em>{short(row.after)}</em></div></div></div>)}</div>{!frequencyRows.length&&<p>해당 없음</p>}</Card>
     <div className="backend-patch-change-tabs">
      <div role="tablist" aria-label="패치 변화 종류" className="backend-patch-tab-list">{([{key:'events',title:'오류·경고',count:result.events.length},{key:'alarms',title:'알람',count:result.alarms.length},{key:'incidents',title:'사건',count:result.incidents.length}]).map((tab,i,tabs)=><button key={tab.key} type="button" role="tab" id={id+'-tab-'+tab.key} aria-controls={id+'-changes'} aria-selected={changeTab===tab.key} tabIndex={changeTab===tab.key?0:-1} onClick={()=>setChangeTab(tab.key)} onKeyDown={e=>{const next=e.key==='ArrowRight'?(i+1)%tabs.length:e.key==='ArrowLeft'?(i+tabs.length-1)%tabs.length:e.key==='Home'?0:e.key==='End'?tabs.length-1:-1;if(next<0)return;e.preventDefault();setChangeTab(tabs[next].key);(e.currentTarget.parentElement?.children[next] as HTMLButtonElement)?.focus()}}>{tab.title}<span>{tab.count}</span></button>)}</div>
      <div role="tabpanel" id={id+'-changes'} aria-labelledby={id+'-tab-'+changeTab} tabIndex={0} className="backend-patch-tab-panel" key={changeTab}>
       {changeTab==='events'&&changeList('오류·경고 변화','실제 패치 로그 변화',result.events,x=>({title:x.template,context:[x.level,x.pm,x.submodule].filter(Boolean).join(' / ')}))}
       {changeTab==='alarms'&&changeList('알람 변화','실제 패치 알람 변화',result.alarms,x=>({title:'알람 '+(x.alarm_id??'ID 미기록'),context:x.pm??'PM 미기록'}))}
       {changeTab==='incidents'&&changeList('분석 사건 변화','실제 패치 사건 변화',result.incidents,x=>({title:x.template??x.rule_id,context:[x.candidate_type,x.pm,x.submodule,x.function].filter(Boolean).join(' / ')}))}
      </div>
     </div>
    </aside>
   </div>
  </section>}
 </section></main>
}
