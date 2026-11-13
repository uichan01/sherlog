import type { BackendApi, BackendResult } from '../../../../shared/backend.ts'
import {aiDiagnostic,apiAiDiagnostic,AiDiagnosticError,diagnosticText,type AiDiagnostic} from '../../ai-errors/diagnostics.ts'
import type { ApiIncidentDetail, ApiIncidentSummaryPage, ApiAnalysis, ApiAnalysisSummaryPage, ApiAnalysisCreate, ApiExecution, ApiParsedEvent, BackendOperations } from '../../../../shared/api-types.ts'
import { explainError } from '../../components/error-info.ts'

export type IncidentQuery = Omit<NonNullable<BackendOperations['listIncidents']['input']['query']>, 'limit' | 'cursor'>
export type FollowupApi = Pick<BackendApi, 'listIncidents' | 'getIncident' | 'listAnalyses' | 'getAnalysis' | 'createAnalysis' | 'cancelAnalysis'> & Partial<Pick<BackendApi, 'getExecution'>>
type Load<T> = {data:T|null;loading:boolean;error:string}
type Reads = {incidents:ApiIncidentSummaryPage;incident:ApiIncidentDetail;analyses:ApiAnalysisSummaryPage;analysis:ApiAnalysis}
// execution: the selected incident's execution, only for a readable label (-326)
type State = {[K in keyof Reads]:Load<Reads[K]>} & {query:IncidentQuery;incidentId:string;analysisId:string;working:boolean;actionError:string;actionDiagnostic:AiDiagnostic|null;notice:string;execution:ApiExecution|null;timelineProcess:Load<ApiExecution>}
const empty = <T>():Load<T> => ({data:null,loading:false,error:''})

export function hasIncompleteParsing(coverage: {state:string;stats:{partial:number;unparsed:number}|null}[]|undefined):boolean {
  return Boolean(coverage?.some(item=>item.state==='partial'||item.state==='unavailable'||
    (item.stats!==null&&(item.stats.partial>0||item.stats.unparsed>0))))
}

const messages:Record<string,string> = {AI_UNAVAILABLE:'AI 서버 응답 없음',JOB_NOT_READY:'분석 완료 후 요청 가능',INCIDENT_EVIDENCE_REQUIRED:'사건 원문 근거 없음',ANALYSIS_IN_PROGRESS:'같은 사건 AI 요청 진행 중',SOURCE_CHANGED:'근거 변경됨, 사건 다시 선택',TOKEN_BUDGET_EXCEEDED:'토큰 한도 초과',EVIDENCE_TOO_LARGE:'근거 크기 한도 초과',AI_TIMEOUT:'AI 응답 시간 초과',PURPOSE_NOT_SUPPORTED:'원인 설명만 지원',CURSOR_STALE:'목록 변경됨, 다시 조회'}
function value<T>(r:BackendResult<T>):T {if(r.ok)return r.data;const e=r.error;const info=apiAiDiagnostic(e,'analysis');if(info)throw new AiDiagnosticError(info);throw Error(explainError(e,messages[e.code],'요청 실패'))}
export function analysisDiagnostic(raw:string|null):AiDiagnostic {
  const code=raw?.split(':',1)[0]||''
  const known=aiDiagnostic(code)
  if(known&&code!=='AI_INPUT_INVALID')return known
  const input=raw?.startsWith('AI_INPUT_INVALID:')?raw.slice('AI_INPUT_INVALID:'.length).replace(/^ 로그의 필수 시각·소속 또는 사건 연결을 확인하지 못해 분석 입력을 만들 수 없습니다\.\s*/,''):''
  const detail=input.includes('INCIDENT_ANCHOR_NOT_CLASSIFIED:')?'AI 사건 후보로 분류 안 됨':input.includes('INCIDENT_ANCHOR_AMBIGUOUS:')?'여러 사건 후보에 연결됨':/timestamp|시각/i.test(input)?'근거 시각 확인 실패':/\bPM\b|모듈 소속/i.test(input)?'근거 PM 소속 확인 실패':/유일하게 연결하지 못|map uniquely/i.test(input)?'이전 분석에서 사건 연결 실패':'사건 근거 연결 실패'
  const message=code==='AI_INPUT_INVALID'?detail:'AI 분석 미완료'
  return {title:message,description:code==='AI_INPUT_INVALID'?detail:'저장된 AI 분석을 완료하지 못했습니다.',action:code==='AI_INPUT_INVALID'?'원문 시각·PM 소속과 파싱 프로파일을 확인하고 사건을 다시 분석하세요.':'오류 상세와 분석 ID를 전달해 실행 상태를 확인하세요.',stage:code==='AI_INPUT_INVALID'?'AI 사건 근거 구성':'AI 분석',code:code==='AI_INPUT_INVALID'?code:'UNKNOWN',notes:[]}
}
export function analysisFailure(raw:string|null):string {const info=analysisDiagnostic(raw);return `${diagnosticText(info)} (${info.code})`}
export const classifications = {core_error:'핵심 오류',anomaly:'특이사항',related_alarm:'관련 알람',reference_alarm:'참고 알람'}
export const purposes = {selection:'중요도 선별',explanation:'설명',selection_and_explanation:'선별 및 설명'}
export const activeAnalysis = (row:ApiAnalysis|null) => row?.status==='queued'||row?.status==='running'
export const analysisStatus:Record<ApiAnalysis['status'],string> = {queued:'대기',running:'분석 중',completed:'완료',failed:'실패',cancelled:'취소됨'}
// the type prefix ('alarm: ', 'error: '...) repeats the candidate badge
// Alarm minutes closer than one of `slots` equal parts of the span share a bar, so bars never overlap (-326)
export function alarmBars<T extends {start:string;end:string;count:number}>(bins:T[], slots:number):T[] {
  if(!bins.length)return []
  const span=Math.max(1,Date.parse(bins.at(-1)!.end)-Date.parse(bins[0].start)),out:T[]=[]
  for(const bin of bins){const last=out.at(-1);if(last&&(Date.parse(bin.start)-Date.parse(last.start))*slots<span)out[out.length-1]={...last,end:bin.end,count:last.count+bin.count};else out.push({...bin})}
  return out
}
export const incidentTitle = (title:string) => title.replace(/^(alarm|error|structure|duration|parameter):\s*/i,'')
const logTypes:Record<string,string> = {alarm:'알람 로그',sequence:'Sequence',submodule:'Submodule'}
export const sourceLabel = (event:Pick<ApiParsedEvent,'submodule'|'log_type'>) => event.submodule||logTypes[event.log_type]||event.log_type
// time order; at the same time file·line order keeps a sequence line next to its module line. Unknown time goes last
export const byTime = <T extends {record:{event:Pick<ApiParsedEvent,'ts'|'source_file'|'line_no'>}}>(rows:T[]) => [...rows].sort((a,b)=>{const x=a.record.event,y=b.record.event;return (x.ts===null)===(y.ts===null)?(x.ts??'').localeCompare(y.ts??'')||x.source_file.localeCompare(y.source_file)||x.line_no-y.line_no:x.ts===null?1:-1})
const metricNames:Record<string,string> = {'alarm.act_count':'알람 발생 수','alarm.active_duration':'알람 지속 시간','alarm.window_count':'같은 시간대 알람 수','error.count':'ERROR 줄 수','execution.duration':'실행 시간','execution.silence':'마지막 기록 뒤 공백','post.count':'POST 수','repeat.count':'반복 수'}
const nullReasons:Record<string,string> = {alarm_not_observed:'알람 로그 없음',end_not_recorded:'끝 기록 없음',unknown_time:'시각 미상'}
// incident.metrics.items as [이름, 값]; rule ids and selection tiers stay off the screen (-326)
export function metricRows(metrics:Record<string,unknown>):[string,string][]{
  const items=Array.isArray(metrics.items)?metrics.items:[]
  return items.flatMap((item):[string,string][]=>{if(!item||typeof item!=='object')return [];const {metric_key:key,value,unit,null_reason:reason}=item as Record<string,unknown>;if(typeof key!=='string')return []
    const name=metricNames[key]??key,number=(n:number)=>n.toLocaleString('ko-KR',{maximumFractionDigits:3})
    if(typeof value!=='number')return [[name,typeof reason==='string'?nullReasons[reason]??'값 없음':'—']]
    return [[name,unit==='ms'?`${number(value/1000)}초`:unit==='count'?`${number(value)}건`:`${number(value)}${typeof unit==='string'&&unit?` ${unit}`:''}`]]})
}
const executionKinds:Record<ApiExecution['execution_type'],string> = {process:'공정',step:'Step',function:'Function',subfunction:'Subfunction'}
// process key (LOT_PJ@time) first, else type·name; never the internal execution id
export function executionLabel(row:ApiExecution|null){if(!row)return null;const key=row.attributes.process_key,recipe=row.attributes.recipe
  if(row.execution_type==='process')return [key.state==='confirmed'?key.value:null,row.process_type,recipe.state==='confirmed'?recipe.value:null].filter(Boolean).join(' · ')||'공정'
  if(row.execution_type==='step')return [row.step_no!==null?`Step ${row.step_no}`:'Step',row.name].filter(Boolean).join(' ')
  return [executionKinds[row.execution_type],row.name].filter(Boolean).join(' ')}
export class FollowupModel {
  private state:State={incidents:empty(),incident:empty(),analyses:empty(),analysis:empty(),query:{},incidentId:'',analysisId:'',working:false,actionError:'',actionDiagnostic:null,notice:'',execution:null,timelineProcess:empty()}
  private serial:Record<keyof Reads,number>={incidents:0,incident:0,analyses:0,analysis:0}
  private epoch=0
  private disposed=false
  private pollTimer:ReturnType<typeof setTimeout>|undefined
  private autoPoll:boolean
  private pollMs:number
  private pollFailures=0
  private listeners=new Set<()=>void>()
  private api:FollowupApi
  readonly jobId:string
  constructor(api:FollowupApi,jobId:string,autoPoll=true,pollMs=1500){this.api=api;this.jobId=jobId;this.autoPoll=autoPoll;this.pollMs=pollMs}
  snapshot=()=>this.state
  initialize(query:IncidentQuery={}){this.disposed=false;this.patch({working:false});return this.list(query)}


  private async readExecution(id:string,epoch:number){
    const current=()=>epoch===this.epoch&&!this.disposed
    this.patch({timelineProcess:{data:null,loading:true,error:''}})
    try{
      if(!this.api.getExecution)throw Error('실행 정보 조회 실패')
      const visited=new Set<string>()
      let next:string|null=id
      while(next){
        if(!current())return
        if(visited.has(next)||visited.size>=32)throw Error('상위 공정 확인 불가')
        visited.add(next)
        const r=await this.api.getExecution({path:{job_id:this.jobId,execution_id:next}})
        if(!current())return
        if(!r.ok)throw Error('상위 공정 조회 실패')
        const row=r.data
        if(row.job_id!==this.jobId||row.execution_id!==next)throw Error('실행 정보 불일치')
        if(next===id)this.patch({execution:structuredClone(row)})
        if(row.execution_type==='process'){
          this.patch({timelineProcess:{data:structuredClone(row),loading:false,error:''}})
          return
        }
        next=row.parent_execution_id
      }
      throw Error('공정 미연결 독립 실행')
    }catch(error){if(current())this.patch({timelineProcess:{data:null,loading:false,error:error instanceof Error?error.message:'상위 공정 조회 실패'}})}
  }
  subscribe=(fn:()=>void)=>{this.listeners.add(fn);return()=>{this.listeners.delete(fn)}}
  private patch(change:Partial<State>){if(!this.disposed){if('actionError' in change&&!('actionDiagnostic' in change))change={...change,actionDiagnostic:null};this.state={...this.state,...change};this.listeners.forEach(fn=>fn())}}
  private stopPoll(){if(this.pollTimer)clearTimeout(this.pollTimer);this.pollTimer=undefined}
  private schedulePoll(){this.stopPoll();if(this.autoPoll&&!this.disposed&&activeAnalysis(this.state.analysis.data)&&!this.state.analysis.loading&&!this.state.analysis.error)this.pollTimer=setTimeout(()=>void this.analysis(),this.pollMs)}
  private clear(...keys:(keyof Reads)[]){if(keys.includes('analysis')){this.stopPoll();this.pollFailures=0}for(const key of keys){this.serial[key]++;this.patch({[key]:empty()} as Partial<State>)}}
  private async read<K extends keyof Reads>(key:K,request:()=>Promise<BackendResult<Reads[K]>>,validate:(x:Reads[K])=>void){const n=++this.serial[key];this.patch({[key]:{data:null,loading:true,error:''}} as Partial<State>);try{const data=value(await request());if(n!==this.serial[key]||this.disposed)return;validate(data);this.patch({[key]:{data:structuredClone(data),loading:false,error:''}} as Partial<State>);return data}catch(e){if(n===this.serial[key])this.patch({[key]:{data:null,loading:false,error:e instanceof Error?e.message:'조회 실패'}} as Partial<State>)}}
  list(query:IncidentQuery=this.state.query,cursor?:string){query=Object.fromEntries(Object.entries(query).filter(([,value])=>value!==undefined)) as IncidentQuery;if(this.state.working)return;this.epoch++;this.clear('incident','analyses','analysis');this.patch({query:structuredClone(query),incidentId:'',analysisId:'',actionError:'',notice:'',execution:null,timelineProcess:empty()});return this.read('incidents',()=>this.api.listIncidents({path:{job_id:this.jobId},query:{...query,limit:100,...(cursor?{cursor}:{})}}),page=>{if(new Set(page.items.map(x=>x.incident_id)).size!==page.items.length||page.items.some(x=>x.job_id!==this.jobId||query.candidate_type&&x.candidate_type!==query.candidate_type||query.classification&&(query.classification==='unclassified'?x.classification!==null:x.classification!==query.classification)))throw Error('사건 목록의 작업·필터 불일치')})}
  async select(id:string){if(this.state.working)return;this.epoch++;this.clear('analyses','analysis');this.patch({incidentId:id,analysisId:'',actionError:'',notice:'',execution:null,timelineProcess:empty()});const epoch=this.epoch;const data=await this.read('incident',()=>this.api.getIncident({path:{job_id:this.jobId,incident_id:id}}),x=>{if(x.incident.job_id!==this.jobId||x.incident.incident_id!==id||!x.evidence.length||x.evidence.some(e=>e.record.job_id!==this.jobId))throw Error('사건과 근거의 작업 정보 불일치')});if(data?.incident.execution_id)void this.readExecution(data.incident.execution_id,epoch);else if(data&&epoch===this.epoch)this.patch({timelineProcess:{data:null,loading:false,error:'공정 미연결 기록'}});if(data&&this.state.incidentId===id)await this.history()}
  async history(cursor?:string){const id=this.state.incidentId;if(!id)return;const page=await this.read('analyses',()=>this.api.listAnalyses({path:{job_id:this.jobId,incident_id:id},query:{limit:100,...(cursor?{cursor}:{})}}),page=>{if(new Set(page.items.map(x=>x.analysis_id)).size!==page.items.length||page.items.some(x=>x.job_id!==this.jobId||x.incident_id!==id))throw Error('다른 사건의 AI 이력')});if(page&&!cursor&&this.state.incidentId===id&&!this.state.analysisId){const latest=page.items.find(row=>row.purpose==='explanation');if(latest)await this.analysis(latest.analysis_id)}return page}
  async analysis(id=this.state.analysisId){
    if(!id||this.disposed)return
    this.stopPoll()
    const incident=this.state.incidentId,previous=id===this.state.analysisId?this.state.analysis.data:null,n=++this.serial.analysis
    this.patch({analysisId:id,analysis:{data:previous,loading:true,error:''}})
    try{
      const data=value(await this.api.getAnalysis({path:{job_id:this.jobId,analysis_id:id}}))
      if(n!==this.serial.analysis||this.disposed||incident!==this.state.incidentId||id!==this.state.analysisId)return
      this.validateAnalysis(data,incident,id)
      this.pollFailures=0
      this.patch({analysis:{data:structuredClone(data),loading:false,error:''}})
      this.schedulePoll()
      return data
    }catch(e){if(n===this.serial.analysis&&!this.disposed&&id===this.state.analysisId){
      this.patch({analysis:{data:previous,loading:false,error:e instanceof Error?e.message:'AI 상태 조회 실패'}})
      if(this.autoPoll&&activeAnalysis(previous)&&this.pollFailures<3){
        this.pollFailures++
        this.pollTimer=setTimeout(()=>void this.analysis(id),this.pollMs*2**this.pollFailures)
      }
    }}
  }
  private validateAnalysis(x:ApiAnalysis,incident:string,id?:string){
    if(x.job_id!==this.jobId||x.incident_id!==incident||id&&x.analysis_id!==id)throw Error('다른 사건의 AI 응답')
    if(x.status!=='completed'&&x.response!==null)throw Error('미완료 AI 응답 · 표시 안 함')
    if(x.status!=='completed')return
    const r=x.response
    if(!r)throw Error('검증 미완료 AI 결과 · 표시 안 함')
    if(r.engine==='toby'){
      const t=r.toby
      if(x.purpose!=='explanation'||!t||x.validation.evidence_version!=='toby-v1'||['schema','citations','roles','sources'].some(k=>x.validation[k]!=='passed'))throw Error('Toby 근거 검증 미완료')
      const known=new Set(t.sources.map(e=>e.event_id))
      const ids=[t.primary_event_id,t.first_observed_signal_id,t.last_observed_event_id,...t.abort_observation_event_ids,...t.parallel_context_event_ids,...t.findings.flatMap(f=>[f.event_id,...f.evidence_event_ids,...(f.counter_event_ids??[])]),...t.cause_candidates.flatMap(c=>[c.lead_event_id,...c.supporting_event_ids,...c.counter_event_ids]),...(t.parallel_assessments??[]).flatMap(a=>[...a.signal_event_ids,...a.supporting_event_ids,...a.counter_event_ids])]
      if (t.selected_observation) {
        ids.push(...t.selected_observation.evidence_event_ids,
          ...t.selected_observation.metrics.flatMap(m=>m.evidence_event_ids),
          ...t.selected_observation.explanations.flatMap(e=>[...e.supporting_event_ids,...e.counter_event_ids]))
      }
      if(t.sources.some(e=>e.job_id!==this.jobId)||ids.some(v=>v!==null&&!known.has(v)))throw Error('Toby 결과와 원문 근거 불일치')
      if(t.last_observed_event_id!==null&&!['OPEN_AT_CAPTURE_END','END_NOT_RECORDED'].includes(t.incident_kind))throw Error('종료된 사건의 마지막 관측 위치 오류')
      return
    }
    if(['schema','citations','numbers','claims'].some(key=>x.validation[key]!=='passed')||x.validation.evidence_version!=='evidence-v1')throw Error('검증 미완료 AI 결과 · 표시 안 함')
    if(r.evidence.some(e=>e.job_id!==this.jobId)||[...r.observed_facts,...r.suspected_points,{text:'',evidence_refs:r.selection_evidence_refs}].some(t=>t.evidence_refs.some(e=>e.job_id!==this.jobId||!r.evidence.some(c=>c.job_id===e.job_id&&c.event_id===e.event_id))))throw Error('AI 문장 근거 불일치')
  }

  async mutate(kind:'create'|'cancel',purpose:ApiAnalysisCreate['purpose']='explanation'){
    if(this.state.working||!this.state.incident.data||kind==='cancel'&&!activeAnalysis(this.state.analysis.data))return
    this.stopPoll()
    const epoch=this.epoch,id=this.state.incidentId,analysisId=this.state.analysisId;this.patch({working:true,actionError:'',notice:''})
    try{const r=kind==='create'?await this.api.createAnalysis({path:{job_id:this.jobId,incident_id:id},body:{purpose}}):await this.api.cancelAnalysis({path:{job_id:this.jobId,analysis_id:analysisId}});const data=value(r);if(epoch!==this.epoch||this.disposed)return;this.validateAnalysis(data,id,kind==='cancel'?analysisId:undefined);this.clear('analysis');this.patch({analysisId:data.analysis_id,analysis:{data:structuredClone(data),loading:false,error:''},notice:kind==='create'?'':activeAnalysis(data)?'취소 접수됨':`AI ${analysisStatus[data.status]}`});this.schedulePoll();await this.history()}
    catch(e){if(epoch===this.epoch)this.patch({actionError:e instanceof Error?e.message:'AI 요청 실패',actionDiagnostic:e instanceof AiDiagnosticError?e.diagnostic:null})}finally{if(epoch===this.epoch){this.patch({working:false});this.schedulePoll()}}
  }
  dispose=()=>{this.stopPoll();this.disposed=true;this.epoch++;for(const key of Object.keys(this.serial) as (keyof Reads)[])this.serial[key]++}
}
