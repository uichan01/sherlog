import type { BackendApi, BackendResult } from '../../../../shared/backend.ts'
import type { ApiJobProgress, ApiJobSummary, ApiExecution, ApiExecutionPage, ApiTimeline, ApiEventDetail, ApiEventRecord, ApiSourceExcerpt, BackendOperations } from '../../../../shared/api-types.ts'
import { explainError } from '../../components/error-info.ts'

export type ResultApi=Pick<BackendApi,'getJobSummary'|'listExecutions'|'getExecution'|'getTimeline'|'getEvent'|'getSource'>
export type WaferTile='all'|'stopped'|'warning'|'normal'
const tileStates={stopped:'interrupted',warning:'attention',normal:'clear'} as const
// -582: a wafer tile shows the rows of the wafers it counted (BE wafer_states), not a guess from one row's end/pairing status.
// A row with no wafer (an unlinked POST or PROC) is in no tile, so it shows only under 'all'.
export const inWaferTile=(row:Pick<ApiExecution,'wafer_run_id'>,tile:WaferTile,states:ApiJobSummary['wafer_states']|undefined)=>
  tile==='all'||(row.wafer_run_id!==null&&states?.[row.wafer_run_id]===tileStates[tile])
export type ExecutionQuery=NonNullable<BackendOperations['listExecutions']['input']['query']>
export type TimelineFilters=Omit<BackendOperations['getTimeline']['input']['query'],'execution_id'|'cursor'|'anchor_event_id'|'limit'>
interface Reads {summary:ApiJobSummary;executions:ApiExecutionPage;detail:ApiExecution;children:ApiExecutionPage;timeline:ApiTimeline;event:ApiEventDetail;source:ApiSourceExcerpt}
interface Load<T>{data:T|null;loading:boolean;error:string}
type Slots={[K in keyof Reads]:Load<Reads[K]>}
type View='list'|'detail'|'timeline'|'incidents'
// -319: screens the user came through, so '돌아가기' returns to the previous screen, not always to the list
export interface ResultStep {view:View;executionId:string;processId:string;incidentProcessId?:string;timelineFilters:TimelineFilters}
interface Context {view:View;executionId:string;processId:string;incidentProcessId:string;eventId:string;executionQuery:ExecutionQuery;childType:ApiExecution['execution_type'];timelineFilters:TimelineFilters;history:ResultStep[];future:ResultStep[]}
type State=Slots&Context
const empty=<T>():Load<T>=>({data:null,loading:false,error:''})
const TIMELINE_PAGE=500  // -319: the API maximum, so the log minimap covers a whole process in most cases
const messages:Record<string,string>={JOB_NOT_TERMINAL:'종료되지 않은 작업',CURSOR_STALE:'목록 변경, 다시 조회',RESOURCE_NOT_FOUND:'작업·실행·이벤트 없음',SOURCE_CHANGED:'원문 파일이 변경됨',SOURCE_MISSING:'원문 파일 없음',SOURCE_ACCESS_DENIED:'원문 접근 권한 없음',SOURCE_UNAVAILABLE:'원문 연결 확인 뒤 다시 조회',QUERY_BUDGET_EXCEEDED:'조회 한도 초과',BACKEND_NOT_READY:'백엔드 연결 확인'}
function value<T>(r:BackendResult<T>):T{if(r.ok)return r.data;throw Error(explainError(r.error,messages[r.error.code],'결과 조회 실패'))}
// -318: Korean pairing labels; an ABORTED end is shown as 중단 whatever the pairing
export const pairingLabel:Record<ApiExecution['pairing_status'],string>={paired:'완료',missing_end:'끝 기록 없음',orphan_end:'시작 기록 없음',duplicate_run:'시작 중복',range_cut:'관측 범위 밖',boundary_only:'경계만 관측'}
export const executionStatus=(row:ApiExecution)=>row.end_status==='ABORTED'||row.end_status==='aborted'?'중단':pairingLabel[row.pairing_status]??row.pairing_status
export function attribute(value:ApiExecution['attributes']['recipe']){return value.state==='confirmed'?value.value??'—':value.state==='conflict'?`충돌: ${value.candidates.map(c=>c.value).join(' / ')}`:'—'}
// -371: filter times are shown and typed as 24h 'YYYY-MM-DD HH:MM:SS' (the native field follows the OS locale, e.g. 오후 04:..)
export function displayTime(value?:string){if(!value)return '';const [date,time='']=value.split('T');const hms=time.split('.')[0];return `${date} ${hms.length===5?`${hms}:00`:hms}`.trim()}
// undefined = empty (no bound), null = not a valid time
export function parseTime(text:string):string|undefined|null{const t=text.trim();if(!t)return undefined
  const m=/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})(?::(\d{2}))?$/.exec(t);if(!m)return null
  const [,y,mo,d,h,mi,sec='00']=m,days=new Date(Number(y),Number(mo),0).getDate()
  if(Number(mo)<1||Number(mo)>12||Number(d)<1||Number(d)>days||Number(h)>23||Number(mi)>59||Number(sec)>59)return null
  return `${y}-${mo}-${d}T${h}:${mi}:${sec}`}
// -405: the sequence log repeats submodule lines. On screen each such pair is one row (the submodule record, with the
// sequence copy as its twin); a sequence line without a twin on this page stays its own row. CSV and the API keep both.
export type TimelineRow={record:ApiEventRecord;twin?:ApiEventRecord}
export function pairTimelineRows(items:ApiEventRecord[]):TimelineRow[]{
  const key=(r:ApiEventRecord)=>JSON.stringify([r.event.ts,r.event.level,r.event.submodule,r.event.event_type,r.event.message])
  const rows:TimelineRow[]=items.map(record=>({record})),open=new Map<string,number[]>(),paired=new Set<number>()
  items.forEach((r,i)=>{if(r.event.log_type==='submodule'&&r.event.ts){const k=key(r);open.set(k,[...(open.get(k)??[]),i])}})
  items.forEach((r,i)=>{if(r.event.log_type!=='sequence'||!r.event.ts)return;const j=open.get(key(r))?.shift();if(j===undefined)return;rows[j].twin=r;paired.add(i)})
  return rows.filter((_,i)=>!paired.has(i))
}
// -359: log types that actually exist in this job, for the timeline filter (files are few per day; bounded pages)
export async function jobLogTypes(api:Pick<BackendApi,'listJobFiles'>,jobId:string,maxPages=20):Promise<string[]>{
  const types=new Set<string>();let cursor:string|null=null
  for(let n=0;n<maxPages;n++){
    const page=await api.listJobFiles({path:{job_id:jobId},query:{limit:100,...(cursor?{cursor}:{})}})
    if(!page.ok)throw Error(page.error.code)
    for(const file of page.data.items)if(file.log_type)types.add(file.log_type)
    cursor=page.data.page.next_cursor;if(!cursor)break
  }
  return [...types].sort()
}
// -370: submodules that actually appear in this process, for the timeline filter (no listing API; bounded pages)
export async function processSubmodules(api:Pick<BackendApi,'getTimeline'>,jobId:string,executionId:string,maxPages=20):Promise<string[]>{
  const names=new Set<string>();let cursor:string|null=null
  for(let n=0;n<maxPages;n++){
    const page=await api.getTimeline({path:{job_id:jobId},query:{execution_id:executionId,limit:TIMELINE_PAGE,...(cursor?{cursor}:{})}})
    if(!page.ok)throw Error(page.error.code)
    for(const row of page.data.items)if(row.event.submodule)names.add(row.event.submodule)
    cursor=page.data.page.next_cursor;if(!cursor)break
  }
  return [...names].sort()
}
// -353: list cells show HH:MM:SS and h/m/s; the exact start and duration stay on hover and in the detail view
export function clockTime(ts:string|null){if(!ts)return '—';const time=ts.includes('T')?ts.split('T')[1]:ts;return time.split('.')[0]}
export function shortDuration(ms:number|null){if(ms===null)return '—';if(Math.round(ms)<1000)return `${Math.round(ms)}ms`
  const total=Math.round(ms/1000),h=Math.floor(total/3600),m=Math.floor(total%3600/60),sec=total%60
  return h?`${h}h ${m}m ${sec}s`:m?`${m}m ${sec}s`:`${sec}s`}
export function duration(value:ApiExecution['duration']){return value.value_ms===null?`계산 불가 · ${value.reason||'근거 부족'}`:`${value.value_ms.toLocaleString('ko-KR',{maximumFractionDigits:6})} ms · ${value.method}`}
export class BackendResultModel {
  readonly job:ApiJobProgress
  private api:ResultApi
  private serial:Record<keyof Reads,number>={summary:0,executions:0,detail:0,children:0,timeline:0,event:0,source:0}
  private initialization=0
  private listeners=new Set<()=>void>()
  private state:State={summary:empty(),executions:empty(),detail:empty(),children:empty(),timeline:empty(),event:empty(),source:empty(),view:'list',executionId:'',processId:'',incidentProcessId:'',eventId:'',executionQuery:{},childType:'step',timelineFilters:{},history:[],future:[]}
  private restoring=false
  constructor(api:ResultApi,job:ApiJobProgress){this.api=api;this.job=structuredClone(job)}
  snapshot=()=>this.state
  subscribe=(fn:()=>void)=>{this.listeners.add(fn);return()=>{this.listeners.delete(fn)}}
  private patch(change:Partial<State>){this.state={...this.state,...change};this.listeners.forEach(fn=>fn())}
  private clear(...keys:(keyof Reads)[]){for(const key of keys){this.serial[key]++;this.patch({[key]:empty()} as Partial<State>)}}
  private step():ResultStep{const {view,executionId,processId,incidentProcessId,timelineFilters}=this.state;return {view,executionId,processId,incidentProcessId,timelineFilters:structuredClone(timelineFilters)}}
  private remember(){if(this.restoring)return;this.patch({history:[...this.state.history,this.step()],future:[]})}
  private async read<K extends keyof Reads>(key:K,fetch:()=>Promise<BackendResult<Reads[K]>>,validate:(data:Reads[K])=>void):Promise<Reads[K]|undefined>{
    const serial=++this.serial[key];this.patch({[key]:{data:null,loading:true,error:''}} as Partial<State>)
    try{const data=value(await fetch());if(serial!==this.serial[key])return;validate(data);const saved=structuredClone(data);this.patch({[key]:{data:saved,loading:false,error:''}} as Partial<State>);return saved}
    catch(error){if(serial===this.serial[key])this.patch({[key]:{data:null,loading:false,error:error instanceof Error?error.message:'실제 결과 조회 실패'}} as Partial<State>)}
  }
  async initialize(){
    const initialization=++this.initialization
    // Show the list first: concurrent SQLite scans can exhaust the summary's
    // fixed query budget on a full-day result before its own aggregation ends.
    await this.list()
    if(initialization===this.initialization)await this.summary()
  }
  summary(){return this.read('summary',()=>this.api.getJobSummary({path:{job_id:this.job.job_id}}),s=>{const j=s.job;if(j.job_id!==this.job.job_id||j.module_id!==this.job.module_id||j.target_date!==this.job.target_date||j.profile_version!==this.job.profile_version||j.config.mode!==this.job.mode||['queued','parsing','analyzing'].includes(j.status))throw Error('요약 불일치')})}
  private page(page:ApiExecutionPage,type:ApiExecution['execution_type'],parent?:string){if(new Set(page.items.map(x=>x.execution_id)).size!==page.items.length||page.items.some(x=>x.job_id!==this.job.job_id||x.execution_type!==type||(parent!==undefined&&x.parent_execution_id!==parent)))throw Error('실행 목록 불일치')}
  list(query:ExecutionQuery=this.state.executionQuery,cursor?:string){
    const {cursor:_cursor,limit:_limit,execution_type:_type,parent_execution_id:_parent,...filters}=query
    this.clear('detail','children','timeline','event','source');this.patch({view:'list',executionQuery:structuredClone(filters),executionId:'',processId:'',eventId:'',history:[],...(this.restoring?{}:{future:[]})})
    return this.read('executions',()=>this.api.listExecutions({path:{job_id:this.job.job_id},query:{...filters,execution_type:'process',limit:100,...(cursor?{cursor}:{})}}),page=>this.page(page,'process'))
  }
  async selectExecution(id:string){
    if(this.state.view!=='detail'||this.state.executionId!==id)this.remember()
    this.clear('children','timeline','event','source');this.patch({view:'detail',executionId:id,processId:'',eventId:'',childType:'step'})
    const result=await this.read('detail',()=>this.api.getExecution({path:{job_id:this.job.job_id,execution_id:id}}),row=>{if(row.job_id!==this.job.job_id||row.execution_id!==id)throw Error('상세 응답 불일치')})
    if(result&&this.state.executionId===id)await this.children()
  }
  children(type:ApiExecution['execution_type']=this.state.childType,cursor?:string){
    const id=this.state.executionId;if(!this.state.detail.data||this.state.detail.data.execution_id!==id)return
    this.patch({childType:type})
    return this.read('children',()=>this.api.listExecutions({path:{job_id:this.job.job_id},query:{execution_type:type,parent_execution_id:id,limit:100,...(cursor?{cursor}:{})}}),page=>this.page(page,type,id))
  }
  clearEvidence(){this.clear('event','source');this.patch({eventId:''})}
  // -405: one process's candidates opened from the list·detail·timeline keep the way back; the whole list (menu) starts fresh
  showIncidents(processId=''){if(processId&&this.state.view!=='incidents')this.remember();this.clear('detail','children','timeline','event','source');this.patch({view:'incidents',executionId:'',processId:'',incidentProcessId:processId,eventId:'',...(processId?{}:{history:[],...(this.restoring?{}:{future:[]})})})}
  backToList(){this.clear('detail','children','timeline','event','source');this.patch({view:'list',executionId:'',processId:'',eventId:'',history:[],...(this.restoring?{}:{future:[]})})}
  openTimeline(){const row=this.state.detail.data;if(row?.execution_type!=='process')return;if(this.state.view!=='timeline')this.remember();this.patch({view:'timeline',processId:row.execution_id,timelineFilters:{}});return this.timeline({})}
  openExecutionTimeline(id:string,filters:TimelineFilters={}){
    if(this.state.view!=='timeline'||this.state.processId!==id)this.remember()
    this.clear('detail','children','timeline','event','source');this.patch({view:'timeline',executionId:id,processId:id,eventId:'',timelineFilters:{}})
    void this.read('detail',()=>this.api.getExecution({path:{job_id:this.job.job_id,execution_id:id}}),row=>{if(row.job_id!==this.job.job_id||row.execution_id!==id)throw Error('다른 작업·실행 상세 응답')})  // -319: the log header names the process (type·recipe·start), not its internal ID
    return this.timeline(filters)
  }
  private restore(step:ResultStep){
    this.restoring=true
    const done=step.view==='detail'?this.selectExecution(step.executionId):step.view==='timeline'?this.openExecutionTimeline(step.processId,step.timelineFilters):step.view==='incidents'?this.showIncidents(step.incidentProcessId):this.backToList()
    this.restoring=false
    return done
  }
  canBack(){return this.state.history.length>0}
  canForward(){return this.state.future.length>0}
  clearForward(){if(this.state.future.length)this.patch({future:[]})}
  back(){
    const history=this.state.history,step=history.at(-1)
    if(!step)return this.backToList()
    const current=this.step(),done=this.restore(step)
    this.patch({history:history.slice(0,-1),future:[...this.state.future,current]})
    return done
  }
  forward(){
    const future=this.state.future,step=future.at(-1)
    if(!step)return
    const current=this.step(),done=this.restore(step)
    this.patch({history:[...this.state.history,current],future:future.slice(0,-1)})
    return done
  }
  refresh(){
    this.restoring=true
    const done=this.state.view==='detail'?this.selectExecution(this.state.executionId)
      :this.state.view==='timeline'?this.openExecutionTimeline(this.state.processId,this.state.timelineFilters)
      :this.state.view==='incidents'?this.summary()
      :Promise.all([this.list(this.state.executionQuery),this.summary()])
    this.restoring=false
    return done
  }
  timeline(filters:TimelineFilters=this.state.timelineFilters,cursor?:string){
    filters=Object.fromEntries(Object.entries(filters).filter(([,value])=>value!==undefined)) as TimelineFilters
    const process=this.state.processId;if(!process)return
    this.clear('event','source');this.patch({timelineFilters:structuredClone(filters),eventId:''})
    return this.read('timeline',()=>this.api.getTimeline({path:{job_id:this.job.job_id},query:{...filters,execution_id:process,limit:TIMELINE_PAGE,...(cursor?{cursor}:{})}}),page=>{if(new Set(page.items.map(x=>x.event.event_id)).size!==page.items.length||page.items.some(x=>x.job_id!==this.job.job_id))throw Error('타임라인 불일치')})
  }
  async selectEvent(id:string){
    this.clear('source');this.patch({eventId:id})
    const result=await this.read('event',()=>this.api.getEvent({path:{job_id:this.job.job_id},query:{event_id:id}}),data=>{if(data.record.job_id!==this.job.job_id||data.record.event.event_id!==id)throw Error('이벤트 응답 불일치')})
    if(result&&this.state.eventId===id)await this.source()
  }
  source(before=15,after=15){const id=this.state.eventId,event=this.state.event.data?.record.event;if(!event||event.event_id!==id||!Number.isInteger(before)||!Number.isInteger(after)||before<0||before>15||after<0||after>15)return
    return this.read('source',()=>this.api.getSource({path:{job_id:this.job.job_id},query:{event_id:id,before,after}}),data=>{if(data.job_id!==this.job.job_id||data.event_id!==id||data.source_root!==event.source_root||data.source_file!==event.source_file||!['unchanged','appended'].includes(data.state))throw Error('원문 위치 불일치')})}
  dispose=()=>{this.initialization++;for(const key of Object.keys(this.serial) as (keyof Reads)[])this.serial[key]++}
}
