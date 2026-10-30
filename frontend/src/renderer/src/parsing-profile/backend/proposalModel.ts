import type { BackendApi, BackendResult } from '../../../../shared/backend.ts'
import type { ApiLogFilePage, ApiSampleFile } from '../../../../shared/api-types.ts'
import type { LogSelection } from '../../log-selection/types.ts'

type Api = Pick<BackendApi,'getSettings'|'listCatalogFiles'|'proposeProfile'>
export const sampleKey = (file: {source_root:string;source_file:string}) => JSON.stringify([file.source_root,file.source_file])
export const proposalKinds = ['sequence','submodule','alarm'] as const
const messages:Record<string,string> = {
  AI_UNAVAILABLE:'AI 프로파일 생성기가 연결되지 않았어요. 담당자 연결 후 다시 시도하거나 수동으로 등록해 주세요.',
  AI_DISABLED:'분석 설정에서 AI 사용이 꺼져 있어요. 설정을 확인해 주세요.',
  AI_TIMEOUT:'AI 제안 시간이 초과됐어요. 목록에서 저장 여부를 확인한 뒤 다시 요청해 주세요.',
  BUSY:'다른 AI 제안이 진행 중이에요. 잠시 후 다시 시도해 주세요.',
  RESOURCE_IN_USE:'같은 이름과 버전이 이미 있어요. 기존 후보를 조회하거나 버전을 올려 주세요.',
  SOURCE_CHANGED:'선택한 파일이나 설정이 바뀌었어요. 파일 목록을 다시 조회해 주세요.',
  CURSOR_STALE:'파일 목록이 바뀌었어요. 처음부터 다시 조회하고 표본을 선택해 주세요.',
  UNSUPPORTED_PROFILE:'AI 후보가 규칙·파일 검사를 통과하지 못했어요. 표본과 요청 내용을 확인해 주세요.',
  TOKEN_BUDGET_EXCEEDED:'선택한 표본이 AI 입력 한도를 넘었어요. 파일 수를 줄여 주세요.',
}
function unwrap<T>(response:BackendResult<T>):T {
  if(response.ok)return response.data
  throw Error(messages[response.error.code]||`요청을 마치지 못했어요 (${response.error.code}). 프로파일 목록에서 저장 여부를 확인해 주세요.`)
}
interface State { page:ApiLogFilePage|null; selected:ApiSampleFile[]; loading:boolean; working:boolean; error:string; name:string; version:number; instructions:string; consent:boolean }
export class ProposalModel {
  private state:State
  private api:Api; private logs:LogSelection; private serial=0; private disposed=false
  private listeners=new Set<()=>void>()
  constructor(api:Api,logs:LogSelection,name='',version=1,instructions='') {
    this.api=api;this.logs=structuredClone(logs)
    this.state={page:null,selected:[],loading:false,working:false,error:'',name,version,instructions,consent:false}
  }
  snapshot=()=>this.state
  subscribe=(fn:()=>void)=>{this.listeners.add(fn);return()=>{this.listeners.delete(fn)}}
  private patch(value:Partial<State>){if(!this.disposed){this.state={...this.state,...value};this.listeners.forEach(fn=>fn())}}
  initialize(){this.disposed=false;this.serial++;this.patch({loading:false,working:false});void this.load()}
  edit(value:Partial<Pick<State,'name'|'version'|'instructions'|'consent'>>){if(!this.state.working)this.patch({...value,error:''})}
  choose(file: {source_root:string;source_file:string},kind:string){
    if(this.state.working||this.state.loading||!this.state.page?.items.some(row=>sampleKey(row)===sampleKey(file)))return
    const rest=this.state.selected.filter(row=>sampleKey(row)!==sampleKey(file))
    if(kind&&!proposalKinds.includes(kind as ApiSampleFile['log_type']))return
    if(kind&&rest.length>=20){this.patch({error:'표본은 전체 20개까지 선택할 수 있어요.'});return}
    this.patch({selected:kind?[...rest,{source_root:file.source_root,source_file:file.source_file,log_type:kind as ApiSampleFile['log_type']}]:rest,error:''})
  }
  async load(cursor?:string){
    if(this.state.working||this.state.loading||this.disposed)return
    const serial=++this.serial;this.patch({loading:true,error:'',...(!cursor?{selected:[]}:{}),page:null})
    try{
      const page=unwrap(await this.api.listCatalogFiles({query:{module_id:this.logs.moduleId,target_date:this.logs.date,limit:100,...(cursor?{cursor}:{})}}))
      if(serial!==this.serial||this.disposed)return
      if(page.page.provisional||new Set(page.items.map(sampleKey)).size!==page.items.length)throw Error('파일 목록을 확정하지 못했어요. 다시 조회해 주세요.')
      this.patch({page:structuredClone(page),loading:false})
    }catch(error){if(serial===this.serial)this.patch({loading:false,selected:[],error:error instanceof Error?error.message:'파일 목록 조회 실패'})}
  }
  reason(){const s=this.state
    if(s.working||s.loading)return '요청을 처리하고 있어요.'
    if(!s.page)return '파일 목록을 먼저 조회해 주세요.'
    if(!s.name.trim()||s.name.trim().length>200||!Number.isSafeInteger(s.version)||s.version<1)return '이름과 1 이상의 정수 버전을 입력해 주세요.'
    if(s.instructions.length>2000)return '추가 요청은 2000자 이내로 입력해 주세요.'
    if(!proposalKinds.every(kind=>s.selected.some(file=>file.log_type===kind)))return 'Sequence·Submodule·Alarm 표본을 각각 1개 이상 지정해 주세요.'
    if(!s.consent)return '선택한 표본으로 AI 제안을 요청하는 데 동의해 주세요.'
    return ''
  }
  async propose():Promise<string|null>{
    if(this.reason()||this.disposed)return null
    const serial=++this.serial,s=structuredClone(this.state);this.patch({working:true,error:''})
    try{
      const settings=unwrap(await this.api.getSettings({}));if(serial!==this.serial||this.disposed)return null
      const module=settings.modules.find(row=>row.module_id===this.logs.moduleId)
      if(!module||module.root.path_template.replaceAll('{날짜}',this.logs.date)!==this.logs.resolvedPath)throw Error(messages.SOURCE_CHANGED)
      if(!settings.defaults.ai_enabled)throw Error(messages.AI_DISABLED)
      const response=await this.api.proposeProfile({body:{name:s.name.trim(),version:s.version,samples:{module_id:this.logs.moduleId,target_date:this.logs.date,files:s.selected},instructions:s.instructions.trim()}})
      if(serial!==this.serial||this.disposed)return null
      const record=unwrap(response)
      if(!response.ok||!response.etag||!record.profile_version||record.profile.name!==s.name.trim()||record.profile.version!==s.version||record.profile.source!=='llm'||record.profile.status!=='draft'||record.validation!==null)throw Error('후보 응답을 확인하지 못했어요. 목록에서 저장 여부를 확인해 주세요.')
      this.patch({working:false});return record.profile_version
    }catch(error){if(serial===this.serial)this.patch({working:false,error:error instanceof Error?error.message:'AI 제안 요청 실패'});return null}
  }
  dispose=()=>{this.disposed=true;this.serial++}
}
