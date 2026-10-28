import type { ApiPathTemplateResult } from '../../../shared/api-types.ts'
import type { FolderSelection } from '../../../shared/desktop.ts'
import { pathProblem } from './model.ts'

export type InferPath=(pm:string,path:string,date:string,signal:AbortSignal)=>Promise<ApiPathTemplateResult>
export function today(){const value=new Date();return `${value.getFullYear()}-${String(value.getMonth()+1).padStart(2,'0')}-${String(value.getDate()).padStart(2,'0')}`}
export function dateValue(date:string){
  if(!/^\d{4}-\d{2}-\d{2}$/.test(date))return ''
  const parsed=new Date(date+'T00:00:00Z')
  return Number.isFinite(parsed.getTime())&&parsed.toISOString().slice(0,10)===date?date.replaceAll('-',''):''
}
interface State {pm:string;date:string;path:string;picking:boolean;loading:boolean;result:ApiPathTemplateResult|null;candidate:string;error:string;notice:string}
export class PathTemplateModel {
  private infer:InferPath
  private serial=0
  private abort?:AbortController
  private listeners=new Set<()=>void>()
  private state:State
  constructor(infer:InferPath,pm:string,date=today()){this.infer=infer;this.state={pm,date,path:'',picking:false,loading:false,result:null,candidate:'',error:'',notice:''}}
  snapshot=()=>this.state
  subscribe=(fn:()=>void)=>{this.listeners.add(fn);return()=>{this.listeners.delete(fn)}}
  private patch(change:Partial<State>){this.state={...this.state,...change};this.listeners.forEach(fn=>fn())}
  private invalidate(){this.serial++;this.abort?.abort()}
  configure(pm:string){if(pm!==this.state.pm){this.invalidate();this.patch({pm,picking:false,loading:false,result:null,candidate:'',error:'',notice:''})}}
  edit(field:'date'|'path',value:string){this.invalidate();this.patch({[field]:value,picking:false,loading:false,result:null,candidate:'',error:'',notice:''})}
  busy(){return this.state.picking||this.state.loading}
  reason(){const s=this.state;return !s.pm.trim()||s.pm.trim()!==s.pm||s.pm.toLowerCase()==='alarm'?'모듈 이름을 먼저 입력해 주세요.':!dateValue(s.date)?'선택 폴더의 유효한 로그 날짜를 입력해 주세요.':''}
  async pick(choose:()=>Promise<FolderSelection>){
    if(this.busy()||this.reason())return
    const serial=++this.serial;this.patch({picking:true,error:'',notice:''})
    try{const value=await choose();if(serial!==this.serial)return
      if(value.status==='cancelled'){this.patch({picking:false,notice:'폴더 선택을 취소했어요. 기존 경로와 후보를 유지해요.'});return}
      if(value.status==='error')throw Error(value.message)
      this.patch({path:value.path,picking:false,result:null,candidate:''});await this.lookup()
    }catch(error){if(serial===this.serial)this.patch({picking:false,error:error instanceof Error?error.message:'폴더를 선택하지 못했어요.'})}
  }
  async lookup(){
    if(this.busy())return
    const s=this.state,reason=this.reason();if(reason||!s.path.trim()){this.patch({error:reason||'날짜가 포함된 실제 폴더를 고르거나 경로를 입력해 주세요.'});return}
    this.invalidate();const serial=this.serial,signal=(this.abort=new AbortController()).signal
    this.patch({loading:true,result:null,candidate:'',error:'',notice:''})
    try{const result=await this.infer(s.pm,s.path,dateValue(s.date),signal);if(serial!==this.serial)return
      if(!['matched','ambiguous','not_found'].includes(result.state)||!Array.isArray(result.candidates)||result.candidates.length>20||new Set(result.candidates).size!==result.candidates.length||result.candidates.some(candidate=>typeof candidate!=='string'||Boolean(pathProblem(candidate))||candidate.replace('{날짜}',dateValue(s.date))!==s.path)||(result.state==='matched'&&result.candidates.length!==1)||(result.state==='ambiguous'&&result.candidates.length<2)||(result.state==='not_found'&&result.candidates.length))throw Error('날짜 경로 후보 응답 형식을 확인해 주세요.')
      this.patch({loading:false,result:structuredClone(result),notice:result.state==='not_found'?'선택한 날짜를 경로에서 찾지 못했어요. 로그 날짜·폴더를 다시 확인하거나 경로 틀을 직접 입력해 주세요.':result.state==='ambiguous'?'날짜가 여러 위치에 있어요. 바꿀 위치에 맞는 후보 하나를 선택해 주세요.':'날짜 경로 후보를 찾았어요. 확인 후 적용해 주세요.'})
    }catch(error){if(serial===this.serial)this.patch({loading:false,error:error instanceof Error?error.message:'날짜 경로 후보 조회에 실패했어요.'})}
  }
  choose(candidate:string){if(!this.busy()&&this.state.result?.candidates.includes(candidate))this.patch({candidate})}
  selected(pm:string){return !this.busy()&&pm===this.state.pm&&this.state.result?.candidates.includes(this.state.candidate)?this.state.candidate:null}
  dispose=()=>{this.invalidate()}
}
