import { SherlogSelect } from '../../components/ui/select'
import { useEffect, useState, useSyncExternalStore } from 'react'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { ApiAnalysisCreate, ApiAnalysisResponse, ApiTimelineOverview, ApiCoverage } from '../../../../shared/api-types.ts'
import { Button } from '../../components/ui/button'
import { FollowupModel, classifications, purposes, activeAnalysis, type IncidentQuery } from './followupModel.ts'
import type { TimelineFilters } from './model.ts'
import { IncidentFeedback } from './IncidentFeedback'

const shown=(x:unknown)=>x===null||x===undefined?'미기록':String(x)

function TobyResult({response,onEvidence}:{response:ApiAnalysisResponse;onEvidence:(id:string)=>void}){
  const detail=response.toby
  if(!detail)return null
  const strength={high:'높음',medium:'중간',low:'낮음'}
  const relation={direct_log_link:'로그상 직접 연결',plausible:'관련 가능',linked_candidate:'연결 후보',not_established:'연결 근거 부족',unrelated:'관련 없음'}
  const recovery={recovered:'복구 관측',not_observed:'조사 구간에서 복구 미관측',unknown:'복구 여부 불명'}
  const link=(id:string,label:string)=>{const src=detail.sources.find(s=>s.event_id===id);return <Button variant="link" onClick={()=>onEvidence(id)}>{label} · {src?`${src.source_file}:${src.line_no}`:id}</Button>}
  return <section aria-label="Toby 원인 분석 결과">
    <h4>AI 원인 후보 · 물리적 원인 확정 아님</h4>
    {detail.primary_event_id&&link(detail.primary_event_id,'먼저 확인할 로그')}
    {detail.first_observed_signal_id&&link(detail.first_observed_signal_id,'최초 이상 관측')}
    {detail.last_observed_event_id&&link(detail.last_observed_event_id,'미종료 실행의 마지막 관측')}
    <h4>원인 후보 {detail.cause_candidates.length}개</h4><p>근거 강도는 원인일 확률을 뜻하지 않아요.</p>
    {detail.cause_candidates.map((c,i)=><div className="actual-evidence" key={`${c.lead_event_id}-${i}`}>
      <strong>후보 {i+1} · 근거 {strength[c.evidence_strength]}</strong><p>{c.description}</p><p>{relation[c.incident_relation]} · 물리적 원인 미확인</p>
      {link(c.lead_event_id,'후보 원문')}{c.supporting_event_ids.map(id=><span key={id}>{link(id,'지지 근거')}</span>)}{c.counter_event_ids.map(id=><span key={id}>{link(id,'반증·복구 근거')}</span>)}
    </div>)}
    {!detail.cause_candidates.length&&<p>현재 근거로 제시할 원인 후보가 없어요.</p>}
    <h4>관측 사실과 관련성</h4>{detail.findings.map((f,i)=><div key={`${f.event_id}-${i}`}><p>{f.description}</p><p>{relation[f.incident_relation]} · {recovery[f.recovery_status]}</p>{f.relation_reason&&<p>{f.relation_reason}</p>}{link(f.event_id,'관측 원문')}{f.evidence_event_ids.map(id=><span key={id}>{link(id,'근거')}</span>)}{(f.counter_event_ids??[]).map(id=><span key={`counter-${id}`}>{link(id,'반증·복구 근거')}</span>)}</div>)}
    <h4>한계</h4>{response.limitations.map((text,i)=><p key={i}>{text}</p>)}
    <p>정상 기준: {detail.baseline_id??'미적용'} · 물리적 원인 확인: {detail.physical_cause_confirmed?'모델이 확인했다고 판단함 · 근거 검토 필요':'확인 불가'}</p>
    <p>입력 {shown(response.usage.input_tokens)} / 출력 {shown(response.usage.output_tokens)} 토큰</p>
  </section>
}
export function Coverage({rows}:{rows:ApiCoverage[]}){return <details><summary>관측 품질 {rows.length}개 · 빈 결과는 정상 판정이 아니에요</summary>{rows.map(row=><p key={row.source_root}>{row.source_root} · {row.state} · {row.stats?`파싱 성공 ${row.stats.ok}, 부분 ${row.stats.partial}, 실패 ${row.stats.unparsed}`:'통계 미제공'}{row.issues.map((x,i)=><span key={i}> · {x.code}: {x.message}</span>)}</p>)}</details>}
function Status({load,retry}:{load:{loading:boolean;error:string};retry:()=>void}){return <>{load.loading&&<p role="status">조회 중…</p>}{load.error&&<div role="alert"><p>{load.error}</p><Button variant="outline" onClick={retry}>다시 조회</Button></div>}</>}
export function Incidents({api,jobId,onEvidence,onClear,onExecution}:{api:BackendApi;jobId:string;onEvidence:(id:string)=>void;onClear:()=>void;onExecution:(id:string)=>void}){
  const [model]=useState(()=>new FollowupModel(api,jobId)),s=useSyncExternalStore(model.subscribe,model.snapshot)
  const [query,setQuery]=useState<IncidentQuery>({}),[purpose,setPurpose]=useState<ApiAnalysisCreate['purpose']>('explanation'),[consent,setConsent]=useState(false)
  useEffect(()=>{void model.initialize();return model.dispose},[model])
  const incident=s.incident.data,a=s.analysis.data,response=a?.status==='completed'?a.response:null
  const choose=(id:string)=>{onClear();setConsent(false);void model.select(id)}
  return <section aria-label="실제 이상 분석" className="actual-followup">
    <form className="result-filter-row" onSubmit={e=>{e.preventDefault();onClear();setConsent(false);void model.list(query)}}>
      <label>사건의 실행 ID<input value={query.execution_id||''} disabled={s.working} onChange={e=>setQuery({...query,execution_id:e.target.value||undefined})}/></label>
      <label>코드 후보 종류<SherlogSelect disabled={s.working} value={query.candidate_type||''} onChange={e=>setQuery({...query,candidate_type:(e.target.value||undefined) as IncidentQuery['candidate_type']})}><option value="">전체</option>{['alarm','error','structure','duration','parameter'].map(x=><option key={x}>{x}</option>)}</SherlogSelect></label>
      <label>검증된 AI 분류<SherlogSelect disabled={s.working} value={query.classification||''} onChange={e=>setQuery({...query,classification:(e.target.value||undefined) as IncidentQuery['classification']})}><option value="">전체 · 미분류 포함</option>{Object.entries(classifications).map(([k,v])=><option key={k} value={k}>{v}</option>)}</SherlogSelect></label>
      <Button type="submit" variant="outline" disabled={s.working||s.incidents.loading}>사건 필터 적용</Button><Button variant="outline" disabled={s.working} onClick={()=>{setQuery({});onClear();setConsent(false);void model.list({})}}>사건 필터 초기화</Button>
    </form>
    <Status load={s.incidents} retry={()=>void model.list()}/>
    {s.incidents.data&&<><Coverage rows={s.incidents.data.coverage}/><p>현재 페이지 {s.incidents.data.items.length}개 · {s.incidents.data.page.provisional?'진행 중 잠정 목록':'저장 목록'} · 미분류 후보를 핵심 오류로 확정하지 않아요.</p></>}
    <div className={`actual-incident-grid${s.incidents.data&&!s.incidents.data.items.length?' is-empty':''}`}><div className="actual-incident-list" aria-label="사건 목록">{s.incidents.data?.items.map(x=><Button variant="outline" key={x.incident_id} disabled={s.working} aria-pressed={s.incidentId===x.incident_id} onClick={()=>choose(x.incident_id)}><strong>{x.title}</strong><span>코드 후보: {x.candidate_type} · {x.classification?classifications[x.classification]:'AI 미분류'}</span><span>{shown(x.start_ts)} · {shown(x.execution_id)}</span></Button>)}{s.incidents.data&&!s.incidents.data.items.length&&<p role="status">조건에 맞는 저장 사건이 없어요. 필터를 초기화하거나 관측 품질을 확인해 주세요. 사건이 없다고 정상으로 확정하지 않아요.</p>}
      <div className="result-toolbar"><Button variant="outline" disabled={s.working||s.incidents.loading||!s.incidents.data?.page.previous_cursor} onClick={()=>{onClear();void model.list(s.query,s.incidents.data!.page.previous_cursor!)}}>사건 이전 페이지</Button><Button variant="outline" disabled={s.working||s.incidents.loading||!s.incidents.data?.page.next_cursor} onClick={()=>{onClear();void model.list(s.query,s.incidents.data!.page.next_cursor!)}}>사건 다음 페이지</Button></div>
    </div><div className="actual-incident-detail"><Status load={s.incident} retry={()=>choose(s.incidentId)}/>{incident&&<>
      <h2>{incident.incident.title}</h2><p>코드 후보 {incident.incident.candidate_type} · AI 분류 {incident.incident.classification?classifications[incident.incident.classification]:'아직 없음'}</p><p>분류 출처 {shown(incident.incident.classification_analysis_id)} · 최신 요청 {shown(incident.latest_analysis_id)} · 두 ID는 다를 수 있어요.</p>
      {incident.incident.execution_id&&<Button variant="outline" disabled={s.working} onClick={()=>onExecution(incident.incident.execution_id!)}>관련 실행 상세</Button>}
      <details><summary>코드 수치 근거</summary><pre>{JSON.stringify(incident.incident.metrics,null,2)}</pre></details>
      <h3>역할별 저장 근거</h3>{incident.evidence.map((e,i)=><div className="actual-evidence" key={`${e.role}-${e.record.event.event_id}-${i}`}><strong>{e.role}</strong><p className="mono-2 actual-message">{e.record.event.message}</p><Button variant="link" onClick={()=>onEvidence(e.record.event.event_id)}>{e.record.event.source_file}:{e.record.event.line_no} · {shown(e.record.event.ts)}</Button></div>)}
      <IncidentFeedback key={incident.incident.incident_id} api={api} jobId={jobId} incidentId={incident.incident.incident_id}/>
      <h3>요청형 AI 분석</h3><p>기본 AI 제공자는 아직 없어요. 요청 실패를 성공으로 표시하지 않으며, 여기서 설정을 자동 변경하지 않아요.</p>
      <label>AI 요청 목적<SherlogSelect disabled={s.working} value={purpose} onChange={e=>{setConsent(false);setPurpose(e.target.value as ApiAnalysisCreate['purpose'])}}>{Object.entries(purposes).map(([k,v])=><option key={k} value={k}>{v}</option>)}</SherlogSelect></label>
      <label className="sl-check"><input type="checkbox" checked={consent} disabled={s.working} onChange={e=>setConsent(e.target.checked)}/>선택한 사건의 저장 근거를 AI 제공자에게 보내 분석을 요청하는 데 동의해요.</label>
      <Button variant="outline" disabled={!consent||s.working} onClick={()=>{setConsent(false);void model.mutate('create',purpose)}}>선택 사건 AI 분석 요청</Button>
      {s.actionError&&<p role="alert">{s.actionError}</p>}{s.notice&&<p role="status">{s.notice}</p>}{s.working&&<p role="status">요청 처리 중 · 화면을 떠나도 접수된 서버 작업은 계속될 수 있어요.</p>}
      <div className="result-toolbar"><Button variant="outline" disabled={s.working||s.analyses.loading} onClick={()=>void model.history()}>AI 이력 첫 페이지 조회</Button>{incident.latest_analysis_id&&<Button variant="outline" disabled={s.working} onClick={()=>void model.analysis(incident.latest_analysis_id!)}>최근 AI 요청 조회</Button>}</div>
      <Status load={s.analyses} retry={()=>void model.history()}/>{s.analyses.data?.items.map(x=><div key={x.analysis_id}><Button variant="link" disabled={s.working} onClick={()=>void model.analysis(x.analysis_id)}>{purposes[x.purpose]} · {x.status} · {x.requested_at}</Button><span>입력 {shown(x.usage.input_tokens)} / 출력 {shown(x.usage.output_tokens)} 토큰</span></div>)}
      {s.analyses.data&&!s.analyses.data.items.length&&<p>저장된 AI 요청이 없어요.</p>}<div className="result-toolbar">{(['previous_cursor','next_cursor'] as const).map((k,i)=><Button key={k} variant="outline" disabled={s.working||s.analyses.loading||!s.analyses.data?.page[k]} onClick={()=>void model.history(s.analyses.data!.page[k]!)}>AI 이력 {i?'다음':'이전'} 페이지</Button>)}</div>
      <Status load={s.analysis} retry={()=>void model.analysis()}/>{a&&<div className="actual-ai-response"><h3>AI 요청 {a.analysis_id} · {a.status}</h3><p>목적 {purposes[a.purpose]} · 모델 {shown(a.model)} · 프롬프트 {shown(a.prompt_version)} · {a.error_message}</p><Button variant="outline" disabled={s.working||s.analysis.loading} onClick={()=>void model.analysis()}>AI 상태 다시 조회</Button><Button variant="outline" disabled={s.working||!activeAnalysis(a)} onClick={()=>void model.mutate('cancel')}>AI 요청 취소</Button><details><summary>저장된 검증 보고서</summary><pre>{JSON.stringify(a.validation,null,2)}</pre></details>
        {response&&<><h4>AI 추정 · 원인 확정 아님</h4><p>{response.selection_reason}</p><p>분류 {response.classification?classifications[response.classification]:'설명 전용 · 분류 없음'}</p>{[ ['관측 사실',response.observed_facts],['예상 확인 지점',response.suspected_points] ].map(([title,lines])=><div key={String(title)}><h4>{String(title)}</h4>{(lines as typeof response.observed_facts).map((line,i)=><p key={i}>{line.text}{line.evidence_refs.map((ref,j)=><Button variant="link" key={j} onClick={()=>onEvidence(ref.event_id)}>근거 {j+1}</Button>)}</p>)}</div>)}<h4>선별 근거</h4>{response.selection_evidence_refs.map((ref,i)=><Button variant="link" key={i} onClick={()=>onEvidence(ref.event_id)}>선별 근거 {i+1}</Button>)}<h4>인용</h4>{response.evidence.map((e,i)=><Button variant="link" key={i} onClick={()=>onEvidence(e.event_id)}>{e.source_file}:{e.line_no} · {shown(e.ts)}</Button>)}<h4>한계</h4>{response.limitations.map((x,i)=><p key={i}>{x}</p>)}<h4>추가 확인 사항</h4>{response.next_checks.map((x,i)=><p key={i}>{x}</p>)}<p>입력 {shown(response.usage.input_tokens)} / 출력 {shown(response.usage.output_tokens)} 토큰</p></>}
      </div>}
    </>}</div></div>
  </section>
}

export function TimelineOverview({api,jobId,processId,filters,onRange}:{api:BackendApi;jobId:string;processId:string;filters:TimelineFilters;onRange:(filters:TimelineFilters)=>void}){
  const [state,setState]=useState<{data:ApiTimelineOverview|null;error:string;loading:boolean}>({data:null,error:'',loading:true}),[revision,setRevision]=useState(0)
  useEffect(()=>{let current=true;setState({data:null,error:'',loading:true});void api.getTimelineOverview({path:{job_id:jobId},query:{...filters,execution_id:processId}}).then(r=>{if(!current)return;if(!r.ok)throw Error(`분포 조회 실패 (${r.error.code})`);setState({data:r.data,error:'',loading:false})}).catch(()=>{if(current)setState({data:null,error:'분포를 조회하지 못했어요. 관측 0건으로 해석하지 않아요.',loading:false})});return()=>{current=false}},[api,jobId,processId,JSON.stringify(filters),revision])
  const data=state.data,max=Math.max(1,...(data?.bins.map(x=>x.events)||[]))
  return <section aria-label="실제 타임라인 미니맵"><h3>저장 이벤트 분포</h3><Status load={state} retry={()=>setRevision(x=>x+1)}/>{data&&<><p>{data.provisional?'진행 중 잠정 분포':'저장된 분포'} · 시각 미상 {data.untimed_count}개 · ERROR와 알람 수는 겹칠 수 있어요.</p><div className="actual-minimap">{data.bins.map((bin,i)=><button key={i} type="button" style={{height:`${Math.max(8,bin.events/max*100)}%`}} className={bin.errors?'is-error':''} title={`${bin.start}–${bin.end} · 이벤트 ${bin.events}, ERROR ${bin.errors}, 알람 ${bin.alarms}`} aria-label={`${bin.start}부터 ${bin.end} · 이벤트 ${bin.events}, ERROR ${bin.errors}, 알람 ${bin.alarms} · 구간 보기`} onClick={()=>onRange({...filters,start:bin.start,end:bin.end})}/>)}</div>{!data.bins.length&&<p>시각이 있는 선택 이벤트가 없어요.</p>}<Coverage rows={data.coverage}/><p className="caption">막대를 누르면 해당 구간으로 좁혀요. 전체 범위는 타임라인 필터 초기화로 복원해요.</p></>}</section>
}
