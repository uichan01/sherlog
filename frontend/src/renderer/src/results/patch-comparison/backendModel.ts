import type { BackendApi, BackendResult } from '../../../../shared/backend.ts'
import type { ApiExecutionRef, ApiJobListItem, ApiJobListPage, ApiJobProgress, ApiPatchComparison } from '../../../../shared/api-types.ts'

// -280: the API takes picked processes; this screen still picks two days and sends every process of each
export type PatchApi=Pick<BackendApi,'listJobs'|'getJob'|'listExecutions'|'comparePatches'>
const errors:Record<string,string>={BASELINE_SCOPE_MISMATCH:'같은 설비의 같은 모듈에서 완료한 분석을 선택해 주세요.',BASELINE_SAMPLE_INVALID:'완료한 전체 분석만 비교할 수 있어요.',QUERY_BUDGET_EXCEEDED:'조회 한도를 초과했어요. 분석 범위를 줄여 주세요.',RESOURCE_NOT_FOUND:'선택한 분석을 찾지 못했어요. 목록을 다시 조회해 주세요.',CURSOR_STALE:'목록이 변경되거나 페이지가 만료됐어요. 첫 페이지부터 다시 조회해 주세요.',BACKEND_NOT_READY:'백엔드 연결을 확인한 뒤 다시 시도해 주세요.'}
function take<T>(r:BackendResult<T>):T{if(r.ok)return r.data;throw Error(`${Object.hasOwn(errors,r.error.code)?errors[r.error.code]:'패치 비교 요청을 완료하지 못했어요.'} (${r.error.code})`)}
export type PatchState={busy:boolean;error:string;jobs:ApiJobListPage|null;before:ApiJobListItem|null;after:ApiJobListItem|null;result:ApiPatchComparison|null}
export function patchBlocked(s:Pick<PatchState,'before'|'after'>){if(!s.before||!s.after)return '패치 전(A)과 패치 후(B) 분석을 선택해 주세요.';if(s.before.job_id===s.after.job_id)return '서로 다른 두 분석을 선택해 주세요.';if(s.before.module_id!==s.after.module_id)return '같은 설비의 같은 모듈을 선택해 주세요.';return ''}
export class BackendPatchModel{
 private state:PatchState={busy:false,error:'',jobs:null,before:null,after:null,result:null}
 private listeners=new Set<()=>void>();private serial=0;private disposed=false;private api:PatchApi
 constructor(api:PatchApi){this.api=api}
 snapshot=()=>this.state
 subscribe=(fn:()=>void)=>{this.listeners.add(fn);return()=>{this.listeners.delete(fn)}}
 private patch(p:Partial<PatchState>){this.state={...this.state,...p};this.listeners.forEach(fn=>fn())}
 private invalidate(p:Partial<PatchState>={}){this.serial++;this.patch({busy:false,error:'',result:null,...p})}
 private async request<T>(fetch:()=>Promise<BackendResult<T>>,check:(data:T)=>void,save:(data:T)=>void):Promise<T|undefined>{const n=++this.serial;this.patch({busy:true,error:''});try{const data=take(await fetch());if(this.disposed||n!==this.serial)return;check(data);const copy=structuredClone(data);save(copy);return copy}catch(e){if(!this.disposed&&n===this.serial)this.patch({error:e instanceof Error?e.message:'패치 비교 요청 실패'})}finally{if(!this.disposed&&n===this.serial)this.patch({busy:false})}}
 initialize(seed?:ApiJobProgress){this.disposed=false;const initial=this.jobs(),serial=this.serial;return initial.then(()=>{if(!this.disposed&&serial===this.serial&&seed&&this.state.jobs?.items.some(x=>x.job_id===seed.job_id)&&!this.state.before)this.choose('before',seed.job_id)})}
 jobs(cursor?:string){this.invalidate({jobs:null});return this.request(()=>this.api.listJobs({query:{status:'completed',mode:'full',limit:100,...(cursor?{cursor}:{})}}),data=>{if(data.items.some(x=>x.status!=='completed'||x.mode!=='full')||new Set(data.items.map(x=>x.job_id)).size!==data.items.length)throw Error('비교할 작업 목록 범위가 달라요.')},jobs=>this.patch({jobs}))}
 choose(side:'before'|'after',id:string){const job=id?this.state.jobs?.items.find(x=>x.job_id===id):null;if(id&&!job)return;this.invalidate({[side]:job??null})}
 swap(){this.invalidate({before:this.state.after,after:this.state.before})}
 compare(){if(this.state.busy)return;const blocked=patchBlocked(this.state);if(blocked){this.patch({error:blocked});return}const before=this.state.before!,after=this.state.after!;this.invalidate();let sent:[number,number]=[0,0];return this.request(async()=>{const sides=[await this.processes(before.job_id),await this.processes(after.job_id)];sent=[sides[0].length,sides[1].length];return this.api.comparePatches({body:{before:{executions:sides[0]},after:{executions:sides[1]}}})},data=>{if(data.before_jobs!==1||data.after_jobs!==1||data.before_processes!==sent[0]||data.after_processes!==sent[1])throw Error('비교 응답의 A/B 분석이 선택과 달라요.')},result=>this.patch({result}))}
 private async processes(job_id:string){const refs:ApiExecutionRef[]=[];let cursor:string|undefined;do{const p=take(await this.api.listExecutions({path:{job_id},query:{execution_type:'process',limit:500,...(cursor?{cursor}:{})}}));if(p.items.some(x=>x.job_id!==job_id||x.execution_type!=='process'))throw Error('공정 목록 범위가 달라요.');refs.push(...p.items.map(x=>({job_id,execution_id:x.execution_id})));if(refs.length>500)throw Error('한 분석은 공정 500개까지 비교할 수 있어요.');cursor=p.page.next_cursor||undefined}while(cursor);if(!refs.length)throw Error('분석에 비교할 공정이 없어요.');return refs}
 open(side:'before'|'after'){if(this.state.busy)return;const selected=this.state[side];if(!selected)return;return this.request(()=>this.api.getJob({path:{job_id:selected.job_id}}),job=>{if(job.job_id!==selected.job_id||job.module_id!==selected.module_id||job.profile_version!==selected.profile_version||job.target_date!==selected.target_date||job.status!=='completed'||job.mode!=='full')throw Error('원본 분석 상태가 변경됐어요. 목록을 다시 조회해 주세요.')},()=>{})}
 dispose=()=>{this.disposed=true;this.serial++}
}
