import type { BackendApi, BackendResult } from '../../../../shared/backend.ts'
import type { ApiLogFilePage, ApiSampleFile, ApiSettings } from '../../../../shared/api-types.ts'
import type { LogSelection } from '../../log-selection/types.ts'
import {chooseSamples, PROPOSAL_FILE_BYTES, PROPOSAL_TOTAL_BYTES, type AutoFile} from './proposalAutoSelect.ts'

type Api = Pick<BackendApi,'getSettings'|'listCatalogFiles'|'proposeProfile'|'getProfileProposalProgress'|'validateProfile'>
export const sampleKey = (file: {source_root:string;source_file:string}) => JSON.stringify([file.source_root,file.source_file])
export const proposalKinds = ['sequence','submodule','alarm'] as const
export const MAX_PROPOSAL_FILES = 500
export type SampleSource = 'module' | 'alarm'
export type SampleRef = {source:SampleSource;source_root:string;source_file:string}
type Catalog = {page:ApiLogFilePage|null;loading:boolean;error:string}
const messages:Record<string,string> = {
  AI_UNAVAILABLE:'AI 생성 요청 처리 실패 · 접속 설정과 분석 엔진 상태 확인 필요',
  AI_DISABLED:'AI 사용 꺼짐 · 분석 설정 › AI 접속 › AI 사용',
  AI_TIMEOUT:'AI 제안 시간이 초과됨 · 목록에서 저장 여부를 확인한 뒤 다시 요청 필요',
  VALIDATION_ERROR:'선택 파일이나 요청 입력 형식이 서버 조건과 맞지 않음 · 파일 종류·날짜를 확인하고 업데이트 직후라면 앱을 재시작 필요',
  BUSY:'다른 AI 제안이 진행 중 · 잠시 후 다시 시도 필요',
  RESOURCE_IN_USE:'같은 이름과 버전이 이미 있음 · 기존 후보를 조회하거나 버전을 올리기',
  SOURCE_CHANGED:'선택한 파일이나 설정이 바뀜 · 파일 목록을 다시 조회 필요',
  CURSOR_STALE:'파일 목록이 바뀜 · 처음부터 다시 조회하고 표본 선택 필요',
  UNSUPPORTED_PROFILE:'AI 후보가 규칙·파일 검사 통과 실패 · 표본과 요청 내용 확인 필요',
  TOKEN_BUDGET_EXCEEDED:'선택한 표본이 AI 입력 한도를 넘음 · 파일 수를 줄이기',
  ALARM_ROOT_NOT_CONFIGURED:'선택한 설비의 알람 경로가 등록되지 않음 · 경로 설정을 확인한 뒤 다시 조회 필요',
  ROOT_NOT_FOUND:'등록된 로그 기준 경로를 찾을 수 없음 · 경로 설정 확인 필요',
  ROOT_ACCESS_DENIED:'로그 경로에 접근할 권한이 없음 · 공유 경로 권한 확인 필요',
  ROOT_UNAVAILABLE:'로그 경로 조회 실패 · 연결을 확인한 뒤 다시 조회 필요',
}
const diagnosticLabels:Record<string,string> = {
  file_pattern_mismatch:'파일명 규칙이 표본 파일과 맞지 않음',
  'missing_or_wrong_file_capture:submodule':'파일에서 하위 모듈 소속을 정확히 추출하지 못함',
  file_pattern_matches_other_log_type:'다른 로그 종류의 파일까지 선택하는 규칙',
  ambiguous_file_submodule:'하위 모듈 소속이 모호함',
  missing_process_file_pattern:'공정 파일 선택 규칙 누락',
  missing_process_type_map:'공정 종류 매핑 누락',
  header_mismatch:'로그 머리말 형식 불일치',
  ts_format_mismatch:'시각 형식 불일치',
  ts_truncated:'시각 일부 누락',
  'bad_format:ts':'시각을 해석하지 못함',
  empty_message:'메시지 추출 누락',
  no_rule_matched:'일치하는 파싱 규칙 없음',
  'missing_capture:module':'모듈 소속 추출 누락',
  'missing_or_wrong_capture:submodule':'하위 모듈 소속 추출 불일치',
  'wrong_role:function_boundary':'함수 시작·종료 역할 불일치',
  'wrong_capture:function':'함수 이름 추출 불일치',
  'wrong_file_owner:submodule':'파일 소속과 추출한 모듈 불일치',
  'consumed_without_capture:alarm_payload':'알람 메시지 일부 누락',
  'identifier_probe:module':'다른 모듈 이름에 적용되지 않는 규칙',
}
const stageLabels:Record<string,string> = {settings:'파일·머리말 설정',rules:'파싱 규칙',sample:'표본 검증',schema:'응답 구조',call_limit:'자동 수정 횟수'}
function unwrap<T>(response:BackendResult<T>):T {
  if(response.ok)return response.data
  const error=response.error
  let message=messages[error.code]||`요청 마치기 실패 (${error.code}) · 프로파일 목록에서 저장 여부 확인 필요`
  if(error.code==='AI_UNAVAILABLE'){
    // Match only reviewed public server messages. Never echo arbitrary provider text.
    if(error.message==='AI 프로파일 생성기가 연결되지 않았습니다.')message='분석 엔진의 AI 프로파일 생성기 초기화 실패 · AI 접속 설정 확인 후 엔진 재시작 필요'
    else if(error.message==='AI 제공자 또는 토크나이저를 사용할 수 없습니다.')message='AI 입력 준비 실패 · 모델에 맞는 토크나이저와 캐시·실행 환경 확인 필요'
    else if(error.message==='AI 제공자를 사용할 수 없습니다.')message='AI 생성 요청 처리 중 오류 · 접속 주소·인증·AI 서버 상태 확인 필요'
  }
  if(error.code==='VALIDATION_ERROR'&&error.details?.some(detail=>detail.field==='samples.files.source_root'))message='선택한 표본의 출처가 등록된 경로와 다름 · 파일 목록을 새로 조회하고 별도 알람 경로의 파일은 알람 목록에서 선택 필요'
  if(error.code==='UNSUPPORTED_PROFILE'&&error.details?.length){
    if(error.details.some(d=>d.field==='generation.log_type'&&d.reason==='unknown_log_type')){
      message='전체 기간에 종류를 모르는 로그 파일이 있어 중단됨 · 자동 선택에서 빠진 파일을 표본에 추가하고 종류를 지정한 뒤 다시 실행하세요'
    }else{
      const stage=stageLabels[error.details.find(d=>d.field==='generation.stage')?.reason??'']
      const kind=error.details.find(d=>d.field==='generation.log_type')?.reason
      const label=kind&&proposalKinds.includes(kind as ApiSampleFile['log_type'])?`${kind} / `:''
      const problems=[...new Set(error.details.flatMap(d=>{
        const file=/^samples\.files\.(\d{1,3})$/.exec(d.field??'')
        return file&&Number(file[1])<MAX_PROPOSAL_FILES&&diagnosticLabels[d.reason]?[`표본 ${Number(file[1])+1}: ${diagnosticLabels[d.reason]}`]:[]
      }))]
      if(stage||problems.length)message=`AI 후보 검증 실패 (${label}${stage??'규칙·파일 검사'}). ${problems.slice(0,3).join(' / ')}${problems.length>3?' / 추가 오류 있음':''} 표본 종류와 원문 형식 확인 필요`
    }
  }
  if(error.code==='QUERY_BUDGET_EXCEEDED'&&error.details?.some(d=>d.reason==='sample_read_budget'))message='표본 읽기 용량을 초과함 · 파일당 4 MiB, 선택 파일 합계 16 MiB 이내로 대표 파일 선택 필요'
  if(typeof error.request_id==='string'&&/^[A-Za-z0-9_-]{1,100}$/.test(error.request_id))message+=` (요청 ID: ${error.request_id})`
  throw Error(message)
}
interface State { catalogs:Record<SampleSource,Catalog>; alarmConfigured:boolean|null; configuring:boolean; selecting:boolean; selectionNote:string; selected:ApiSampleFile[]; working:boolean; startedAt:number|null; progressPercent:number; progressStage:string; created:string; failed:string; error:string; name:string; version:number; instructions:string }
const emptyCatalog=():Catalog=>({page:null,loading:false,error:''})
export class ProposalModel {
  private state:State
  private api:Api; private logs:LogSelection; private serial=0; private disposed=false
  private catalogSerial:Record<SampleSource,number>={module:0,alarm:0}
  private selectionSources=new Map<string,SampleSource>()
  private sizes=new Map<string,number>()  // catalog bytes: BE refuses a file over 4 MiB or a selection over 16 MiB
  private initialized=false
  private progressTimer:ReturnType<typeof setTimeout>|undefined
  private progressActiveId=''
  private signature=''
  private listeners=new Set<()=>void>()
  constructor(api:Api,logs:LogSelection,name='',version=1,instructions='') {
    this.api=api;this.logs=structuredClone(logs)
    this.state={catalogs:{module:emptyCatalog(),alarm:emptyCatalog()},alarmConfigured:null,configuring:false,selecting:false,selectionNote:'',selected:[],working:false,startedAt:null,progressPercent:0,progressStage:'요청 준비',created:'',failed:'',error:'',name,version,instructions}
  }
  snapshot=()=>this.state
  subscribe=(fn:()=>void)=>{this.listeners.add(fn);return()=>{this.listeners.delete(fn)}}
  private patch(value:Partial<State>){if(!this.disposed){this.state={...this.state,...value};this.listeners.forEach(fn=>fn())}}
  private stopProgress(){if(this.progressTimer)clearTimeout(this.progressTimer);this.progressTimer=undefined}
  private async pollProgress(id:string,serial:number){
    if(this.disposed||serial!==this.serial||!this.state.working||this.progressActiveId!==id)return
    try{
      const response=await this.api.getProfileProposalProgress({query:{progress_id:id}})
      if(response.ok&&response.data.progress_id===id&&serial===this.serial&&!this.disposed&&this.progressActiveId===id){
        const retry=`${response.data.repair_attempt}/${response.data.max_repair_attempts}`
        const stages:Record<string,string>={checking_files:'파일 확인',reading_samples:'표본 읽기',preparing_input:'AI 입력 준비',generating:`AI 규칙 생성 ${response.data.completed_kinds}/${response.data.total_kinds}종류${response.data.repair_attempt?` · 재시도 ${retry}`:''}`,validating:'규칙 검증',full_trial:`전체 기간 시험 파싱${response.data.repair_attempt?` · 재시도 ${retry}`:''}`,repairing_full_trial:`실패 로그를 AI에 전달 · 재시도 ${retry}`,saving:'후보 저장',completed:'완료',failed:'실패'}
        this.patch({progressPercent:Math.max(this.state.progressPercent,Math.floor(response.data.percent*.9)),progressStage:stages[response.data.stage]||'처리 중'})
      }
    }catch{/* 상태 조회만 실패한 경우 원래 생성 요청의 결과를 기다린다 */}
    if(serial===this.serial&&!this.disposed&&this.state.working&&this.progressActiveId===id)this.progressTimer=setTimeout(()=>void this.pollProgress(id,serial),1000)
  }
  private catalog(source:SampleSource,value:Partial<Catalog>){this.patch({catalogs:{...this.state.catalogs,[source]:{...this.state.catalogs[source],...value}}})}
  private clearSelections(source?:SampleSource){
    const selected=source?this.state.selected.filter(file=>this.selectionSources.get(sampleKey(file))!==source):[]
    for(const [key,owner] of this.selectionSources)if(!source||owner===source)this.selectionSources.delete(key)
    this.patch({selected})
  }
  private context(settings:ApiSettings){
    const module=settings.modules.find(row=>row.module_id===this.logs.moduleId)
    if(!module||module.root.path_template.replaceAll('{날짜}',this.logs.date)!==this.logs.resolvedPath)throw Error(messages.SOURCE_CHANGED)
    return {module,alarm:module.alarm_root??settings.alarm_roots?.[module.equipment_id]??null}  // -234: the PM's own alarm first
  }
  // -313: the model outlives the dialog (proposalFor), so reopening keeps the samples and a running request
  initialize(){this.disposed=false;if(this.initialized)return;this.initialized=true;this.patch({configuring:false,working:false,selecting:false});void this.loadAll()}
  selectedBytes(){return this.state.selected.reduce((sum,file)=>sum+(this.sizes.get(sampleKey(file))??0),0)}
  private tooBig(keys:string[],rest:ApiSampleFile[]){
    if(keys.some(key=>(this.sizes.get(key)??0)>PROPOSAL_FILE_BYTES))return '파일당 4 MiB를 넘는 파일은 표본으로 쓸 수 없음'
    const bytes=rest.reduce((sum,file)=>sum+(this.sizes.get(sampleKey(file))??0),0)+keys.reduce((sum,key)=>sum+(this.sizes.get(key)??0),0)
    return bytes>PROPOSAL_TOTAL_BYTES?'표본 합계 16 MiB 초과 · 파일 수를 줄이기':''
  }
  async loadAll(){
    if(this.state.working||this.state.configuring||this.state.selecting||this.disposed)return
    const serial=++this.serial;this.catalogSerial.module++;this.catalogSerial.alarm++
    this.clearSelections();this.signature=''
    this.patch({configuring:true,error:'',selectionNote:'',alarmConfigured:null,catalogs:{module:emptyCatalog(),alarm:emptyCatalog()}})
    try{
      const settings=unwrap(await this.api.getSettings({}))
      if(serial!==this.serial||this.disposed)return
      const context=this.context(settings);this.signature=JSON.stringify(context)
      this.patch({configuring:false,alarmConfigured:Boolean(context.alarm)})
      await Promise.all([this.load('module'),...(context.alarm?[this.load('alarm')]:[])])
    }catch(error){if(serial===this.serial)this.patch({configuring:false,error:error instanceof Error?error.message:'설정 불러오기 실패'})}
  }
  edit(value:Partial<Pick<State,'name'|'version'|'instructions'>>){if(!this.state.working)this.patch({...value,error:''})}
  assign(files:SampleRef[],kind:ApiSampleFile['log_type']):boolean{
    if(this.state.working||this.state.configuring||this.state.selecting||this.disposed||!files.length)return false
    const unique=[...new Map(files.map(file=>[sampleKey(file),file])).values()]
    for(const file of unique){
      const catalog=this.state.catalogs[file.source]
      const known=catalog?.page?.items.some(row=>sampleKey(row)===sampleKey(file))||this.selectionSources.get(sampleKey(file))===file.source&&this.state.selected.some(row=>sampleKey(row)===sampleKey(file))
      if(!known||catalog.loading){this.patch({error:'파일 목록이 바뀜 · 현재 목록에서 다시 선택 필요'});return false}
      if(!proposalKinds.includes(kind)||(file.source==='alarm'&&kind!=='alarm')||(file.source==='module'&&this.state.alarmConfigured&&kind==='alarm')){
        this.patch({error:'파일 출처에 맞는 종류로 옮기기 · 별도 알람 경로의 파일은 Alarm 표본으로만 사용 가능'});return false
      }
    }
    const keys=new Set(unique.map(sampleKey)),rest=this.state.selected.filter(file=>!keys.has(sampleKey(file)))
    if(rest.length+unique.length>MAX_PROPOSAL_FILES){this.patch({error:`표본은 전체 ${MAX_PROPOSAL_FILES}개까지 선택 가능 · 선택할 파일 수를 줄이기`});return false}
    const big=this.tooBig(unique.map(sampleKey),rest);if(big){this.patch({error:big});return false}
    for(const file of unique)this.selectionSources.set(sampleKey(file),file.source)
    this.patch({selected:[...rest,...unique.map(file=>({source_root:file.source_root,source_file:file.source_file,log_type:kind}))],error:''})
    return true
  }
  remove(files:Pick<SampleRef,'source_root'|'source_file'>[]){
    if(this.state.working||this.state.configuring||this.state.selecting||this.disposed)return
    const keys=new Set(files.map(sampleKey))
    for(const key of keys)this.selectionSources.delete(key)
    this.patch({selected:this.state.selected.filter(file=>!keys.has(sampleKey(file))),error:''})
  }
  sourceOf(file:Pick<SampleRef,'source_root'|'source_file'>):SampleSource|undefined{return this.selectionSources.get(sampleKey(file))}
  choose(file: {source_root:string;source_file:string},kind:string,source:SampleSource='module'){
    const catalog=this.state.catalogs[source]
    if(this.state.working||this.state.configuring||this.state.selecting||catalog.loading||!catalog.page?.items.some(row=>sampleKey(row)===sampleKey(file)))return
    const rest=this.state.selected.filter(row=>sampleKey(row)!==sampleKey(file))
    if(kind&&!proposalKinds.includes(kind as ApiSampleFile['log_type']))return
    if(kind&&((source==='alarm'&&kind!=='alarm')||(source==='module'&&this.state.alarmConfigured&&kind==='alarm')))return
    if(kind&&rest.length>=MAX_PROPOSAL_FILES){this.patch({error:`표본은 전체 ${MAX_PROPOSAL_FILES}개까지 선택 가능`});return}
    const big=kind?this.tooBig([sampleKey(file)],rest):'';if(big){this.patch({error:big});return}
    if(kind)this.selectionSources.set(sampleKey(file),source);else this.selectionSources.delete(sampleKey(file))
    this.patch({selected:kind?[...rest,{source_root:file.source_root,source_file:file.source_file,log_type:kind as ApiSampleFile['log_type']}]:rest,error:''})
  }
  async load(source:SampleSource='module',cursor?:string){
    if(this.state.working||this.state.configuring||this.state.selecting||this.state.catalogs[source].loading||this.disposed||!this.signature||(source==='alarm'&&!this.state.alarmConfigured))return
    const serial=++this.catalogSerial[source]
    if(!cursor)this.clearSelections(source)
    this.catalog(source,{loading:true,error:'',page:null})
    try{
      // Module keeps the default source; alarms use the generated BE -294 contract.
      const query:Parameters<Api['listCatalogFiles']>[0]['query']={module_id:this.logs.moduleId,target_date:this.logs.date,limit:100,...(source==='alarm'?{source:'alarm' as const}:{}),...(cursor?{cursor}:{})}
      const response=await this.api.listCatalogFiles({query})
      if(serial!==this.catalogSerial[source]||this.disposed)return
      if(source==='alarm'&&!response.ok&&['VALIDATION_ERROR','INVALID_INPUT'].includes(response.error.code))throw Error('현재 버전은 별도 알람 표본 조회를 지원하지 않음 · 앱과 분석 엔진을 업데이트한 뒤 다시 조회 필요')
      const page=unwrap(response)
      if(page.page.provisional||new Set(page.items.map(sampleKey)).size!==page.items.length)throw Error('파일 목록 확정 실패 · 다시 조회 필요')
      if(source==='alarm'&&page.items.some(file=>file.source_root!=='alarm'))throw Error('알람 파일의 출처 확인 실패 · 다시 조회 필요')
      for(const file of page.items)this.sizes.set(sampleKey(file),file.size)
      this.catalog(source,{page:structuredClone(page),loading:false})
    }catch(error){if(serial===this.catalogSerial[source]&&!this.disposed){this.clearSelections(source);this.catalog(source,{loading:false,error:error instanceof Error?error.message:'파일 목록 조회 실패'})}}
  }
  async autoSelect(){
    if(this.state.working||this.state.configuring||this.state.selecting||this.disposed||!this.signature||Object.values(this.state.catalogs).some(c=>c.loading))return
    const serial=++this.serial;this.patch({selecting:true,error:'',selectionNote:''})
    try{
      const settings=unwrap(await this.api.getSettings({}))
      if(serial!==this.serial||this.disposed)return
      if(JSON.stringify(this.context(settings))!==this.signature)throw Error(messages.SOURCE_CHANGED)
      const sources:SampleSource[]=this.state.alarmConfigured?['module','alarm']:['module'],files:AutoFile[]=[]
      let capped=false
      for(const source of sources){
        let cursor:string|undefined;const seen=new Set<string>()
        for(let pageNo=0;pageNo<10;pageNo++){
          const page=unwrap(await this.api.listCatalogFiles({query:{module_id:this.logs.moduleId,target_date:this.logs.date,limit:500,...(source==='alarm'?{source:'alarm' as const}:{}),...(cursor?{cursor}:{})}}))
          if(serial!==this.serial||this.disposed)return
          if(page.page.provisional||page.items.some(f=>source==='alarm'&&f.source_root!=='alarm'))throw Error('파일 목록 확정 실패 · 목록을 새로 조회 필요')
          files.push(...page.items.map(f=>({...f,source})))
          const next=page.page.next_cursor
          if(!next)break
          if(seen.has(next))throw Error('파일 목록이 반복되어 자동 선택을 중단함 · 목록을 새로 조회 필요')
          seen.add(next);cursor=next;if(pageNo===9)capped=true
        }
      }
      if(new Set(files.map(sampleKey)).size!==files.length)throw Error(messages.SOURCE_CHANGED)
      for(const file of files)this.sizes.set(sampleKey(file),file.size)
      const current=unwrap(await this.api.getSettings({}))
      if(serial!==this.serial||this.disposed)return
      if(JSON.stringify(this.context(current))!==this.signature)throw Error(messages.SOURCE_CHANGED)
      const picked=chooseSamples(files,this.state.selected,Boolean(this.state.alarmConfigured),MAX_PROPOSAL_FILES)
      const missing=proposalKinds.filter(k=>!picked.selected.some(f=>f.log_type===k))
      for(const file of files)if(picked.selected.some(f=>sampleKey(f)===sampleKey(file)))this.selectionSources.set(sampleKey(file),file.source)
      const note=`${picked.added}개 추가 · 전체 ${picked.selected.length}개 · 파일명·등록 경로 기준 추천이므로 종류를 확인`+
        (picked.unknown?` 종류 미확인 ${picked.unknown}개는 직접 지정`:'')+
        (picked.oversize+picked.omitted?` 용량·개수 제한으로 ${picked.oversize+picked.omitted}개 제외.`:'')+
        (missing.length?` ${missing.join('·')} 표본이 필요함`:'')+
        (capped?' 파일 목록은 경로별 최대 5,000개까지 확인함':'')
      this.patch({selected:picked.selected,selecting:false,selectionNote:note})
    }catch(error){if(serial===this.serial)this.patch({selecting:false,error:error instanceof Error?error.message:'표본 자동 선택 실패'})}
  }
  reason(){const s=this.state
    if(s.selecting)return '표본 파일을 자동으로 선택 중'
    if(s.working||s.configuring||Object.values(s.catalogs).some(c=>c.loading))return '요청 처리 중'
    if(s.alarmConfigured===null)return '설정과 파일 목록을 먼저 조회 필요'
    if(!s.catalogs.module.page)return '모듈 파일 목록을 다시 조회 필요'
    if(s.alarmConfigured&&!s.catalogs.alarm.page)return '알람 파일 목록을 다시 조회 필요'
    if(!s.name.trim()||s.name.trim().length>200||!Number.isSafeInteger(s.version)||s.version<1)return '이름과 1 이상의 정수 버전 입력 필요'
    if(s.instructions.length>2000)return '추가 요청은 2000자 이내로 입력 필요'
    if(!proposalKinds.every(kind=>s.selected.some(file=>file.log_type===kind)))return 'Sequence·Submodule·Alarm 표본을 각각 1개 이상 지정 필요'
    return ''
  }
  async propose():Promise<string|null>{
    if(this.reason()||this.disposed)return null
    const serial=++this.serial,s=structuredClone(this.state),progressId=crypto.randomUUID();this.progressActiveId=progressId;this.patch({working:true,startedAt:Date.now(),progressPercent:0,progressStage:'요청 준비',created:'',failed:'',error:''})
    try{
      const settings=unwrap(await this.api.getSettings({}));if(serial!==this.serial||this.disposed)return null
      if(JSON.stringify(this.context(settings))!==this.signature)throw Error(messages.SOURCE_CHANGED)
      if(!settings.defaults.ai_enabled)throw Error(messages.AI_DISABLED)
      void this.pollProgress(progressId,serial)
      const response=await this.api.proposeProfile({body:{name:s.name.trim(),version:s.version,samples:{module_id:this.logs.moduleId,target_date:this.logs.date,files:s.selected},instructions:s.instructions.trim(),progress_id:progressId}})
      if(serial!==this.serial||this.disposed)return null
      const record=unwrap(response)
      if(!response.ok||!response.etag||!record.profile_version||record.profile.name!==s.name.trim()||record.profile.version!==s.version||record.profile.source!=='llm'||record.profile.status!=='draft'||record.validation!==null)throw Error('후보 응답 확인 실패 · 목록에서 저장 여부 확인 필요')
      this.progressActiveId='';this.stopProgress()
      this.patch({progressPercent:90,progressStage:'최종 승인용 전체 기간 시험 파싱',created:record.profile_version})
      const validation=unwrap(await this.api.validateProfile({query:{profile_version:record.profile_version},if_match:response.etag,body:{selection:{module_id:this.logs.moduleId,target_date:this.logs.date},allow_alarm_unavailable:false,full:true}}))
      if(serial!==this.serial||this.disposed)return null
      if(validation.selection.module_id!==this.logs.moduleId||validation.selection.target_date!==this.logs.date||!validation.full_trial)throw Error('전체 기간 시험 파싱 응답이 현재 선택과 다름 · 프로파일 목록에서 다시 확인 필요')
      this.patch({working:false,progressPercent:100,progressStage:'완료'});return record.profile_version
    }catch(error){const reason=error instanceof Error?error.message:'AI 제안 요청 실패',message=`${this.state.progressStage} 단계 · ${reason}`;if(serial===this.serial)this.patch({working:false,progressStage:'실패',error:message,failed:message});return null}
    finally{this.progressActiveId='';this.stopProgress()}
  }
  dispose=()=>{this.stopProgress();this.disposed=true;this.initialized=false;this.serial++;this.catalogSerial.module++;this.catalogSerial.alarm++}
}

// -313: one proposal per module·date·path while the app runs, so the user can close the dialog or leave the step
// during a long AI request and come back to its progress or result
const kept=new Map<string,ProposalModel>()
const keepKey=(logs:LogSelection)=>JSON.stringify([logs.moduleId,logs.date,logs.resolvedPath])
export function proposalFor(api:Api,logs:LogSelection,name='',version=1,instructions=''){
  const key=keepKey(logs);let model=kept.get(key);const s=model?.snapshot()
  // a re-proposal (another name·version·request) replaces a finished or failed one; a running one stays
  if(model&&s&&name&&!s.working&&(s.name!==name||s.version!==version||s.instructions!==instructions)){model.dispose();model=undefined}
  if(!model){model=new ProposalModel(api,logs,name,version,instructions);kept.set(key,model)}
  return model
}
export const keptProposal=(logs:LogSelection)=>kept.get(keepKey(logs))
export function forgetProposal(logs:LogSelection){const key=keepKey(logs);kept.get(key)?.dispose();kept.delete(key)}
