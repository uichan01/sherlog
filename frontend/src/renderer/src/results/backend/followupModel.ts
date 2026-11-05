import type { BackendApi, BackendResult } from '../../../../shared/backend.ts'
import type { ApiIncidentDetail, ApiIncidentSummaryPage, ApiAnalysis, ApiAnalysisSummaryPage, ApiAnalysisCreate, BackendOperations } from '../../../../shared/api-types.ts'

export type IncidentQuery = Omit<NonNullable<BackendOperations['listIncidents']['input']['query']>, 'limit' | 'cursor'>
export type FollowupApi = Pick<BackendApi, 'listIncidents' | 'getIncident' | 'listAnalyses' | 'getAnalysis' | 'createAnalysis' | 'cancelAnalysis'>
type Load<T> = {data:T|null;loading:boolean;error:string}
type Reads = {incidents:ApiIncidentSummaryPage;incident:ApiIncidentDetail;analyses:ApiAnalysisSummaryPage;analysis:ApiAnalysis}
type State = {[K in keyof Reads]:Load<Reads[K]>} & {query:IncidentQuery;incidentId:string;analysisId:string;working:boolean;actionError:string;notice:string}
const empty = <T>():Load<T> => ({data:null,loading:false,error:''})
const messages:Record<string,string> = {AI_UNAVAILABLE:'AI 제공자가 연결되지 않았어요. 실제 AI 호출은 수행되지 않았어요.',AI_DISABLED:'분석 설정에서 AI 사용을 명시적으로 허용해야 해요.',JOB_NOT_READY:'종료된 full 분석 작업에서만 AI를 요청할 수 있어요.',INCIDENT_EVIDENCE_REQUIRED:'AI에 전달할 저장 근거가 없어요.',ANALYSIS_IN_PROGRESS:'같은 목적의 AI 요청이 이미 진행 중이에요. 이력을 새로 조회해 주세요.',SOURCE_CHANGED:'근거가 변경됐어요. 사건을 다시 조회한 뒤 요청해 주세요.',TOKEN_BUDGET_EXCEEDED:'입력 토큰 한도를 초과했어요.',EVIDENCE_TOO_LARGE:'근거 크기 한도를 초과했어요.',AI_TIMEOUT:'AI 제공자 응답 시간이 초과됐어요.',CURSOR_STALE:'목록이 바뀌었어요. 첫 페이지를 다시 조회해 주세요.'}
function value<T>(r:BackendResult<T>):T {if(r.ok)return r.data;throw Error(messages[r.error.code] || `요청 실패 (${r.error.code})`)}
export const classifications = {core_error:'핵심 오류',anomaly:'특이사항',related_alarm:'관련 알람',reference_alarm:'참고 알람'}
export const purposes = {selection:'중요도 선별',explanation:'설명',selection_and_explanation:'선별 및 설명'}
export const activeAnalysis = (row:ApiAnalysis|null) => row?.status==='queued'||row?.status==='running'
export class FollowupModel {
  private state:State={incidents:empty(),incident:empty(),analyses:empty(),analysis:empty(),query:{},incidentId:'',analysisId:'',working:false,actionError:'',notice:''}
  private serial:Record<keyof Reads,number>={incidents:0,incident:0,analyses:0,analysis:0}
  private epoch=0
  private disposed=false
  private pollTimer:ReturnType<typeof setTimeout>|undefined
  private autoPoll:boolean
  private pollMs:number
  private listeners=new Set<()=>void>()
  private api:FollowupApi
  readonly jobId:string
  constructor(api:FollowupApi,jobId:string,autoPoll=true,pollMs=1500){this.api=api;this.jobId=jobId;this.autoPoll=autoPoll;this.pollMs=pollMs}
  snapshot=()=>this.state
  initialize(){this.disposed=false;this.patch({working:false});return this.list()}
  subscribe=(fn:()=>void)=>{this.listeners.add(fn);return()=>{this.listeners.delete(fn)}}
  private patch(change:Partial<State>){if(!this.disposed){this.state={...this.state,...change};this.listeners.forEach(fn=>fn())}}
  private stopPoll(){if(this.pollTimer)clearTimeout(this.pollTimer);this.pollTimer=undefined}
  private schedulePoll(){this.stopPoll();if(this.autoPoll&&!this.disposed&&activeAnalysis(this.state.analysis.data)&&!this.state.analysis.loading&&!this.state.analysis.error)this.pollTimer=setTimeout(()=>void this.analysis(),this.pollMs)}
  private clear(...keys:(keyof Reads)[]){if(keys.includes('analysis'))this.stopPoll();for(const key of keys){this.serial[key]++;this.patch({[key]:empty()} as Partial<State>)}}
  private async read<K extends keyof Reads>(key:K,request:()=>Promise<BackendResult<Reads[K]>>,validate:(x:Reads[K])=>void){const n=++this.serial[key];this.patch({[key]:{data:null,loading:true,error:''}} as Partial<State>);try{const data=value(await request());if(n!==this.serial[key]||this.disposed)return;validate(data);this.patch({[key]:{data:structuredClone(data),loading:false,error:''}} as Partial<State>);return data}catch(e){if(n===this.serial[key])this.patch({[key]:{data:null,loading:false,error:e instanceof Error?e.message:'조회 실패'}} as Partial<State>)}}
  list(query:IncidentQuery=this.state.query,cursor?:string){query=Object.fromEntries(Object.entries(query).filter(([,value])=>value!==undefined)) as IncidentQuery;if(this.state.working)return;this.epoch++;this.clear('incident','analyses','analysis');this.patch({query:structuredClone(query),incidentId:'',analysisId:'',actionError:'',notice:''});return this.read('incidents',()=>this.api.listIncidents({path:{job_id:this.jobId},query:{...query,limit:100,...(cursor?{cursor}:{})}}),page=>{if(new Set(page.items.map(x=>x.incident_id)).size!==page.items.length||page.items.some(x=>x.job_id!==this.jobId||query.execution_id&&x.execution_id!==query.execution_id||query.candidate_type&&x.candidate_type!==query.candidate_type||query.classification&&x.classification!==query.classification))throw Error('사건 목록의 작업·필터가 달라요.')})}
  async select(id:string){if(this.state.working)return;this.epoch++;this.clear('analyses','analysis');this.patch({incidentId:id,analysisId:'',actionError:'',notice:''});const data=await this.read('incident',()=>this.api.getIncident({path:{job_id:this.jobId,incident_id:id}}),x=>{if(x.incident.job_id!==this.jobId||x.incident.incident_id!==id||!x.evidence.length||x.evidence.some(e=>e.record.job_id!==this.jobId))throw Error('사건과 근거의 작업 정보가 달라요.')});if(data&&this.state.incidentId===id)await this.history()}
  async history(cursor?:string){const id=this.state.incidentId;if(!id)return;const page=await this.read('analyses',()=>this.api.listAnalyses({path:{job_id:this.jobId,incident_id:id},query:{limit:100,...(cursor?{cursor}:{})}}),page=>{if(new Set(page.items.map(x=>x.analysis_id)).size!==page.items.length||page.items.some(x=>x.job_id!==this.jobId||x.incident_id!==id))throw Error('다른 사건의 AI 이력이에요.')});if(page&&!cursor&&this.state.incidentId===id&&!this.state.analysisId){const latest=page.items.find(row=>row.purpose==='explanation');if(latest)await this.analysis(latest.analysis_id)}return page}
  async analysis(id=this.state.analysisId){
    if(!id||this.disposed)return
    this.stopPoll()
    const incident=this.state.incidentId,previous=id===this.state.analysisId?this.state.analysis.data:null,n=++this.serial.analysis
    this.patch({analysisId:id,analysis:{data:previous,loading:true,error:''}})
    try{
      const data=value(await this.api.getAnalysis({path:{job_id:this.jobId,analysis_id:id}}))
      if(n!==this.serial.analysis||this.disposed||incident!==this.state.incidentId||id!==this.state.analysisId)return
      this.validateAnalysis(data,incident,id)
      this.patch({analysis:{data:structuredClone(data),loading:false,error:''}})
      this.schedulePoll()
      return data
    }catch(e){if(n===this.serial.analysis&&!this.disposed&&id===this.state.analysisId)this.patch({analysis:{data:previous,loading:false,error:e instanceof Error?e.message:'AI 상태 조회 실패'}})}
  }
  private validateAnalysis(x:ApiAnalysis,incident:string,id?:string){
    if(x.job_id!==this.jobId||x.incident_id!==incident||id&&x.analysis_id!==id)throw Error('다른 사건의 AI 응답이에요.')
    if(x.status!=='completed'&&x.response!==null)throw Error('미완료 AI 응답은 표시할 수 없어요.')
    if(x.status!=='completed')return
    const r=x.response
    if(!r)throw Error('검증 완료되지 않은 AI 결과는 표시할 수 없어요.')
    if(r.engine==='toby'){
      const t=r.toby
      if(x.purpose!=='explanation'||!t||x.validation.evidence_version!=='toby-v1'||['schema','citations','roles','sources'].some(k=>x.validation[k]!=='passed'))throw Error('Toby 근거 검증이 완료되지 않았어요.')
      const known=new Set(t.sources.map(e=>e.event_id))
      const ids=[t.primary_event_id,t.first_observed_signal_id,t.last_observed_event_id,...t.abort_observation_event_ids,...t.parallel_context_event_ids,...t.findings.flatMap(f=>[f.event_id,...f.evidence_event_ids,...(f.counter_event_ids??[])]),...t.cause_candidates.flatMap(c=>[c.lead_event_id,...c.supporting_event_ids,...c.counter_event_ids]),...(t.parallel_assessments??[]).flatMap(a=>[...a.signal_event_ids,...a.supporting_event_ids,...a.counter_event_ids])]
      if(t.sources.some(e=>e.job_id!==this.jobId)||ids.some(v=>v!==null&&!known.has(v)))throw Error('Toby 결과와 원문 근거가 달라요.')
      if(t.last_observed_event_id!==null&&!['OPEN_AT_CAPTURE_END','END_NOT_RECORDED'].includes(t.incident_kind))throw Error('종료된 사건의 마지막 관측 위치가 잘못되었어요.')
      return
    }
    if(['schema','citations','numbers','claims'].some(key=>x.validation[key]!=='passed')||x.validation.evidence_version!=='evidence-v1')throw Error('검증 완료되지 않은 AI 결과는 표시할 수 없어요.')
    if(r.evidence.some(e=>e.job_id!==this.jobId)||[...r.observed_facts,...r.suspected_points,{text:'',evidence_refs:r.selection_evidence_refs}].some(t=>t.evidence_refs.some(e=>e.job_id!==this.jobId||!r.evidence.some(c=>c.job_id===e.job_id&&c.event_id===e.event_id))))throw Error('작업 또는 인용 목록과 AI 문장 근거가 달라요.')
  }

  async mutate(kind:'create'|'cancel',purpose:ApiAnalysisCreate['purpose']='explanation'){
    if(this.state.working||!this.state.incident.data||kind==='cancel'&&!activeAnalysis(this.state.analysis.data))return
    this.stopPoll()
    const epoch=this.epoch,id=this.state.incidentId,analysisId=this.state.analysisId;this.patch({working:true,actionError:'',notice:''})
    try{const r=kind==='create'?await this.api.createAnalysis({path:{job_id:this.jobId,incident_id:id},body:{purpose}}):await this.api.cancelAnalysis({path:{job_id:this.jobId,analysis_id:analysisId}});const data=value(r);if(epoch!==this.epoch||this.disposed)return;this.validateAnalysis(data,id,kind==='cancel'?analysisId:undefined);this.clear('analysis');this.patch({analysisId:data.analysis_id,analysis:{data:structuredClone(data),loading:false,error:''},notice:kind==='create'?'AI 요청을 접수했어요. 완료될 때까지 자동으로 확인해요.':activeAnalysis(data)?'취소를 접수했어요. 최종 상태를 자동으로 확인해요.':`서버 최종 상태: ${data.status}`});this.schedulePoll();await this.history()}
    catch(e){if(epoch===this.epoch)this.patch({actionError:e instanceof Error?e.message:'AI 요청 실패'})}finally{if(epoch===this.epoch){this.patch({working:false});this.schedulePoll()}}
  }
  dispose=()=>{this.stopPoll();this.disposed=true;this.epoch++;for(const key of Object.keys(this.serial) as (keyof Reads)[])this.serial[key]++}
}
