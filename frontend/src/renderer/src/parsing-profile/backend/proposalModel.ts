import type { BackendApi, BackendResult } from '../../../../shared/backend.ts'
import type { ApiLogFilePage, ApiSampleFile, ApiSettings } from '../../../../shared/api-types.ts'
import type { LogSelection } from '../../log-selection/types.ts'

type Api = Pick<BackendApi,'getSettings'|'listCatalogFiles'|'proposeProfile'>
export const sampleKey = (file: {source_root:string;source_file:string}) => JSON.stringify([file.source_root,file.source_file])
export const proposalKinds = ['sequence','submodule','alarm'] as const
export type SampleSource = 'module' | 'alarm'
export type SampleRef = {source:SampleSource;source_root:string;source_file:string}
type Catalog = {page:ApiLogFilePage|null;loading:boolean;error:string}
const messages:Record<string,string> = {
  AI_UNAVAILABLE:'AI 생성 요청을 처리하지 못했어요. 접속 설정과 분석 엔진 상태를 확인해 주세요.',
  AI_DISABLED:'분석 설정에서 AI 사용이 꺼져 있어요. 설정을 확인해 주세요.',
  AI_TIMEOUT:'AI 제안 시간이 초과됐어요. 목록에서 저장 여부를 확인한 뒤 다시 요청해 주세요.',
  BUSY:'다른 AI 제안이 진행 중이에요. 잠시 후 다시 시도해 주세요.',
  RESOURCE_IN_USE:'같은 이름과 버전이 이미 있어요. 기존 후보를 조회하거나 버전을 올려 주세요.',
  SOURCE_CHANGED:'선택한 파일이나 설정이 바뀌었어요. 파일 목록을 다시 조회해 주세요.',
  CURSOR_STALE:'파일 목록이 바뀌었어요. 처음부터 다시 조회하고 표본을 선택해 주세요.',
  UNSUPPORTED_PROFILE:'AI 후보가 규칙·파일 검사를 통과하지 못했어요. 표본과 요청 내용을 확인해 주세요.',
  TOKEN_BUDGET_EXCEEDED:'선택한 표본이 AI 입력 한도를 넘었어요. 파일 수를 줄여 주세요.',
  ALARM_ROOT_NOT_CONFIGURED:'선택한 설비의 알람 경로가 등록되지 않았어요. 경로 설정을 확인한 뒤 다시 조회해 주세요.',
  ROOT_NOT_FOUND:'등록된 로그 기준 경로를 찾을 수 없어요. 경로 설정을 확인해 주세요.',
  ROOT_ACCESS_DENIED:'로그 경로에 접근할 권한이 없어요. 공유 경로 권한을 확인해 주세요.',
  ROOT_UNAVAILABLE:'로그 경로를 조회하지 못했어요. 연결을 확인한 뒤 다시 조회해 주세요.',
}
function unwrap<T>(response:BackendResult<T>):T {
  if(response.ok)return response.data
  const error=response.error
  let message=messages[error.code]||`요청을 마치지 못했어요 (${error.code}). 프로파일 목록에서 저장 여부를 확인해 주세요.`
  if(error.code==='AI_UNAVAILABLE'){
    // Match only reviewed public server messages. Never echo arbitrary provider text.
    if(error.message==='AI 프로파일 생성기가 연결되지 않았습니다.')message='분석 엔진이 AI 프로파일 생성기를 초기화하지 못했어요. AI 접속 설정을 확인하고 엔진을 재시작해 주세요.'
    else if(error.message==='AI 제공자 또는 토크나이저를 사용할 수 없습니다.')message='AI 입력 준비에 실패했어요. 모델에 맞는 토크나이저와 캐시·실행 환경을 확인해 주세요.'
    else if(error.message==='AI 제공자를 사용할 수 없습니다.')message='AI 생성 요청 처리 중 오류가 발생했어요. 접속 주소·인증·AI 서버 상태를 확인해 주세요.'
  }
  if(error.code==='VALIDATION_ERROR'&&error.details?.some(detail=>detail.field==='samples.files.source_root'))message='선택한 표본의 출처가 등록된 경로와 달라요. 파일 목록을 새로 조회하고 별도 알람 경로의 파일은 알람 목록에서 선택해 주세요.'
  if(typeof error.request_id==='string'&&/^[A-Za-z0-9_-]{1,100}$/.test(error.request_id))message+=` (요청 ID: ${error.request_id})`
  throw Error(message)
}
interface State { catalogs:Record<SampleSource,Catalog>; alarmConfigured:boolean|null; configuring:boolean; selected:ApiSampleFile[]; working:boolean; error:string; name:string; version:number; instructions:string; consent:boolean }
const emptyCatalog=():Catalog=>({page:null,loading:false,error:''})
export class ProposalModel {
  private state:State
  private api:Api; private logs:LogSelection; private serial=0; private disposed=false
  private catalogSerial:Record<SampleSource,number>={module:0,alarm:0}
  private selectionSources=new Map<string,SampleSource>()
  private signature=''
  private listeners=new Set<()=>void>()
  constructor(api:Api,logs:LogSelection,name='',version=1,instructions='') {
    this.api=api;this.logs=structuredClone(logs)
    this.state={catalogs:{module:emptyCatalog(),alarm:emptyCatalog()},alarmConfigured:null,configuring:false,selected:[],working:false,error:'',name,version,instructions,consent:false}
  }
  snapshot=()=>this.state
  subscribe=(fn:()=>void)=>{this.listeners.add(fn);return()=>{this.listeners.delete(fn)}}
  private patch(value:Partial<State>){if(!this.disposed){this.state={...this.state,...value};this.listeners.forEach(fn=>fn())}}
  private catalog(source:SampleSource,value:Partial<Catalog>){this.patch({catalogs:{...this.state.catalogs,[source]:{...this.state.catalogs[source],...value}}})}
  private clearSelections(source?:SampleSource){
    const selected=source?this.state.selected.filter(file=>this.selectionSources.get(sampleKey(file))!==source):[]
    for(const [key,owner] of this.selectionSources)if(!source||owner===source)this.selectionSources.delete(key)
    this.patch({selected})
  }
  private context(settings:ApiSettings){
    const module=settings.modules.find(row=>row.module_id===this.logs.moduleId)
    if(!module||module.root.path_template.replaceAll('{날짜}',this.logs.date)!==this.logs.resolvedPath)throw Error(messages.SOURCE_CHANGED)
    return {module,alarm:settings.alarm_roots?.[module.equipment_id]??null}
  }
  initialize(){this.disposed=false;this.patch({configuring:false,working:false});void this.loadAll()}
  async loadAll(){
    if(this.state.working||this.state.configuring||this.disposed)return
    const serial=++this.serial;this.catalogSerial.module++;this.catalogSerial.alarm++
    this.clearSelections();this.signature=''
    this.patch({configuring:true,error:'',alarmConfigured:null,catalogs:{module:emptyCatalog(),alarm:emptyCatalog()}})
    try{
      const settings=unwrap(await this.api.getSettings({}))
      if(serial!==this.serial||this.disposed)return
      const context=this.context(settings);this.signature=JSON.stringify(context)
      this.patch({configuring:false,alarmConfigured:Boolean(context.alarm)})
      await Promise.all([this.load('module'),...(context.alarm?[this.load('alarm')]:[])])
    }catch(error){if(serial===this.serial)this.patch({configuring:false,error:error instanceof Error?error.message:'설정을 불러오지 못했어요.'})}
  }
  edit(value:Partial<Pick<State,'name'|'version'|'instructions'|'consent'>>){if(!this.state.working)this.patch({...value,error:''})}
  assign(files:SampleRef[],kind:ApiSampleFile['log_type']):boolean{
    if(this.state.working||this.state.configuring||this.disposed||!files.length)return false
    const unique=[...new Map(files.map(file=>[sampleKey(file),file])).values()]
    for(const file of unique){
      const catalog=this.state.catalogs[file.source]
      const known=catalog?.page?.items.some(row=>sampleKey(row)===sampleKey(file))||this.selectionSources.get(sampleKey(file))===file.source&&this.state.selected.some(row=>sampleKey(row)===sampleKey(file))
      if(!known||catalog.loading){this.patch({error:'파일 목록이 바뀌었어요. 현재 목록에서 다시 선택해 주세요.'});return false}
      if(!proposalKinds.includes(kind)||(file.source==='alarm'&&kind!=='alarm')||(file.source==='module'&&this.state.alarmConfigured&&kind==='alarm')){
        this.patch({error:'파일 출처에 맞는 종류로 옮겨 주세요. 별도 알람 경로의 파일은 Alarm 표본으로만 사용할 수 있어요.'});return false
      }
    }
    const keys=new Set(unique.map(sampleKey)),rest=this.state.selected.filter(file=>!keys.has(sampleKey(file)))
    if(rest.length+unique.length>20){this.patch({error:'표본은 전체 20개까지 선택할 수 있어요. 선택할 파일 수를 줄여 주세요.'});return false}
    for(const file of unique)this.selectionSources.set(sampleKey(file),file.source)
    this.patch({selected:[...rest,...unique.map(file=>({source_root:file.source_root,source_file:file.source_file,log_type:kind}))],error:''})
    return true
  }
  remove(files:Pick<SampleRef,'source_root'|'source_file'>[]){
    if(this.state.working||this.state.configuring||this.disposed)return
    const keys=new Set(files.map(sampleKey))
    for(const key of keys)this.selectionSources.delete(key)
    this.patch({selected:this.state.selected.filter(file=>!keys.has(sampleKey(file))),error:''})
  }
  sourceOf(file:Pick<SampleRef,'source_root'|'source_file'>):SampleSource|undefined{return this.selectionSources.get(sampleKey(file))}
  choose(file: {source_root:string;source_file:string},kind:string,source:SampleSource='module'){
    const catalog=this.state.catalogs[source]
    if(this.state.working||this.state.configuring||catalog.loading||!catalog.page?.items.some(row=>sampleKey(row)===sampleKey(file)))return
    const rest=this.state.selected.filter(row=>sampleKey(row)!==sampleKey(file))
    if(kind&&!proposalKinds.includes(kind as ApiSampleFile['log_type']))return
    if(kind&&((source==='alarm'&&kind!=='alarm')||(source==='module'&&this.state.alarmConfigured&&kind==='alarm')))return
    if(kind&&rest.length>=20){this.patch({error:'표본은 전체 20개까지 선택할 수 있어요.'});return}
    if(kind)this.selectionSources.set(sampleKey(file),source);else this.selectionSources.delete(sampleKey(file))
    this.patch({selected:kind?[...rest,{source_root:file.source_root,source_file:file.source_file,log_type:kind as ApiSampleFile['log_type']}]:rest,error:''})
  }
  async load(source:SampleSource='module',cursor?:string){
    if(this.state.working||this.state.configuring||this.state.catalogs[source].loading||this.disposed||!this.signature||(source==='alarm'&&!this.state.alarmConfigured))return
    const serial=++this.catalogSerial[source]
    if(!cursor)this.clearSelections(source)
    this.catalog(source,{loading:true,error:'',page:null})
    try{
      // Module keeps the default source; alarms use the generated BE -294 contract.
      const query:Parameters<Api['listCatalogFiles']>[0]['query']={module_id:this.logs.moduleId,target_date:this.logs.date,limit:100,...(source==='alarm'?{source:'alarm' as const}:{}),...(cursor?{cursor}:{})}
      const response=await this.api.listCatalogFiles({query})
      if(serial!==this.catalogSerial[source]||this.disposed)return
      if(source==='alarm'&&!response.ok&&['VALIDATION_ERROR','INVALID_INPUT'].includes(response.error.code))throw Error('현재 버전은 별도 알람 표본 조회를 지원하지 않아요. 앱과 분석 엔진을 업데이트한 뒤 다시 조회해 주세요.')
      const page=unwrap(response)
      if(page.page.provisional||new Set(page.items.map(sampleKey)).size!==page.items.length)throw Error('파일 목록을 확정하지 못했어요. 다시 조회해 주세요.')
      if(source==='alarm'&&page.items.some(file=>file.source_root!=='alarm'))throw Error('알람 파일의 출처를 확인하지 못했어요. 다시 조회해 주세요.')
      this.catalog(source,{page:structuredClone(page),loading:false})
    }catch(error){if(serial===this.catalogSerial[source]&&!this.disposed){this.clearSelections(source);this.catalog(source,{loading:false,error:error instanceof Error?error.message:'파일 목록 조회 실패'})}}
  }
  reason(){const s=this.state
    if(s.working||s.configuring||Object.values(s.catalogs).some(c=>c.loading))return '요청을 처리하고 있어요.'
    if(s.alarmConfigured===null)return '설정과 파일 목록을 먼저 조회해 주세요.'
    if(!s.catalogs.module.page)return '모듈 파일 목록을 다시 조회해 주세요.'
    if(s.alarmConfigured&&!s.catalogs.alarm.page)return '알람 파일 목록을 다시 조회해 주세요.'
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
      if(JSON.stringify(this.context(settings))!==this.signature)throw Error(messages.SOURCE_CHANGED)
      if(!settings.defaults.ai_enabled)throw Error(messages.AI_DISABLED)
      const response=await this.api.proposeProfile({body:{name:s.name.trim(),version:s.version,samples:{module_id:this.logs.moduleId,target_date:this.logs.date,files:s.selected},instructions:s.instructions.trim()}})
      if(serial!==this.serial||this.disposed)return null
      const record=unwrap(response)
      if(!response.ok||!response.etag||!record.profile_version||record.profile.name!==s.name.trim()||record.profile.version!==s.version||record.profile.source!=='llm'||record.profile.status!=='draft'||record.validation!==null)throw Error('후보 응답을 확인하지 못했어요. 목록에서 저장 여부를 확인해 주세요.')
      this.patch({working:false});return record.profile_version
    }catch(error){if(serial===this.serial)this.patch({working:false,error:error instanceof Error?error.message:'AI 제안 요청 실패'});return null}
  }
  dispose=()=>{this.disposed=true;this.serial++;this.catalogSerial.module++;this.catalogSerial.alarm++}
}
