import { useEffect, useId, useMemo, useState, useSyncExternalStore } from 'react'
import { ArrowLeftRightIcon, FileSearchIcon, InfoIcon, RefreshCwIcon } from 'lucide-react'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { ApiJobListItem, ApiJobProgress, ApiPatchStepRow } from '../../../../shared/api-types.ts'
import { Button } from '../../components/ui/button'
import { Card } from '../../components/ui/card'
import { Badge } from '../../components/ui/badge'
import { SherlogSelect } from '../../components/ui/select'
import { BackendPatchModel, patchBlocked } from './backendModel.ts'
import { eventSummary, patchChanges as changes, patchWarning } from './presentation.ts'
import './style.css'
import './backend.css'

const n=(value:number|null)=>value===null?'계산 불가':value.toLocaleString('ko-KR',{maximumFractionDigits:3})
const short=(value:number)=>value.toLocaleString('ko-KR',{maximumFractionDigits:2})
const reasons:Record<string,string>={not_in_before:'A에 관측 항목 없음',not_in_after:'B에 관측 항목 없음',zero_reference:'A 기준값이 0이에요',missing_item:'관측 항목 없음',reference_unavailable:'기준 항목 없음',unit_mismatch:'단위 불일치'}
const label=(job:ApiJobListItem)=>`${job.equipment_id} / ${job.pm} / ${job.target_date} · ${job.profile_version} · ${job.job_id.slice(0,8)}`
const originalSide=(change:string):'before'|'after'=>change==='removed'||change==='decreased'?'before':'after'
const stepLabel=(row:ApiPatchStepRow)=>`${row.recipe} · ${row.process_type} · ${row.key} #${row.occurrence}`
const chartPoints=(rows:ApiPatchStepRow[],side:'before'|'after')=>{
 const values=rows.map(row=>side==='before'?row.before_ms:row.after_ms)
 const numeric=values.filter((value):value is number=>value!==null)
 const maximum=Math.max(1,...numeric),width=760,height=190
 return values.map((value,index)=>`${rows.length===1?width/2:index/(rows.length-1)*width},${value===null?height-12:value/maximum*-(height-24)+height-12}`).join(' ')
}

export function BackendPatchComparisonScreen({api,job,onBack,onOpen}:{api:BackendApi;job:ApiJobProgress;onBack:()=>void;onOpen:(job:ApiJobProgress)=>void}){
 const [model]=useState(()=>new BackendPatchModel(api)),s=useSyncExternalStore(model.subscribe,model.snapshot)
 useEffect(()=>{void model.initialize(job);return model.dispose},[model,job])
 const selectId=useId(),result=s.result,blocked=patchBlocked(s)
 const choose=(side:'before'|'after')=>{const chosen=s[side],rows=[...(chosen&&!s.jobs?.items.some(x=>x.job_id===chosen.job_id)?[chosen]:[]),...(s.jobs?.items??[])];return <label><span id={`${selectId}-${side}`}>{side==='before'?'패치 전 분석 (A)':'패치 후 분석 (B)'}</span><SherlogSelect aria-labelledby={`${selectId}-${side}`} value={chosen?.job_id??''} disabled={s.busy} onChange={e=>model.choose(side,e.target.value)}><option value="">완료한 전체 분석 선택</option>{rows.map(x=><option key={x.job_id} value={x.job_id}>{label(x)}</option>)}</SherlogSelect>{chosen&&<span className="caption">프로파일 {chosen.profile_version} / module_id {chosen.module_id}</span>}</label>}
 const openOriginal=(side:'before'|'after')=>void model.open(side)?.then(value=>{if(value)onOpen(value)})
 const added=(result?.incidents.filter(row=>row.change==='added').length??0)+(result?.events.filter(row=>row.change==='added').length??0)
 const removed=(result?.incidents.filter(row=>row.change==='removed').length??0)+(result?.events.filter(row=>row.change==='removed').length??0)
 const errorRate=result?.events.filter(row=>row.level==='ERROR').reduce((total,row)=>({before:total.before+row.before_per_process,after:total.after+row.after_per_process}),{before:0,after:0})??{before:0,after:0}
 const changedSteps=result?.steps.filter(row=>row.delta_ms!==null&&row.delta_ms!==0)??[]
 const frequencyRows=useMemo(()=>result?[...result.alarms.map(row=>({id:`alarm:${row.pm}:${row.alarm_id}`,label:`${row.pm??'PM 미기록'} · 알람 ${row.alarm_id??'ID 미기록'}`,before:row.before_per_process,after:row.after_per_process})),...result.events.filter(row=>row.level==='ERROR').map(row=>({id:`event:${row.pm}:${row.submodule}:${row.template}`,label:row.template,before:row.before_per_process,after:row.after_per_process}))].sort((a,b)=>Math.max(b.before,b.after)-Math.max(a.before,a.after)):[],[result])
 const frequencyMax=Math.max(1,...frequencyRows.flatMap(row=>[row.before,row.after]))
 const chartRows=useMemo(()=>result?.steps.filter(row=>row.before_ms!==null||row.after_ms!==null).slice(0,16)??[],[result])
 const summaryText=result?`${added}종류가 B에서 새로 관측되고 ${removed}종류가 사라졌어요. 알람 ${result.alarms.filter(row=>row.change!=='same').length}종류와 수행 시간 ${changedSteps.length}항목에서 차이가 관측됐습니다.`:''
 return <main className="selection-main result-main actual-result-main backend-patch-main"><section className="patch-comparison backend-patch" aria-label="실제 패치 전후 비교">
  <header className="patch-heading actual-result-header"><div><h1 className="title-1" tabIndex={-1}>패치 비교</h1><p className="body-3">실제 저장 분석 두 건의 사건·알람·WARN·ERROR와 공정 수행 시간을 비교해요.</p></div><Button variant="outline" onClick={onBack}>실행 결과로</Button></header>
  <Card className={`result-panel backend-patch-picker${result?' is-compact':''}`} role="region" aria-label="실제 패치 비교 대상"><div className="result-toolbar"><h2 className="title-3">비교 대상</h2><Button variant="outline" disabled={s.busy} onClick={()=>void model.jobs()}><RefreshCwIcon aria-hidden="true"/>분석 목록 새로 조회</Button></div><div className="backend-patch-inputs">{choose('before')}{choose('after')}</div>
    <div className="backend-patch-picker-actions"><Button variant="outline" disabled={s.busy||!s.before||!s.after} onClick={()=>model.swap()}><ArrowLeftRightIcon aria-hidden="true"/>A/B 바꾸기</Button>{s.jobs?.page.previous_cursor&&<Button variant="outline" disabled={s.busy} onClick={()=>void model.jobs(s.jobs!.page.previous_cursor!)}>이전 목록</Button>}{s.jobs?.page.next_cursor&&<Button variant="outline" disabled={s.busy} onClick={()=>void model.jobs(s.jobs!.page.next_cursor!)}>다음 목록</Button>}<Button disabled={s.busy||!!blocked} onClick={()=>void model.compare()}>패치 비교 실행</Button></div>
    {blocked&&<p className="backend-patch-blocked" role="status">{blocked}</p>}{s.jobs&&!s.jobs.items.length&&<p>현재 페이지에 완료한 전체 분석이 없어요.</p>}
  </Card>
  {s.busy&&<p className="backend-patch-status" role="status">서버에서 확인 중이에요…</p>}{s.error&&<div className="backend-patch-error" role="alert"><p>{s.error}</p><p>선택은 유지돼요. 연결이나 입력을 확인한 뒤 다시 실행해 주세요.</p></div>}
  {result&&s.before&&s.after&&<>
   <div className="patch-disclosure backend-patch-notice" role="note">
    <InfoIcon aria-hidden="true"/>
    <div>
     <p><strong>실제 비교 결과</strong> 관찰된 차이만 보여 줍니다. 패치의 책임·원인이나 고객사 환경의 상태를 확정하지 않아요.</p>
     {!!result.warnings.length&&<p className="backend-patch-notice-warning"><strong>확인할 점</strong>{result.warnings.map(patchWarning).join(' · ')}</p>}
    </div>
   </div>
   <div className="patch-summary" aria-label="실제 패치 비교 요약">
    <Card className="patch-summary-card"><span>B에서 새로 생긴 기록</span><strong>{added}<small>종류</small></strong><p>사건·WARN·ERROR 패턴</p></Card>
    <Card className="patch-summary-card"><span>B에서 사라진 기록</span><strong>{removed}<small>종류</small></strong><p>사건·WARN·ERROR 패턴</p></Card>
    <Card className="patch-summary-card"><span>공정당 ERROR 관측</span><strong className="patch-rate-value">{short(errorRate.before)} <i>→</i> {short(errorRate.after)}</strong><p>선택한 날의 전체 공정 수 기준</p></Card>
    <Card className="patch-summary-card"><span>수행 시간이 바뀐 항목</span><strong>{changedSteps.length}<small>항목</small></strong><p>{changedSteps[0]?`${stepLabel(changedSteps[0])} ${n(changedSteps[0].delta_ms)}ms`:'관측 차이 없음'}</p></Card>
   </div>
   <Card className="patch-evidence-summary"><div className="patch-evidence-heading"><Badge variant="outline">서버 비교 요약</Badge><strong>{summaryText}</strong></div><p>AI의 사건별 원인 설명과 파일·시각·행 근거는 각 원본 분석에서 확인합니다. 이 집계 응답에는 행별 원문 참조가 포함되지 않아요.</p><div className="patch-evidence-actions"><Button variant="link" onClick={()=>openOriginal('before')}><FileSearchIcon aria-hidden="true"/>A 원본 분석 보기</Button><Button variant="link" onClick={()=>openOriginal('after')}><FileSearchIcon aria-hidden="true"/>B 원본 분석 보기</Button></div></Card>
   <div className="backend-patch-dashboard">
    <div className="backend-patch-primary">
     <Card className="result-panel patch-panel patch-events" role="region" aria-label="실제 패치 사건 변화"><header><h2 className="title-3">이벤트 변화</h2><span className="caption">공정당 관측 횟수</span></header><div className="patch-table-scroll"><table className="sl-table"><thead><tr>{['구분','기록','A','B','범위','원본'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{result.incidents.map((x,i)=><tr key={`${x.rule_id}-${i}`}><td><Badge variant="outline" className={`is-${x.change}`}>{changes[x.change]}</Badge></td><th scope="row">{x.template??x.rule_id}<span>{x.candidate_type} · {x.pm??'PM 미기록'} / {x.submodule??'Submodule 미기록'}</span></th><td>{short(x.before_per_process)}</td><td>{short(x.after_per_process)}</td><td>{x.function??'Function 미기록'}</td><td><Button variant="ghost" size="sm" onClick={()=>openOriginal(originalSide(x.change))}><FileSearchIcon aria-hidden="true"/>열기</Button></td></tr>)}</tbody></table></div>{!result.incidents.length&&<p>반환된 사건 집계가 없어요. 빈 결과만으로 정상 여부를 판단하지 않아요.</p>}</Card>
     <Card className="result-panel patch-panel backend-patch-chart" role="region" aria-label="실제 패치 수행 시간 그래프"><header><h2 className="title-3">수행 시간 겹쳐 보기</h2><span className="caption">서버 계산 항목 평균</span></header><div className="backend-patch-chart-legend"><span><i className="is-before"/>A 평균</span><span><i className="is-after"/>B 평균</span></div><div className="backend-patch-chart-wrap">{chartRows.length?<svg viewBox="0 0 760 190" role="img" aria-label="패치 전후 수행 시간 평균 비교"><g className="grid"><line x1="0" y1="12" x2="760" y2="12"/><line x1="0" y1="95" x2="760" y2="95"/><line x1="0" y1="178" x2="760" y2="178"/></g><polyline className="before" points={chartPoints(chartRows,'before')}/><polyline className="after" points={chartPoints(chartRows,'after')}/></svg>:<p>그래프로 표시할 수행 시간 항목이 없어요.</p>}</div><p className="caption">공정·Step 항목 순서의 평균값을 연결한 실제 비교입니다. 개별 실행 파라미터 그래프가 아니에요.</p></Card>
     <Card className="result-panel patch-panel" role="region" aria-label="실제 패치 로그 변화"><header><div><h2 className="title-3">WARN·ERROR 로그 변화</h2><p className="caption">{eventSummary(result.events)}</p></div></header><p className="caption">알람 줄을 제외한 WARN·ERROR 로그를 같은 문장 패턴으로 묶었어요. INFO와 로그 순서는 비교하지 않아요.</p><div className="patch-table-scroll" role="region" aria-label="WARN·ERROR 로그 변화 표" tabIndex={0}><table className="sl-table"><thead><tr>{['변화','수준','PM / Submodule','문장 패턴','A 공정당','B 공정당'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{result.events.map((x,i)=><tr key={i}><td><Badge variant="outline" className={`is-${x.change}`}>{changes[x.change]}</Badge></td><td><span className={`backend-patch-level is-${x.level.toLowerCase()}`}>{x.level}</span></td><th scope="row">{x.pm??'미기록'} / {x.submodule??'미기록'}</th><td>{x.template}</td><td className="is-num">{short(x.before_per_process)}</td><td className="is-num">{short(x.after_per_process)}</td></tr>)}</tbody></table></div>{!result.events.length&&<p role="status">반환된 WARN·ERROR 로그 패턴이 없어요. 이 결과만으로 정상 여부를 판단하지 않아요.</p>}</Card>
    </div>
    <div className="backend-patch-secondary">
     <Card className="result-panel patch-panel backend-patch-frequency" role="region" aria-label="실제 패치 알람 변화"><header><h2 className="title-3">알람·오류 빈도</h2><span className="patch-mini-legend"><i className="is-before"/>A <i className="is-after"/>B</span></header><div className="patch-frequency-list">{frequencyRows.map(row=><div className="patch-frequency-row" key={row.id}><strong>{row.label}</strong><div className="patch-frequency-bars"><div><span className="is-before" style={{width:`${row.before/frequencyMax*100}%`}}/><em>{short(row.before)}</em></div><div><span className="is-after" style={{width:`${row.after/frequencyMax*100}%`}}/><em>{short(row.after)}</em></div></div></div>)}</div>{!frequencyRows.length&&<p>반환된 알람·ERROR 집계가 없어요.</p>}<p className="caption">공정당 관측 횟수 · 알람은 ACT~CLR 구간 기준</p></Card>
     <Card className="result-panel patch-panel patch-duration" role="region" aria-label="실제 패치 수행 시간"><header><h2 className="title-3">단계별 수행 시간</h2></header><div className="patch-table-scroll"><table className="sl-table"><thead><tr>{['항목','A 평균','B 평균','차이'].map(x=><th key={x}>{x}</th>)}</tr></thead><tbody>{result.steps.map((x,i)=><tr key={i}><th scope="row">{x.key} #{x.occurrence}<span>{x.recipe} · {x.process_type}</span></th><td>{n(x.before_ms)} ms</td><td>{n(x.after_ms)} ms</td><td className={`backend-patch-band is-${x.band}`}>{n(x.delta_ms)} ms{x.reason&&<span>{Object.hasOwn(reasons,x.reason)?reasons[x.reason]:x.reason}</span>}</td></tr>)}</tbody></table></div>{!result.steps.length&&<p>반환된 수행 시간 항목이 없어요.</p>}<p className="caption">A 기준 5%·10% 경계 · 계산 불가는 0으로 바꾸지 않아요.</p></Card>
    </div>
   </div>
  </>}
 </section></main>
}
