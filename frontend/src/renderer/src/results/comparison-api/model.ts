import type { BackendApi, BackendResult } from '../../../../shared/backend.ts'
import type { ApiBaseline, ApiBaselineComparison, ApiBaselineSummaryPage, ApiExecution, ApiExecutionPage, ApiJobListItem, ApiJobListPage, ApiModuleComparison, ApiModuleGroup, ApiSourceExcerpt } from '../../../../shared/api-types.ts'
import { defaultComparisonLimits, type ComparisonLimits } from '../comparisonBands.ts'
import { withoutDeletedAnalyses } from '../deletedAnalyses.ts'
import { explainError } from '../../components/error-info.ts'

export type ComparisonApi=Pick<BackendApi,'listJobs'|'listExecutions'|'listBaselines'|'getBaseline'|'compareBaseline'|'compareModules'|'getSource'>
// -325: the heatmap lists only processes of the baseline's recipe·type; a previous-day process end (orphan_end) is not this day's process
const sameScope=(page:ApiExecutionPage,job:ApiJobListItem,b:ApiBaseline):ApiExecutionPage=>{
 if(page.items.some(x=>x.job_id!==job.job_id||x.execution_type!=='process'||scope(x)?.recipe!==b.recipe||x.process_type!==b.process_type))throw Error('기준과 다른 공정 응답')
 return {...page,items:page.items.filter(x=>x.pairing_status!=='orphan_end')}
}
export const scope=(x:ApiExecution)=>x.attributes.recipe.state==='confirmed'&&x.attributes.recipe.value&&x.process_type?{recipe:x.attributes.recipe.value,process_type:x.process_type}:null
// -312: 분석 → 레시피·공정 → 공정을 직접 고른다. 서버는 paired·SUCCESS만 비교에 쓰므로 그 공정만 고를 수 있다
export const usable=(x:ApiExecution)=>x.pairing_status==='paired'&&x.end_status==='SUCCESS'?scope(x):null
export const scopeKey=(s:{recipe:string;process_type:string}|null)=>s?`${s.recipe} · ${s.process_type}`:''
// -377: 고른 공정 하나가 비교 열 하나다(같은 설비의 공정 둘이면 열 둘). 서버에는 공정 하나짜리 그룹으로 보낸다
export type Picked={job:ApiJobListItem;run:ApiExecution}
type Picking={job:ApiJobListItem|null;runs:ApiExecution[]|null;scope:string}
const noPick:Picking={job:null,runs:null,scope:''}
// -410: 패치 비교·결과 화면처럼 자주 나는 코드는 한국어로 이유를 보이고 코드는 괄호에 남긴다
const errors:Record<string,string>={BACKEND_NOT_READY:'백엔드 연결 확인',QUERY_BUDGET_EXCEEDED:'조회 한도 초과',RESOURCE_NOT_FOUND:'분석을 찾지 못함',CURSOR_STALE:'목록 변경, 다시 조회'}
const take=<T>(r:BackendResult<T>):T=>{if(r.ok)return r.data;throw Error(explainError(r.error,Object.hasOwn(errors,r.error.code)?errors[r.error.code]:undefined,'비교 요청 실패'))}
type State={busy:boolean;error:string;jobs:ApiJobListPage|null;job:ApiJobListItem|null;executions:ApiExecutionPage|null;catalog:ApiBaselineSummaryPage|null;baseline:ApiBaseline|null;selected:ApiExecution[];picks:Picked[];pick:Picking;reference:'median'|'first';limits:ComparisonLimits;heat:ApiBaselineComparison|null;modules:ApiModuleComparison|null;source:ApiSourceExcerpt|null;sample:ApiSourceExcerpt|null}
export class ComparisonModel{
 private state:State={busy:false,error:'',jobs:null,job:null,executions:null,catalog:null,baseline:null,selected:[],picks:[],pick:noPick,reference:'first',limits:defaultComparisonLimits,heat:null,modules:null,source:null,sample:null}
 private listeners=new Set<()=>void>();private serial=0;private sourcing=0;private sampling=0;private picking=0;private listing=0;private disposed=false
 private referenceSet=false  // -324: 사용자가 비교 기준을 직접 고르면 그 값을 유지
 readonly api:ComparisonApi
 constructor(api:ComparisonApi){this.api=api}
 // -324: 공정 2개면 중앙값 기준은 두 공정이 늘 ±같은 %라 첫 공정 기준, 3개 이상이면 중앙값
 private autoReference(picks:number):'median'|'first'{return this.referenceSet?this.state.reference:picks<=2?'first':'median'}
 snapshot=()=>this.state
 subscribe=(fn:()=>void)=>{this.listeners.add(fn);return()=>{this.listeners.delete(fn)}}
 private patch(p:Partial<State>){this.state={...this.state,...p};this.listeners.forEach(fn=>fn())}
 private reset(p:Partial<State>={}){this.serial++;this.patch({busy:false,error:'',heat:null,modules:null,source:null,sample:null,...p})}
 removeJob(id:string){
  const s=this.state,picks=s.picks.filter(p=>p.job.job_id!==id),target=s.job?.job_id===id,picking=s.pick.job?.job_id===id
  const jobs=s.jobs?{...s.jobs,items:s.jobs.items.filter(j=>j.job_id!==id)}:null
  if(picking)this.picking++
  this.sourcing++;this.sampling++
  const pick=picking?noPick:s.pick
  if(target||picks.length!==s.picks.length){
   this.reset({jobs,picks,pick,reference:this.autoReference(picks.length),...(target?{job:null,executions:null,catalog:null,baseline:null,selected:[]}:{} )})
  }else this.patch({jobs,pick,...(s.source?.job_id===id?{source:null}:{}),...(s.sample?.job_id===id?{sample:null}:{})})
 }
 private async read(fn:(valid:()=>boolean)=>Promise<void>){const n=++this.serial;this.patch({busy:true,error:''});const valid=()=>!this.disposed&&n===this.serial;try{await fn(valid)}catch(e){if(valid())this.patch({error:e instanceof Error?e.message:'비교 API 조회 실패'})}finally{if(valid())this.patch({busy:false})}}
 jobs(cursor?:string){this.disposed=false;this.reset({jobs:null});return this.read(async valid=>{const data=take(await this.api.listJobs({query:{status:'completed',mode:'full',limit:100,...(cursor?{cursor}:{})}}));if(data.items.some(x=>x.status!=='completed'||x.mode!=='full'))throw Error('완료한 전체 분석만 비교 가능');if(valid())this.patch({jobs:{...data,items:withoutDeletedAnalyses(this.api,data.items)}})})}
 job(id:string){const job=this.state.jobs?.items.find(x=>x.job_id===id);if(!job)return;this.reset({job,executions:null,catalog:null,baseline:null,selected:[]});return this.read(async valid=>{const baselines=take(await this.api.listBaselines({query:{module_id:job.module_id,profile_version:job.profile_version,limit:100}}));if(baselines.items.some(x=>x.module_id!==job.module_id||x.profile_version!==job.profile_version))throw Error('분석과 다른 기준 목록 응답');if(valid())this.patch({catalog:baselines})})}
 private runs(job:ApiJobListItem,b:ApiBaseline,cursor?:string){return this.api.listExecutions({path:{job_id:job.job_id},query:{execution_type:'process',recipe:b.recipe,process_type:b.process_type,limit:100,...(cursor?{cursor}:{})}})}
 executionPage(cursor:string){const job=this.state.job,b=this.state.baseline;if(!job||!b)return;this.reset({executions:null});return this.read(async valid=>{const data=sameScope(take(await this.runs(job,b,cursor)),job,b);if(valid())this.patch({executions:data})})}
 baselinePage(cursor:string){const job=this.state.job;if(!job)return;this.reset({catalog:null});return this.read(async valid=>{const data=take(await this.api.listBaselines({query:{module_id:job.module_id,profile_version:job.profile_version,limit:100,cursor}}));if(data.items.some(x=>x.module_id!==job.module_id||x.profile_version!==job.profile_version))throw Error('분석과 다른 기준 목록 응답');if(valid())this.patch({catalog:data})})}
 baseline(id:string){const row=this.state.catalog?.items.find(x=>x.baseline_id===id),job=this.state.job;this.reset({baseline:null,selected:[],executions:null});if(!row||!job)return;return this.read(async valid=>{const data=take(await this.api.getBaseline({path:{baseline_id:id}}));if(data.baseline_id!==id||data.module_id!==row.module_id||data.profile_version!==row.profile_version||data.recipe!==row.recipe||data.process_type!==row.process_type||data.version!==row.version)throw Error('선택과 다른 기준 상세 응답');const runs=sameScope(take(await this.runs(job,data)),job,data);if(valid())this.patch({baseline:data,executions:runs})})}
 toggle(row:ApiExecution){if(this.state.busy)return;const b=this.state.baseline,s=scope(row);if(!b||!s||s.recipe!==b.recipe||s.process_type!==b.process_type||row.job_id!==this.state.job?.job_id)return;const selected=this.state.selected.filter(x=>x.execution_id!==row.execution_id);if(selected.length===this.state.selected.length){if(selected.length===200){this.patch({error:'비교 공정은 최대 200개'});return}selected.push(row)}this.reset({selected})}
 selectAll(){
  const job=this.state.job,b=this.state.baseline;if(this.state.busy||!job||!b)return
  return this.read(async valid=>{
   const selected:ApiExecution[]=[],ids=new Set<string>(),cursors=new Set<string>();let cursor:string|undefined
   do{
    const data=sameScope(take(await this.runs(job,b,cursor)),job,b);if(!valid())return
    for(const row of data.items){if(ids.has(row.execution_id))continue;ids.add(row.execution_id);selected.push(row)}
    if(selected.length>200)throw Error('공정이 200개 초과')
    cursor=data.page.next_cursor||undefined
    if(cursor){if(cursors.has(cursor))throw Error('목록 반복, 다시 조회');cursors.add(cursor)}
   }while(cursor)
   if(valid())this.reset({selected})
  })
 }
 clearSelection(){if(!this.state.busy)this.reset({selected:[]})}
 // A saved baseline may not be on the first catalog page. Re-read its identity
 // directly and select it without fabricating a catalog entry or saving twice.
 createdBaseline(saved:ApiBaseline){
  const job=this.state.job
  if(!job||saved.module_id!==job.module_id||saved.profile_version!==job.profile_version){this.patch({error:'모듈·프로파일 다름'});return}
  this.reset({baseline:null,executions:null,selected:[]})
  return this.read(async valid=>{
   const catalog=take(await this.api.listBaselines({query:{module_id:job.module_id,profile_version:job.profile_version,limit:100}}))
   if(!valid())return
   if(catalog.items.some(x=>x.module_id!==job.module_id||x.profile_version!==job.profile_version))throw Error('분석과 다른 기준 목록 응답')
   this.patch({catalog})
   const baseline=take(await this.api.getBaseline({path:{baseline_id:saved.baseline_id}}))
   if(!valid())return
   if(baseline.baseline_id!==saved.baseline_id||baseline.module_id!==job.module_id||baseline.profile_version!==job.profile_version||baseline.recipe!==saved.recipe||baseline.process_type!==saved.process_type||baseline.version!==saved.version)throw Error('기준 불일치')
   const executions=sameScope(take(await this.runs(job,baseline)),job,baseline)
   if(valid())this.patch({baseline,executions})
  })
 }
 // 공정을 고를 분석 하나를 고르면 그 분석의 공정을 모두 읽는다(500개까지). 고른 공정이 있으면 레시피·공정은 첫 공정으로 고정
 // 비교 요청과 따로 센다: 공정 고르기 창에서 분석을 바꿔도 진행 중인 모듈 비교 결과가 버려지지 않게
 pickJob(id:string){const job=this.state.jobs?.items.find(x=>x.job_id===id)??null,first=this.state.picks[0],n=++this.picking;this.patch({pick:{job,runs:null,scope:first?scopeKey(usable(first.run)):''}});if(!job)return
  return (async()=>{try{const runs:ApiExecution[]=[];let cursor:string|undefined;do{const p=take(await this.api.listExecutions({path:{job_id:id},query:{execution_type:'process',limit:500,...(cursor?{cursor}:{})}}));if(p.items.some(x=>x.job_id!==id||x.execution_type!=='process'))throw Error('공정 목록 범위가 다름');runs.push(...p.items);if(runs.length>500)throw Error('한 분석의 공정은 500개까지');cursor=p.page.next_cursor||undefined}while(cursor)
   if(!this.disposed&&n===this.picking&&this.state.pick.job?.job_id===id)this.patch({pick:{...this.state.pick,runs}})}catch(e){if(!this.disposed&&n===this.picking)this.patch({error:e instanceof Error?e.message:'공정 목록 읽기 실패',pick:{...this.state.pick,job:null}})}})()}  // 실패하면 '읽는 중'을 지우고 다시 고를 수 있게
 // -324: 모듈 비교가 공정 고르기 창을 열 때 완료 분석 목록만 새로 읽는다. jobs()와 달리 비교 결과를 지우거나 진행 중인 비교를 버리지 않게 따로 센다
 refreshJobs(){const n=++this.listing;return (async()=>{try{const data=take(await this.api.listJobs({query:{status:'completed',mode:'full',limit:100}}));if(data.items.some(x=>x.status!=='completed'||x.mode!=='full'))throw Error('완료한 전체 분석만 비교 가능');if(n===this.listing)this.patch({jobs:{...data,items:withoutDeletedAnalyses(this.api,data.items)}})}catch(e){if(n===this.listing)this.patch({error:e instanceof Error?e.message:'분석 목록 조회 실패'})}})()}
 pickScope(value:string){if(!this.state.picks.length)this.patch({pick:{...this.state.pick,scope:value}})}
 // 체크하면 바로 비교할 공정에 넣고, 다시 체크하면 뺀다. 첫 공정과 레시피·공정 종류·프로파일이 같아야 하고 2~6개
 pickToggle(id:string){const {job,runs,scope:key}=this.state.pick,run=runs?.find(x=>x.execution_id===id),s=run&&usable(run);if(this.state.busy||!job||!run||!s||scopeKey(s)!==key)return
  const picks=this.state.picks.filter(x=>x.job.job_id!==job.job_id||x.run.execution_id!==id),first=picks[0]
  if(picks.length===this.state.picks.length){
   if(picks.length>=6){this.patch({error:'비교할 공정은 2~6개'});return}
   if(first&&(scopeKey(usable(first.run))!==key||first.job.profile_version!==job.profile_version)){this.patch({error:'레시피·공정·프로파일 일치 필요'});return}
   picks.push({job,run})}
  this.reset({picks,reference:this.autoReference(picks.length)})}
 remove(index:number){if(this.state.busy)return;const picks=this.state.picks.filter((_,i)=>i!==index);this.reset({picks,reference:this.autoReference(picks.length)})}
 reference(reference:'median'|'first'){this.referenceSet=true;this.reset({reference})}
 setLimit(key:keyof ComparisonLimits,value:number){
  if(!Number.isFinite(value)||value<0)return
  const limits={...this.state.limits,[key]:value}
  if(limits.orange<=limits.red&&value!==this.state.limits[key])this.patch({limits})
 }
 // -545: 새로 뜬 알람·로그 줄도 고른 분석의 것이어야 한다
 heat(){this.reset();return this.read(async valid=>{const {baseline,selected}=this.state;if(!baseline||!selected.length||selected.length>200)throw Error('기준과 비교 공정 1~200개 필요');const data=take(await this.api.compareBaseline({path:{baseline_id:baseline.baseline_id},body:{executions:selected.map(x=>({job_id:x.job_id,execution_id:x.execution_id}))}}));if(data.baseline_id!==baseline.baseline_id||data.cells.some(c=>!selected.some(x=>x.job_id===c.execution.job_id&&x.execution_id===c.execution.execution_id)||!baseline.items.some(x=>x.key===c.key))||[...data.new_alarms??[],...data.new_events??[]].some(x=>!selected.some(s=>s.job_id===x.job_id)))throw Error('고른 공정과 다른 히트맵 응답');if(valid())this.patch({heat:data})})}
 modules(){this.reset();return this.read(async valid=>{const {picks,reference}=this.state,s=picks[0]&&usable(picks[0].run);if(!s||picks.length<2||picks.length>6)throw Error('공정 2~6개 필요');const request:ApiModuleGroup[]=picks.map(p=>({executions:[{job_id:p.job.job_id,execution_id:p.run.execution_id}]}));const data=take(await this.api.compareModules({body:{groups:request,reference}}));if(data.reference!==reference||data.recipe!==s.recipe||data.process_type!==s.process_type||data.groups.length!==request.length||data.groups.some(x=>x.selected_count!==1)||data.cells.some(c=>c.group_index<0||c.group_index>=picks.length))throw Error('모듈 비교 응답 범위 불일치');if(valid())this.patch({modules:data})})}
 clearSource(){this.sourcing++;this.sampling++;this.patch({source:null,sample:null})}
 // -494: 원문은 화면 전체의 확인 중(busy)과 따로 읽고, 앞 원문은 새 원문이 올 때까지 둔다(지웠다 다시 그리면 화면이 튄다). 칸을 고를 때마다 다른 버튼이 잠기거나 '확인 중'이 뜨지 않게
 source(job_id:string,event_id:string){const n=++this.sourcing;return this.excerpt(job_id,event_id,()=>!this.disposed&&n===this.sourcing,source=>({source}))}
 // -494: 고른 칸과 같은 항목을 정상 기준 표본 공정에서 읽은 원문. 이 공정 원문과 나란히 보인다
 sampleSource(job_id:string,event_id:string){const n=++this.sampling;return this.excerpt(job_id,event_id,()=>!this.disposed&&n===this.sampling,sample=>({sample}))}
 private async excerpt(job_id:string,event_id:string,valid:()=>boolean,put:(data:ApiSourceExcerpt)=>Partial<State>){try{const data=take(await this.api.getSource({path:{job_id},query:{event_id,before:3,after:3}}));if(data.job_id!==job_id||data.event_id!==event_id)throw Error('요청과 다른 원문 응답');if(valid())this.patch({...put(data),error:''})}catch(e){if(valid())this.patch({error:e instanceof Error?e.message:'원문 조회 실패'})}}
 dispose=()=>{this.disposed=true;this.serial++;this.picking++}
}

// -324: 모듈 비교는 다른 메뉴에 다녀와도 고른 공정·결과를 유지한다(패치 비교 patchModel과 같은 방식). 히트맵은 화면마다 새 모델
let kept:ComparisonModel|null=null
export const moduleComparisonModel=(api:ComparisonApi)=>kept?.api===api?kept:(kept=new ComparisonModel(api))
