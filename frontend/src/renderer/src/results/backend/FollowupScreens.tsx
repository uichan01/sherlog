import { SherlogSelect } from '../../components/ui/select'
import { useEffect, useLayoutEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react'
import { RotateCcw } from 'lucide-react'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { ApiAlarmBin, ApiAnalysisCreate, ApiAnalysisResponse, ApiTimelineOverview, ApiCoverage } from '../../../../shared/api-types.ts'
import { Button } from '../../components/ui/button'
import { Badge } from '../../components/ui/badge'
import { Card } from '../../components/ui/card'
import { FollowupModel, classifications, purposes, activeAnalysis, type IncidentQuery } from './followupModel.ts'
import type { TimelineFilters } from './model.ts'
import { IncidentFeedback } from './IncidentFeedback'
import { AiAnalysisResult } from './AiAnalysisResult'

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
const candidateLabels:Record<string,string>={alarm:'알람 관련 후보',error:'오류 관련 후보',structure:'구조 이상 후보',duration:'시간 이상 후보',parameter:'값 이상 후보'}
const candidateLabel=(type:string,title:string)=>type==='error'&&/abort|중단|end function|end step/i.test(title)?'중단 관련 후보':candidateLabels[type]||'기타 후보'
const classificationEntries=[['unclassified','미분류 후보'],...Object.entries(classifications)] as const
const incidentTime=(value:string|null)=>value?.split('T').at(-1)?.replace('Z','')||'시각 미기록'
export function Incidents({api,jobId,alarmBins=[],onEvidence,onClear,onExecution,onTimeline}:{api:BackendApi;jobId:string;alarmBins?:ApiAlarmBin[];onEvidence:(id:string)=>void;onClear:()=>void;onExecution:(id:string)=>void;onTimeline:(id:string)=>void}){
  const [model]=useState(()=>new FollowupModel(api,jobId)),s=useSyncExternalStore(model.subscribe,model.snapshot)
  const [query,setQuery]=useState<IncidentQuery>({}),[purpose,setPurpose]=useState<ApiAnalysisCreate['purpose']>('explanation'),[consent,setConsent]=useState(false)
  const [search,setSearch]=useState(''),[selectedMinute,setSelectedMinute]=useState(''),[classification,setClassification]=useState('unclassified')
  const detailRef=useRef<HTMLDivElement>(null),[detailHeight,setDetailHeight]=useState<number|null>(null)
  useEffect(()=>{void model.initialize();return model.dispose},[model])
  useLayoutEffect(()=>{const node=detailRef.current;if(!node)return;const measure=()=>{const height=Math.ceil(node.getBoundingClientRect().height);setDetailHeight(height>0?height:null)};measure();const observer=new ResizeObserver(measure);observer.observe(node);return()=>observer.disconnect()},[])
  const incident=s.incident.data,a=s.analysis.data,response=a?.status==='completed'?a.response:null
  const choose=(id:string)=>{onClear();setConsent(false);void model.select(id)}
  const items=useMemo(()=>{const needle=search.trim().toLocaleLowerCase('ko-KR');return(s.incidents.data?.items||[]).filter(row=>{if(classification==='unclassified'&&row.classification!==null)return false;if(selectedMinute){const bin=alarmBins.find(item=>item.start===selectedMinute);if(bin&&(!row.start_ts||row.start_ts<bin.start||row.start_ts>=bin.end))return false}return !needle||`${row.title} ${row.execution_id||''} ${row.candidate_type}`.toLocaleLowerCase('ko-KR').includes(needle)})},[s.incidents.data,search,classification,selectedMinute,alarmBins])
  const counts=useMemo(()=>{const rows=s.incidents.data?.items||[];return{unclassified:rows.filter(row=>row.classification===null).length,...Object.fromEntries(Object.keys(classifications).map(key=>[key,rows.filter(row=>row.classification===key).length]))}as Record<string,number>},[s.incidents.data])
  useEffect(()=>{if(items.length&&!items.some(row=>row.incident_id===s.incidentId))choose(items[0].incident_id)},[items,s.incidentId])
  const maximum=Math.max(1,...alarmBins.map(bin=>bin.count))
  const applyQuery=(next:IncidentQuery)=>{setQuery(next);onClear();setConsent(false);void model.list(next)}
  const chooseClassification=(next:string)=>{setClassification(next);setSelectedMinute('');const nextQuery={...query};if(next==='unclassified')delete nextQuery.classification;else nextQuery.classification=next as NonNullable<IncidentQuery['classification']>;applyQuery(nextQuery)}
  const reset=()=>{setSearch('');setSelectedMinute('');setClassification('unclassified');applyQuery({})}
  return <section aria-label="실제 이상 분석" className="actual-followup">
    <Status load={s.incidents} retry={()=>void model.list()}/>
    {s.incidents.data&&<><p className="actual-anomaly-intro">{s.incidents.data.items.length}개 저장 후보 · 같은 실행의 실제 근거만 모으며 AI 최종 선별 전 후보는 확정 오류가 아니에요.</p>
      <Card className="actual-anomaly-histogram result-panel"><div className="result-panel-heading"><h2>알람 개수</h2><span className="caption">서버가 반환한 구간별 ACT 관측 · 후보 수와 다름</span></div>{alarmBins.length?<><div className="actual-anomaly-bars">{alarmBins.map(bin=><button type="button" key={bin.start} aria-pressed={selectedMinute===bin.start} aria-label={`${incidentTime(bin.start)} 알람 ${bin.count}개`} onClick={()=>{setSelectedMinute(value=>value===bin.start?'':bin.start);onClear()}}><span>{bin.count}</span><i style={{height:`${Math.max(8,bin.count/maximum*100)}%`}}/></button>)}</div><div className="actual-anomaly-chart-labels"><span>{incidentTime(alarmBins[0].start)}</span><span>막대를 선택하면 그 구간에 시작한 후보만 보여요.</span><span>{incidentTime(alarmBins.at(-1)!.start)}</span></div></>:<p className="result-empty">서버가 반환한 알람 구간이 없어요. 알람 0건으로 확정하지 않아요.</p>}</Card>
      <nav className="actual-anomaly-classifications" aria-label="AI 최종 분류 상태">{classificationEntries.map(([key,label])=><button type="button" key={key} aria-pressed={classification===key} onClick={()=>chooseClassification(key)}><strong>{label}</strong><span>{counts[key]??0}</span></button>)}<span>AI 미요청 · 0건 판정 아님</span></nav>
      <Card className="actual-anomaly-filters"><label>후보 종류<SherlogSelect disabled={s.working} value={query.candidate_type||''} onChange={e=>applyQuery({...query,candidate_type:(e.target.value||undefined) as IncidentQuery['candidate_type']})}><option value="">전체</option>{Object.entries(candidateLabels).map(([key,label])=><option key={key} value={key}>{label}</option>)}</SherlogSelect></label><input type="search" aria-label="이상 후보 검색" value={search} onChange={e=>setSearch(e.target.value)} placeholder="실행 ID·메시지 검색"/><Button variant="outline" disabled={s.working} onClick={reset}><RotateCcw size={16}/>필터 초기화</Button><strong>표시 {items.length}/{s.incidents.data.items.length}개</strong></Card>
    </>}
    <div className={`actual-incident-grid${s.incidents.data&&!items.length?' is-empty':''}`}><Card className="actual-incident-list" aria-label="사건 목록" style={detailHeight?{maxHeight:`${detailHeight}px`}:undefined}>{items.map(x=>{const selectedDetail=incident?.incident.incident_id===x.incident_id?incident:null;const process=selectedDetail?.evidence[0]?.record.event.process_type;return <button type="button" className={`is-${x.candidate_type}`} key={x.incident_id} disabled={s.working} aria-pressed={s.incidentId===x.incident_id} onClick={()=>choose(x.incident_id)}><div><Badge className="actual-candidate-badge" variant="outline">{x.classification?classifications[x.classification]:candidateLabel(x.candidate_type,x.title)}</Badge><time>{incidentTime(x.start_ts)}</time></div><strong>{x.title}</strong><span>{shown(x.execution_id)}{process?` · ${process}`:''}{selectedDetail?` · ${selectedDetail.evidence.length}개 실제 근거`:' · 실제 저장 후보'}</span></button>})}{s.incidents.data&&!items.length&&<p role="status" className="result-empty">조건에 맞는 저장 후보가 없어요. 필터를 초기화하거나 관측 품질을 확인해 주세요.</p>}
      <div className="result-toolbar actual-incident-pages"><Button variant="outline" disabled={s.working||s.incidents.loading||!s.incidents.data?.page.previous_cursor} onClick={()=>{onClear();void model.list(s.query,s.incidents.data!.page.previous_cursor!)}}>이전</Button><Button variant="outline" disabled={s.working||s.incidents.loading||!s.incidents.data?.page.next_cursor} onClick={()=>{onClear();void model.list(s.query,s.incidents.data!.page.next_cursor!)}}>다음</Button></div>
    </Card><Card ref={detailRef} className="actual-incident-detail" role="region" aria-label="선택 이상 후보 상세"><Status load={s.incident} retry={()=>choose(s.incidentId)}/>{incident&&<>
      <header className="actual-incident-heading"><h2>{incident.incident.title}</h2><Badge className={`actual-candidate-badge is-${incident.incident.candidate_type}`} variant="outline">{incident.incident.classification?classifications[incident.incident.classification]:'미분류'} · {candidateLabel(incident.incident.candidate_type,incident.incident.title)}</Badge></header>
      <dl className="actual-incident-facts"><dt>실행 영향</dt><dd>{shown(incident.incident.execution_id)}{incident.evidence[0]?.record.event.process_type?` · ${incident.evidence[0].record.event.process_type}`:''}</dd><dt>관측 범위</dt><dd>{shown(incident.incident.start_ts)} ~ {shown(incident.incident.end_ts)}</dd><dt>묶음 근거</dt><dd>동일한 실제 실행 · {incident.evidence.length}개 저장 근거</dd><dt>정상 기준</dt><dd>현재 사건 API에서 정상 기준 비교값 미제공</dd><dt>연결 범위</dt><dd>{[...new Set(incident.evidence.map(e=>e.record.event.submodule||e.record.event.log_type))].join(' · ')||'미기록'}</dd></dl>
      {response?<AiAnalysisResult analysis={a!} response={response} onEvidence={onEvidence} refreshing={s.working||s.analysis.loading} onRefresh={()=>void model.analysis()}/>:<section className="actual-anomaly-ai"><h3>AI 해석 · {a?purposes[a.purpose]:'미요청'}</h3><p>{a?`현재 서버 상태는 ${a.status}입니다. 완료 전 응답을 결과로 표시하지 않아요.`:'관측된 실제 저장 근거만 표시해요. AI 최종 분류와 예상 원인은 사용자가 요청할 때만 분석합니다.'}</p><div className="actual-anomaly-ai-controls"><SherlogSelect aria-label="AI 요청 목적" disabled={s.working} value={purpose} onChange={e=>{setConsent(false);setPurpose(e.target.value as ApiAnalysisCreate['purpose'])}}>{Object.entries(purposes).map(([k,v])=><option key={k} value={k}>{v}</option>)}</SherlogSelect><label className="sl-check"><input type="checkbox" checked={consent} disabled={s.working} onChange={e=>setConsent(e.target.checked)}/>저장 근거 전송 동의</label><Button disabled={!consent||s.working} onClick={()=>{setConsent(false);void model.mutate('create',purpose)}}>AI 해석 요청</Button>{a&&<Button variant="outline" disabled={s.working||s.analysis.loading} onClick={()=>void model.analysis()}>상태 다시 조회</Button>}</div></section>}
      {s.actionError&&<p role="alert">{s.actionError}</p>}{s.notice&&<p role="status">{s.notice}</p>}{s.working&&<p role="status">요청 처리 중 · 화면을 떠나도 접수된 서버 작업은 계속될 수 있어요.</p>}
      <div className="actual-anomaly-evidence-heading"><h3>묶인 기록 {incident.evidence.length}건</h3><span>파일·행·시각은 실제 저장 근거 · 인과관계 미확정</span></div><div className="actual-anomaly-evidence"><table className="sl-table"><thead><tr><th>파일·행</th><th>시각</th><th>출처</th><th>레벨</th><th>메시지</th></tr></thead><tbody>{incident.evidence.map((e,i)=><tr key={`${e.role}-${e.record.event.event_id}-${i}`} className={e.record.event.level==='ERROR'?'is-error':e.record.event.level==='WARN'?'is-warn':''}><td><Button variant="link" onClick={()=>onEvidence(e.record.event.event_id)}>{e.record.event.source_file}:{e.record.event.line_no}</Button></td><td>{incidentTime(e.record.event.ts||null)}</td><td>{e.record.event.submodule||e.record.event.log_type}</td><td>{shown(e.record.event.level)}</td><td>{e.record.event.message}</td></tr>)}</tbody></table></div>
      <div className="actual-anomaly-actions">{incident.evidence[0]&&<Button onClick={()=>onEvidence(incident.evidence[0].record.event.event_id)}>확인 지점 보기</Button>}{incident.incident.execution_id&&<Button variant="outline" disabled={s.working} onClick={()=>onTimeline(incident.incident.execution_id!)}>타임라인에서 보기</Button>}{incident.incident.execution_id&&<Button variant="outline" disabled={s.working} onClick={()=>onExecution(incident.incident.execution_id!)}>관련 실행 상세</Button>}</div><IncidentFeedback key={incident.incident.incident_id} api={api} jobId={jobId} incidentId={incident.incident.incident_id}/>
      <details className="actual-anomaly-meta"><summary>AI 요청 이력 및 코드 수치 근거</summary><pre>{JSON.stringify(incident.incident.metrics,null,2)}</pre><Status load={s.analyses} retry={()=>void model.history()}/>{s.analyses.data?.items.map(x=><div key={x.analysis_id}><Button variant="link" disabled={s.working} onClick={()=>void model.analysis(x.analysis_id)}>{purposes[x.purpose]} · {x.status} · {x.requested_at}</Button></div>)}{a&&!response&&activeAnalysis(a)&&<Button variant="outline" disabled={s.working} onClick={()=>void model.mutate('cancel')}>AI 요청 취소</Button>}</details>
    </>}</Card></div>
  </section>
}

export function TimelineOverview({api,jobId,processId,filters,onRange}:{api:BackendApi;jobId:string;processId:string;filters:TimelineFilters;onRange:(filters:TimelineFilters)=>void}){
  const [state,setState]=useState<{data:ApiTimelineOverview|null;error:string;loading:boolean}>({data:null,error:'',loading:true}),[revision,setRevision]=useState(0)
  useEffect(()=>{let current=true;setState({data:null,error:'',loading:true});void api.getTimelineOverview({path:{job_id:jobId},query:{...filters,execution_id:processId}}).then(r=>{if(!current)return;if(!r.ok)throw Error(`분포 조회 실패 (${r.error.code})`);setState({data:r.data,error:'',loading:false})}).catch(()=>{if(current)setState({data:null,error:'분포를 조회하지 못했어요. 관측 0건으로 해석하지 않아요.',loading:false})});return()=>{current=false}},[api,jobId,processId,JSON.stringify(filters),revision])
  const data=state.data,max=Math.max(1,...(data?.bins.map(x=>x.events)||[]))
  return <section aria-label="실제 타임라인 미니맵"><h3>저장 이벤트 분포</h3><Status load={state} retry={()=>setRevision(x=>x+1)}/>{data&&<><p>{data.provisional?'진행 중 잠정 분포':'저장된 분포'} · 시각 미상 {data.untimed_count}개 · ERROR와 알람 수는 겹칠 수 있어요.</p><div className="actual-minimap">{data.bins.map((bin,i)=><button key={i} type="button" style={{height:`${Math.max(8,bin.events/max*100)}%`}} className={bin.errors?'is-error':''} title={`${bin.start}–${bin.end} · 이벤트 ${bin.events}, ERROR ${bin.errors}, 알람 ${bin.alarms}`} aria-label={`${bin.start}부터 ${bin.end} · 이벤트 ${bin.events}, ERROR ${bin.errors}, 알람 ${bin.alarms} · 구간 보기`} onClick={()=>onRange({...filters,start:bin.start,end:bin.end})}/>)}</div>{!data.bins.length&&<p>시각이 있는 선택 이벤트가 없어요.</p>}<Coverage rows={data.coverage}/><p className="caption">막대를 누르면 해당 구간으로 좁혀요. 전체 범위는 타임라인 필터 초기화로 복원해요.</p></>}</section>
}
