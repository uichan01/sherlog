import type { ApiPmCandidateResult } from '../../../shared/api-types.ts'

type Read = (path:string,date:string,signal:AbortSignal)=>Promise<ApiPmCandidateResult>
export class PmCandidatesModel {
  private serial=0
  private controller?:AbortController
  private listeners=new Set<()=>void>()
  private state={loading:false,error:'',result:null as ApiPmCandidateResult|null}
  private read:Read
  constructor(read:Read){this.read=read}
  snapshot=()=>this.state
  subscribe=(fn:()=>void)=>{this.listeners.add(fn);return()=>{this.listeners.delete(fn)}}
  private patch(change:Partial<typeof this.state>){this.state={...this.state,...change};this.listeners.forEach(fn=>fn())}
  reset=()=>{this.serial++;this.controller?.abort();this.patch({loading:false,error:'',result:null})}
  async load(path:string,date:string){
    this.reset();const serial=this.serial,signal=(this.controller=new AbortController()).signal
    this.patch({loading:true})
    try{const result=await this.read(path,date,signal);if(serial!==this.serial)return
      if(!['single','multiple','none'].includes(result.state)||!Array.isArray(result.candidates)||new Set(result.candidates.map(row=>row.pm)).size!==result.candidates.length||result.candidates.some(row=>!row.pm?.trim()||!Number.isSafeInteger(row.line_count)||row.line_count<1||!row.evidence?.length||row.evidence.some(ref=>!ref.source_file||!Number.isSafeInteger(ref.line_no)||ref.line_no<1))||(result.state==='single'&&result.candidates.length!==1)||(result.state==='multiple'&&result.candidates.length<2)||(result.state==='none'&&result.candidates.length)||![result.sampled_files,result.sampled_lines].every(n=>Number.isSafeInteger(n)&&n>=0))throw Error('PM 이름 후보 응답을 확인해 주세요.')
      this.patch({loading:false,result:structuredClone(result)})
    }catch(error){if(serial===this.serial)this.patch({loading:false,error:error instanceof Error?error.message:'이름 후보 조회 실패'})}
  }
}
