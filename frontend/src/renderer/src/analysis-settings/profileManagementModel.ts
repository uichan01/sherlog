import type { BackendApi, BackendResult } from '../../../shared/backend.ts'
import type { ApiProfileSummaryPage, ApiProfileRecord } from '../../../shared/api-types.ts'
import { explainError } from '../components/error-info.ts'
export type ManagementApi=Pick<BackendApi,'listProfiles'|'getProfile'>
export type ProfileFilter=''|'draft'|'validated'|'approved'
function value<T>(r:BackendResult<T>){if(r.ok)return r.data;throw Error(explainError(r.error,r.error.code==='CURSOR_STALE'?'목록 변경 · 다시 조회':undefined,'프로파일 조회 실패'))}
interface State {filter:ProfileFilter;page:ApiProfileSummaryPage|null;listing:boolean;listError:string;id:string;record:ApiProfileRecord|null;loading:boolean;error:string}
export class ProfileManagementModel{
  private api:ManagementApi;private listSerial=0;private detailSerial=0
  private state:State={filter:'',page:null,listing:false,listError:'',id:'',record:null,loading:false,error:''}
  private listeners=new Set<()=>void>()
  constructor(api:ManagementApi){this.api=api}
  snapshot=()=>this.state
  subscribe=(fn:()=>void)=>{this.listeners.add(fn);return()=>{this.listeners.delete(fn)}}
  private patch(change:Partial<State>){this.state={...this.state,...change};this.listeners.forEach(fn=>fn())}
  async load(cursor?:string){const serial=++this.listSerial;this.detailSerial++;const filter=this.state.filter;this.patch({listing:true,page:null,listError:'',record:null,id:'',loading:false,error:''})
    try{const page=value(await this.api.listProfiles({query:{limit:100,...(filter?{status:filter}:{}),...(cursor?{cursor}:{})}}));if(serial!==this.listSerial)return
      if(page.page.provisional||new Set(page.items.map(row=>row.profile_version)).size!==page.items.length||page.items.some(row=>filter&&row.status!==filter))throw Error('프로파일 목록 오류')
      this.patch({page:structuredClone(page),listing:false})
    }catch(error){if(serial===this.listSerial)this.patch({listing:false,listError:error instanceof Error?error.message:'프로파일 조회 실패'})}
  }
  filter(value:ProfileFilter){this.patch({filter:value});return this.load()}
  async select(id:string){const serial=++this.detailSerial;this.patch({id,record:null,loading:true,error:''})
    try{const record=value(await this.api.getProfile({query:{profile_version:id}}));if(serial!==this.detailSerial)return;if(record.profile_version!==id)throw Error('상세 응답 불일치');this.patch({record:structuredClone(record),loading:false})}
    catch(error){if(serial===this.detailSerial)this.patch({loading:false,error:error instanceof Error?error.message:'프로파일 상세 조회 실패'})}
  }
  dispose=()=>{this.listSerial++;this.detailSerial++}
}
