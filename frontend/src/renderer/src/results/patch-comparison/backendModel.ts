import type { BackendApi, BackendResult } from '../../../../shared/backend.ts'
import type { ApiExecution, ApiJobListItem, ApiJobListPage, ApiJobProgress, ApiPatchComparison } from '../../../../shared/api-types.ts'
import { scope } from '../comparison-api/model.ts'
import { withoutDeletedAnalyses } from '../deletedAnalyses.ts'
import { explainError } from '../../components/error-info.ts'

// -307: A/B 분석(날)을 고르고, 레시피·공정 종류 하나에서 양쪽 공정을 직접 고른다. 여러 개를 고르면 그 평균으로 비교한다
export type PatchApi=Pick<BackendApi,'listJobs'|'listExecutions'|'comparePatches'>
import { defaultComparisonLimits, type ComparisonLimits } from '../comparisonBands.ts'

export type PatchSide='before'|'after'
const errors:Record<string,string>={BASELINE_SCOPE_MISMATCH:'같은 모듈의 완료 분석만 비교 가능',BASELINE_SAMPLE_INVALID:'완료한 전체 분석의 공정만 비교 가능',QUERY_BUDGET_EXCEEDED:'조회 한도 초과',RESOURCE_NOT_FOUND:'분석을 찾지 못함',CURSOR_STALE:'목록 변경, 다시 조회',BACKEND_NOT_READY:'백엔드 연결 확인 필요'}
function take<T>(r:BackendResult<T>):T{if(r.ok)return r.data;throw Error(explainError(r.error,Object.hasOwn(errors,r.error.code)?errors[r.error.code]:undefined,'패치 비교 요청 실패'))}
// Run~End가 다 있는(paired) 공정만 고를 수 있다(공정 안 범위가 있어야 센다). 중단 공정도 고를 수 있다: 패치 뒤 중단이 가장 먼저 볼 변화다.
// 수행 시간은 서버가 SUCCESS만 쓰므로 중단 공정은 횟수 비교에만 들어간다
export const patchScope=(x:ApiExecution)=>{const s=x.pairing_status==='paired'?scope(x):null;return s?`${s.recipe} · ${s.process_type}`:''}
export type PatchState={busy:boolean;error:string;jobs:ApiJobListPage|null;before:ApiJobListItem|null;after:ApiJobListItem|null;runs:Record<PatchSide,ApiExecution[]|null>;scope:string;picked:Record<PatchSide,string[]>;limits:ComparisonLimits;result:ApiPatchComparison|null}
// Log day is the comparison timeline; repeated analyses of one day use their creation time.
export function patchIsLater(before:ApiJobListItem,after:ApiJobListItem){
 const day=(value:string)=>{if(!/^\d{8}$/.test(value))return null;const n=Date.parse(`${value.slice(0,4)}-${value.slice(4,6)}-${value.slice(6)}T00:00:00Z`);return Number.isFinite(n)&&new Date(n).toISOString().slice(0,10).replaceAll('-','')===value?n:null}
 const a=day(before.target_date),b=day(after.target_date)
 if(a===null||b===null)return false
 if(b!==a)return b>a
 const at=Date.parse(before.created_at),bt=Date.parse(after.created_at)
 return Number.isFinite(at)&&Number.isFinite(bt)&&bt>at
}
const pairProblem=(before:ApiJobListItem|null,after:ApiJobListItem|null)=>!before||!after?'패치 버전 A·B 분석 선택 필요':before.job_id===after.job_id?'서로 다른 두 분석 선택 필요':before.module_id!==after.module_id?'같은 모듈의 분석만 비교 가능':!before.profile_version||before.profile_version!==after.profile_version?'같은 프로파일 버전의 분석만 비교 가능':!patchIsLater(before,after)?'B는 A보다 이후 분석만 선택 가능':''
export function patchBlocked(s:Pick<PatchState,'before'|'after'|'scope'|'picked'>){const pair=pairProblem(s.before,s.after);if(pair)return pair;if(!s.scope)return '레시피·공정 선택 필요';if(!s.picked.before.length)return 'A 공정 1개 이상 선택 필요';if(!s.picked.after.length)return 'B 공정 1개 이상 선택 필요';return ''}
export const patchOptions=(s:Pick<PatchState,'jobs'|'before'|'after'>,side:PatchSide)=>side==='before'?(s.jobs?.items??[]):(s.jobs?.items??[]).filter(x=>s.before&&x.job_id!==s.before.job_id&&x.module_id===s.before.module_id&&!!s.before.profile_version&&x.profile_version===s.before.profile_version&&patchIsLater(s.before,x))
export class BackendPatchModel{
 private state:PatchState={busy:false,error:'',jobs:null,before:null,after:null,runs:{before:null,after:null},scope:'',picked:{before:[],after:[]},limits:defaultComparisonLimits,result:null}
 private listeners=new Set<()=>void>();private serial=0;private loads={before:0,after:0};readonly api:PatchApi
 constructor(api:PatchApi){this.api=api}
 snapshot=()=>this.state
 subscribe=(fn:()=>void)=>{this.listeners.add(fn);return()=>{this.listeners.delete(fn)}}
 private patch(p:Partial<PatchState>){this.state={...this.state,...p};this.listeners.forEach(fn=>fn())}
 private invalidate(p:Partial<PatchState>={}){this.serial++;this.patch({busy:false,error:'',result:null,...p})}
 removeJob(id:string){
  const s=this.state,before=s.before?.job_id===id,after=s.after?.job_id===id,jobs=s.jobs?{...s.jobs,items:s.jobs.items.filter(j=>j.job_id!==id)}:null
  if(!before&&!after){this.patch({jobs});return}
  if(before)this.loads.before++
  if(after)this.loads.after++
  const nextBefore=before?null:s.before,nextAfter=after?null:s.after
  this.invalidate({jobs,before:nextBefore,after:nextAfter,runs:{before:before?null:s.runs.before,after:after?null:s.runs.after},picked:{before:before?[]:s.picked.before,after:after?[]:s.picked.after},...(!nextBefore&&!nextAfter?{scope:''}:{})})
 }
 private async request<T>(fetch:()=>Promise<BackendResult<T>>,check:(data:T)=>void,save:(data:T)=>void):Promise<T|undefined>{const n=++this.serial;this.patch({busy:true,error:''});try{const data=take(await fetch());if(n!==this.serial)return;check(data);const copy=structuredClone(data);save(copy);return copy}catch(e){if(n===this.serial)this.patch({error:e instanceof Error?e.message:'패치 비교 요청 실패'})}finally{if(n===this.serial)this.patch({busy:false})}}
 // 화면을 다시 열면(다른 메뉴에 다녀오거나 다른 결과를 열어도) 고른 A/B·공정·결과를 그대로 둔다. A가 비어 있을 때만 연 결과로 채운다
 initialize(seed?:ApiJobProgress|null){const initial=this.state.jobs?Promise.resolve():this.jobs(),serial=this.serial;return initial.then(()=>{if(serial===this.serial&&seed&&this.state.jobs?.items.some(x=>x.job_id===seed.job_id)&&!this.state.before)return this.choose('before',seed.job_id)})}
 jobs(cursor?:string){this.invalidate({jobs:null});return this.request(()=>this.api.listJobs({query:{status:'completed',mode:'full',limit:100,...(cursor?{cursor}:{})}}),data=>{if(data.items.some(x=>x.status!=='completed'||x.mode!=='full')||new Set(data.items.map(x=>x.job_id)).size!==data.items.length)throw Error('분석 목록 범위가 다름')},jobs=>this.patch({jobs:{...jobs,items:withoutDeletedAnalyses(this.api,jobs.items)}}))}
 choose(side:PatchSide,id:string){
  const job=id?this.state.jobs?.items.find(x=>x.job_id===id):null;if(id&&!job)return
  if(side==='after'&&job){const error=pairProblem(this.state.before,job);if(error){this.patch({error});return}}
  const clearAfter=side==='before'&&this.state.after&&(!job||Boolean(pairProblem(job,this.state.after)))
  if(clearAfter)this.loads.after++
  this.invalidate({[side]:job??null,picked:{...this.state.picked,[side]:[],...(clearAfter?{after:[]}:{})},...(clearAfter?{after:null,runs:{...this.state.runs,after:null}}:{})})
  return this.load(side)
 }
 // 수행 시간 판정 경계(%). 받은 결과를 다시 칠할 뿐 다시 요청하지 않는다
 setLimit(key:'orange'|'red',value:number){if(Number.isFinite(value)&&value>=0)this.patch({limits:{...this.state.limits,[key]:value}})}
 setScope(value:string){this.invalidate({scope:value,picked:{before:[],after:[]}})}
 pick(side:PatchSide,id:string){if(this.state.busy||!this.state.runs[side]?.some(x=>x.execution_id===id&&patchScope(x)===this.state.scope))return;const now=this.state.picked[side];this.invalidate({picked:{...this.state.picked,[side]:now.includes(id)?now.filter(x=>x!==id):[...now,id]}})}
 pickAll(side:PatchSide,selected:boolean){
  const s=this.state;if(s.busy||!s.scope||!s.runs[side])return
  const ids=selected?s.runs[side].filter(x=>patchScope(x)===s.scope).map(x=>x.execution_id):[],now=s.picked[side]
  if(ids.length===now.length&&ids.every(id=>now.includes(id)))return
  this.invalidate({picked:{...s.picked,[side]:ids}})
 }
 swap(){const s=this.state;if(s.before&&s.after){const error=pairProblem(s.after,s.before);if(error){this.patch({error});return}}this.loads.before++;this.loads.after++;this.invalidate({before:s.after,after:s.before,runs:{before:s.runs.after,after:s.runs.before},picked:{before:s.picked.after,after:s.picked.before}});return Promise.all((['before','after'] as const).filter(side=>this.state[side]&&!this.state.runs[side]).map(side=>this.load(side)))}
 compare(){if(this.state.busy)return;const blocked=patchBlocked(this.state);if(blocked){this.patch({error:blocked});return}const {before,after,picked}=this.state,refs=(job:ApiJobListItem,ids:string[])=>ids.map(execution_id=>({job_id:job.job_id,execution_id}));this.invalidate();return this.request(()=>this.api.comparePatches({body:{before:{executions:refs(before!,picked.before)},after:{executions:refs(after!,picked.after)}}}),data=>{if(data.before_jobs!==1||data.after_jobs!==1||data.before_processes!==picked.before.length||data.after_processes!==picked.after.length)throw Error('비교 응답의 A/B 공정이 선택과 다름')},result=>this.patch({result}))}
 // 한쪽 공정 목록 읽기. 비교 요청과 따로 센다(A를 읽는 중에 B를 골라도 A가 버려지지 않게)
 private async load(side:PatchSide){const job=this.state[side],n=++this.loads[side];this.patch({runs:{...this.state.runs,[side]:null}});if(!job)return;try{const items=await this.processes(job.job_id);if(n===this.loads[side]&&this.state[side]?.job_id===job.job_id)this.patch({runs:{...this.state.runs,[side]:items}})}catch(e){if(n===this.loads[side])this.patch({error:e instanceof Error?e.message:'공정 목록 읽기 실패'})}}
 private async processes(job_id:string){const items:ApiExecution[]=[];let cursor:string|undefined;do{const p=take(await this.api.listExecutions({path:{job_id},query:{execution_type:'process',limit:500,...(cursor?{cursor}:{})}}));if(p.items.some(x=>x.job_id!==job_id||x.execution_type!=='process'))throw Error('공정 목록 범위가 다름');items.push(...p.items);if(items.length>500)throw Error('한 분석의 공정은 500개까지');cursor=p.page.next_cursor||undefined}while(cursor);return items}
}

// 앱이 켜져 있는 동안 하나만 쓴다(결과 화면은 결과를 바꿀 때마다 새로 그려져 상태를 잃는다)
let kept:BackendPatchModel|null=null
export const patchModel=(api:PatchApi)=>kept?.api===api?kept:(kept=new BackendPatchModel(api))
