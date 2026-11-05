import type { BackendApi, BackendResult } from '../../../../shared/backend.ts'
import type { ApiBaselineChoice, ApiJobCreate, ApiJobFilePage, ApiJobProgress, ApiProfileValidation } from '../../../../shared/api-types.ts'
import type { BackendReadingSelection } from '../../parsing-profile/backend/model.ts'
import { MAX_JOBS } from '../../log-selection/model.ts'

export type JobApi=Pick<BackendApi,'createJob'|'getJob'|'cancelJob'|'listJobFiles'|'getSettings'|'getConnectionStatus'>
export const isActive=(job:ApiJobProgress|null)=>Boolean(job&&['queued','parsing','analyzing'].includes(job.status))
export const jobStatus:Record<ApiJobProgress['status'],string>={queued:'접수·대기',parsing:'파싱 중',analyzing:'분석 중',completed:'분석 완료',failed:'분석 실패',cancelled:'취소됨'}
const messages:Record<string,string>={JOB_IN_PROGRESS:'같은 모듈·날짜·분석 종류의 작업이 이미 대기 또는 진행 중이에요. 기존 작업을 확인해 주세요.',BUSY:'대기열이 가득 찼어요(최대 10개). 작업이 끝나거나 취소된 뒤 다시 접수해 주세요.',BACKEND_NOT_READY:'백엔드가 준비되지 않았어요. 연결 상태를 확인해 주세요.',RESOURCE_NOT_FOUND:'작업 또는 필요한 설정을 찾지 못했어요.',CURSOR_STALE:'파일 처리 목록이 바뀌었어요. 처음부터 다시 조회해 주세요.'}
function unwrap<T>(value:BackendResult<T>):T{if(value.ok)return value.data;throw Error(messages[value.error.code]||`작업 요청에 실패했어요 (${value.error.code}).`)}
export interface BatchAdmissionRow { date:string; moduleId?:string; moduleName?:string; outcome:'waiting'|'submitting'|'accepted'|'duplicate'|'full'|'failed'|'uncertain'|'not_sent'; message:string; jobId:string; job:ApiJobProgress|null }
// -317: 접수가 끝났고 모든 날짜가 접수됐을 때만 접수 결과를 잠시 보인 뒤 홈으로 간다(실패·불명확은 머문다)
export const allAdmitted=(s:BackendJobState)=>s.batchComplete?s.batchResults.length>0&&s.batchResults.every(row=>row.outcome==='accepted'):Boolean(s.job&&!s.batchResults.length)
export interface BackendJobState { id:string; job:ApiJobProgress|null; submitting:boolean; reading:boolean; cancelling:boolean; cancelRequested:boolean; uncertain:boolean; notFound:boolean; error:string; errorCode:string; notice:string; files:ApiJobFilePage|null; filesLoading:boolean; filesError:string; suggestedId:string; batchResults:BatchAdmissionRow[]; batchComplete:boolean }
interface BatchGroup { moduleId:string; name:string; dates:string[]; checkDate:string; resolvedPath:string; validation:ApiProfileValidation; allow:boolean; baselines:ApiBaselineChoice[] }
export class BackendJobModel {
  readonly viewKey=crypto.randomUUID()
  readonly choice:BackendReadingSelection|null
  readonly initialId:string
  private api:JobApi;private auto:boolean;private timer:ReturnType<typeof setTimeout>|undefined;private lastRead=0;private epoch=0;private fileSerial=0;private submitSerial=0
  private listeners=new Set<()=>void>()
  private state:BackendJobState={id:'',job:null,submitting:false,reading:false,cancelling:false,cancelRequested:false,uncertain:false,notFound:false,error:'',errorCode:'',notice:'',files:null,filesLoading:false,filesError:'',suggestedId:'',batchResults:[],batchComplete:false}
  constructor(api:JobApi,choice:BackendReadingSelection|null,initialId='',autoPoll=true){this.api=api;this.choice=choice?structuredClone(choice):null;this.initialId=initialId;this.auto=autoPoll;this.state={...this.state,id:initialId}}
  snapshot=()=>this.state
  subscribe=(fn:()=>void)=>{this.listeners.add(fn);return()=>{this.listeners.delete(fn)}}
  private patch(change:Partial<BackendJobState>){this.state={...this.state,...change};this.listeners.forEach(fn=>fn())}
  private stop(){if(this.timer)clearTimeout(this.timer);this.timer=undefined}
  private schedule(){this.stop();if(this.auto&&isActive(this.state.job)&&!this.state.error&&!this.state.cancelling)this.timer=setTimeout(()=>void this.refresh(),1500)}
  blocksNew(){const s=this.state;return s.submitting||s.cancelling||s.uncertain||isActive(s.job)||Boolean(s.id&&!s.job&&!s.notFound)||Boolean(s.suggestedId&&!s.job)}
  initialize(){if(this.initialId)return this.resume(this.initialId)}
  private check(job:ApiJobProgress,id:string,admission=false){
    if(!job.job_id||job.job_id!==id||!Number.isFinite(job.progress)||job.progress<0||job.progress>100||![job.files_done,job.files_total,job.lines_read].every(value=>value===null||Number.isSafeInteger(value)&&value>=0))throw Error('작업 ID나 진행 상태 응답이 올바르지 않아요.')
    if(admission&&this.choice&&(job.module_id!==this.choice.logs.moduleId||job.target_date!==this.choice.logs.date||job.profile_version!==this.choice.profile_version||job.mode!=='full'))throw Error('접수된 작업과 선택한 모듈·날짜·프로파일이 달라요.')
    const old=this.state.job
    if(old&&old.job_id===id&&(old.module_id!==job.module_id||old.target_date!==job.target_date||old.profile_version!==job.profile_version||old.mode!==job.mode||(!isActive(old)&&old.status!==job.status)))throw Error('이미 확인한 작업 정보나 종료 상태가 달라졌어요.')
  }
  private apply(job:ApiJobProgress){this.patch({id:job.job_id,job:structuredClone(job),reading:false,submitting:false,cancelling:false,uncertain:false,notFound:false,error:''});this.schedule()}
  // -322: every checked module with its own dates, validation, alarm choice and baselines (the first is the profile sample)
  private groups():BatchGroup[]{
    const c=this.choice!
    return [{moduleId:c.logs.moduleId,name:c.logs.moduleName||c.logs.moduleId,dates:[...(c.logs.dates?.length?c.logs.dates:[c.logs.date])].sort(),checkDate:c.logs.date,resolvedPath:c.logs.resolvedPath,validation:c.validation,allow:c.allow_alarm_unavailable,baselines:c.baselines||[]},
      ...(c.targets||[]).map(t=>({moduleId:t.moduleId,name:t.name,dates:[...t.dates].sort(),checkDate:t.dates[0],resolvedPath:t.resolvedPath,validation:t.validation,allow:t.allow_alarm_unavailable,baselines:t.baselines||[]}))]
  }
  private async submitBatch(groups:BatchGroup[]){
    const serial=++this.submitSerial
    const jobs=groups.flatMap(group=>group.dates.map(date=>({group,date})))
    let rows:BatchAdmissionRow[]=jobs.map(({group,date})=>({date,...(groups.length>1?{moduleId:group.moduleId,moduleName:group.name}:{}),outcome:'waiting',message:'접수 대기',jobId:'',job:null}))
    const publish=(index:number,change:Partial<BatchAdmissionRow>)=>{rows=rows.map((row,i)=>i===index?{...row,...change}:row);this.patch({batchResults:structuredClone(rows)})}
    this.patch({submitting:true,error:'',batchResults:rows})
    try{
      const settings=unwrap(await this.api.getSettings({}));if(serial!==this.submitSerial)return
      // every module is checked before anything is sent: a moved path stops the whole batch instead of part of it
      const modules=new Map(groups.map(group=>{const module=settings.modules.find(row=>row.module_id===group.moduleId)
        if(!module||module.root.path_template!==group.validation.roots[module.pm]?.path_template||module.root.path_template.replaceAll('{날짜}',group.checkDate)!==group.resolvedPath)throw Error(`${group.name} 모듈 경로 변경됨 · 로그 선택에서 다시 확인`)
        return [group.moduleId,module] as const}))
      for(let i=0;i<jobs.length;i++){
        if(serial!==this.submitSerial)return
        publish(i,{outcome:'submitting',message:'접수 중…'})
        const {group,date}=jobs[i],module=modules.get(group.moduleId)!
        const choice:BackendReadingSelection={...structuredClone(this.choice!),targets:undefined,excluded:undefined,validation:structuredClone(group.validation),allow_alarm_unavailable:group.allow,baselines:structuredClone(group.baselines)}
        choice.logs={...choice.logs,moduleId:group.moduleId,moduleName:group.name,date,dates:undefined,targets:undefined,skipped:undefined,resolvedPath:module.root.path_template.replaceAll('{날짜}',date)}
        const child=new BackendJobModel(this.api,choice,'',false)
        await child.submit(true);const state=child.snapshot();child.dispose()
        if(serial!==this.submitSerial)return
        if(state.job)publish(i,{outcome:'accepted',message:'접수됨',jobId:state.job.job_id,job:state.job})
        else publish(i,{outcome:state.uncertain?'uncertain':state.errorCode==='JOB_IN_PROGRESS'?'duplicate':state.errorCode==='BUSY'?'full':'failed',message:state.error||'접수 응답을 확인하지 못했어요.',jobId:state.suggestedId})
        if(state.uncertain){for(let j=i+1;j<jobs.length;j++)publish(j,{outcome:'not_sent',message:'앞선 요청 결과가 불명확해 보내지 않음'});break}
      }
    }catch(error){if(serial!==this.submitSerial)return;rows=rows.map(row=>row.outcome==='waiting'?{...row,outcome:'not_sent',message:error instanceof Error?error.message:'설정 확인 실패로 접수하지 않음'}:row);this.patch({batchResults:rows})}
    if(serial!==this.submitSerial)return
    const first=rows.find(row=>row.job)?.job
    if(first)this.apply(first)
    this.patch({submitting:false,batchComplete:true,batchResults:structuredClone(rows)})
  }
  async submit(acknowledged:boolean){
    if(!this.choice||!acknowledged||this.state.id||this.state.submitting||this.state.uncertain||this.state.suggestedId||this.state.batchComplete)return
    const dates=this.choice.logs.dates
    if(dates&&(!dates.length||dates.length>10||new Set(dates).size!==dates.length||!dates.includes(this.choice.logs.date)||dates.some(date=>!/^\d{8}$/.test(date)))){this.patch({error:'중복 없는 날짜를 1~10개 선택해 주세요.'});return}
    const groups=this.groups(),total=groups.reduce((sum,group)=>sum+group.dates.length,0)
    if(total>MAX_JOBS){this.patch({error:`분석 ${total}건 · 한 번에 최대 ${MAX_JOBS}건 · 모듈이나 날짜 줄이기`});return}
    if(groups.length>1||(dates&&dates.length>1))return this.submitBatch(groups)
    const serial=++this.submitSerial;let sent=false;this.patch({submitting:true,error:'',notice:'',suggestedId:''})
    try {const settings=unwrap(await this.api.getSettings({}));if(serial!==this.submitSerial)return
      const module=settings.modules.find(row=>row.module_id===this.choice!.logs.moduleId),expected=module&&this.choice.validation.roots[module.pm]
      if(!module||module.root.path_template.replaceAll('{날짜}',this.choice.logs.date)!==this.choice.logs.resolvedPath||!expected||module.root.source_type!==expected.source_type||module.root.masking_scope!==expected.masking_scope)throw Error('검증 이후 모듈 경로/출처가 바뀌었어요. 로그 선택과 프로파일을 다시 확인해 주세요.')
      const body:ApiJobCreate={module_id:this.choice.logs.moduleId,target_date:this.choice.logs.date,profile_version:this.choice.profile_version,mode:'full',baselines:structuredClone(this.choice.baselines||[]),allow_alarm_unavailable:this.choice.allow_alarm_unavailable}
      sent=true;const response=await this.api.createJob({body});if(serial!==this.submitSerial)return
      if(!response.ok){const code=response.error.code,existing=response.error.details?.find(item=>item.field==='job_id')?.reason||'';this.patch({submitting:false,errorCode:code,error:messages[code]||`작업 접수에 실패했어요 (${code}).`,suggestedId:code==='JOB_IN_PROGRESS'?existing:'',uncertain:(response.status===0&&code!=='BACKEND_NOT_READY')||response.status>=500&&!['BUSY','BACKEND_NOT_READY','ROOT_UNAVAILABLE','QUERY_BUDGET_EXCEEDED'].includes(code)});return}
      const job=response.data;this.patch({suggestedId:job.job_id});this.check(job,job.job_id,true);this.epoch++;this.lastRead=Date.now();this.apply(job)
    }catch(error){if(serial===this.submitSerial)this.patch({submitting:false,uncertain:sent,error:error instanceof Error?error.message:'접수 응답을 확인하지 못했어요.'})}
  }
  async resume(id:string){
    if(this.state.submitting||this.state.cancelling||(isActive(this.state.job)&&id!==this.state.id))return
    if(!id.trim()||id.trim()!==id||id.length>200){this.patch({error:'공백 없는 작업 ID를 입력해 주세요.'});return}
    this.stop();const epoch=++this.epoch;this.fileSerial++;this.patch({id,job:null,reading:true,files:null,filesLoading:false,filesError:'',error:'',notice:'',notFound:false,cancelRequested:false})
    try {const deadline=Date.now()+21000
      while(true){const status=await this.api.getConnectionStatus();if(epoch!==this.epoch)return;if(status.state==='ready')break;if(['failed','stopped'].includes(status.state)||Date.now()>deadline)throw Error('백엔드 연결을 확인한 뒤 작업 상태를 다시 조회해 주세요.');await new Promise<void>(resolve=>setTimeout(resolve,200))}
      this.lastRead=Date.now();const response=await this.api.getJob({path:{job_id:id}});if(epoch!==this.epoch)return
      if(!response.ok){this.patch({reading:false,notFound:response.status===404,error:messages[response.error.code]||`작업 조회 실패 (${response.error.code})`});return}
      this.check(response.data,id);this.apply(response.data);this.patch({notice:'기존 작업을 조회했어요. 새 작업을 만들거나 재개한 것이 아니에요.'})
    }catch(error){if(epoch===this.epoch)this.patch({reading:false,error:error instanceof Error?error.message:'작업 조회 실패'})}
  }
  async refresh(){
    const s=this.state;if(!s.id||s.reading||s.submitting||s.cancelling)return
    if(Date.now()-this.lastRead<1000){if(!this.timer)this.schedule();return}
    this.stop();const epoch=this.epoch,id=s.id;this.lastRead=Date.now();this.patch({reading:true,error:''})
    try {const response=await this.api.getJob({path:{job_id:id}});if(epoch!==this.epoch)return
      if(!response.ok){this.patch({reading:false,notFound:response.status===404,error:messages[response.error.code]||`작업 조회 실패 (${response.error.code})`});return}
      this.check(response.data,id);this.apply(response.data)
    }catch(error){if(epoch===this.epoch)this.patch({reading:false,error:error instanceof Error?error.message:'작업 상태 조회 실패'})}
  }
  async cancel(){
    if(!this.state.id||!isActive(this.state.job)||this.state.cancelling||this.state.cancelRequested)return
    this.stop();const epoch=++this.epoch,id=this.state.id;this.fileSerial++;this.patch({cancelling:true,reading:false,error:'',notice:'',files:null,filesLoading:false})
    try {const job=unwrap(await this.api.cancelJob({path:{job_id:id}}));if(epoch!==this.epoch)return;this.check(job,id);this.apply(job);this.patch({cancelRequested:isActive(job),notice:isActive(job)?'취소 요청을 보냈어요. 서버가 종료 상태를 확정할 때까지 확인해요.':'서버가 확정한 종료 상태를 확인했어요.'})}
    catch(error){if(epoch===this.epoch){this.patch({cancelling:false,error:error instanceof Error?error.message:'취소 요청 실패'});}}
  }
  async loadFiles(){
    if(!this.state.id||!this.state.job||this.state.cancelling)return
    const serial=++this.fileSerial,id=this.state.id;this.patch({filesLoading:true,filesError:'',files:null})
    try {const items:ApiJobFilePage['items']=[],seenIds=new Set<string>(),seenCursors=new Set<string>();let cursor:string|undefined,provisional=false
      do {const value=unwrap(await this.api.listJobFiles({path:{job_id:id},query:{limit:100,...(cursor?{cursor}:{})}}));if(serial!==this.fileSerial||id!==this.state.id)return
        provisional=provisional||value.page.provisional
        for(const row of value.items){if(seenIds.has(row.file_id))throw Error('파일 ID가 중복된 처리 목록이에요.');seenIds.add(row.file_id);items.push(structuredClone(row))}
        const next=value.page.next_cursor;if(next&&seenCursors.has(next))throw Error('파일 처리 목록 페이지가 반복됐어요. 처음부터 다시 조회해 주세요.');if(next)seenCursors.add(next);cursor=next||undefined
      }while(cursor)
      this.patch({files:{items,page:{next_cursor:null,previous_cursor:null,provisional}},filesLoading:false})
    }catch(error){if(serial===this.fileSerial&&id===this.state.id)this.patch({filesLoading:false,filesError:error instanceof Error?error.message:'파일 상태 조회 실패'})}
  }
  dispose=()=>{this.stop();this.epoch++;this.submitSerial++;this.fileSerial++}
}
