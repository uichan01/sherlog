import type { BackendApi, BackendResult } from '../../../../shared/backend.ts'
import type { ApiLogFilePage, ApiSampleFile, ApiSettings } from '../../../../shared/api-types.ts'
import type { LogSelection } from '../../log-selection/types.ts'
import {chooseSamples, proposalFileByteLimit, PROPOSAL_TOTAL_BYTES, type AutoFile} from './proposalAutoSelect.ts'
import {apiAiDiagnostic,AiDiagnosticError,type AiDiagnostic} from '../../ai-errors/diagnostics.ts'
import { explainError } from '../../components/error-info.ts'

type Api = Pick<BackendApi,'getSettings'|'listProfiles'|'listCatalogFiles'|'proposeProfile'|'getProfileProposalProgress'|'validateProfile'|'cancelProfileProposal'>
export const sampleKey = (file: {source_root:string;source_file:string}) => JSON.stringify([file.source_root,file.source_file])
export const proposalKinds = ['sequence','submodule','alarm'] as const
export const MAX_PROPOSAL_FILES = 500
export type SampleSource = 'module' | 'alarm'
export type SampleRef = {source:SampleSource;source_root:string;source_file:string}
type Catalog = {page:ApiLogFilePage|null;loading:boolean;error:string}
const messages:Record<string,string> = {
  AI_UNAVAILABLE:'AI 생성 요청 실패',
  AI_TIMEOUT:'AI 제안 시간 초과',
  VALIDATION_ERROR:'요청 형식 불일치',
  RESOURCE_IN_USE:'같은 이름·버전 있음',
  SOURCE_CHANGED:'파일·설정 변경됨. 다시 조회',
  CURSOR_STALE:'파일 목록 변경됨. 다시 조회',
  UNSUPPORTED_PROFILE:'AI 후보 검증 실패',
  TOKEN_BUDGET_EXCEEDED:'표본이 AI 입력 한도 초과',
  ALARM_ROOT_NOT_CONFIGURED:'알람 경로 미등록',
  ROOT_NOT_FOUND:'로그 경로 없음',
  ROOT_ACCESS_DENIED:'로그 경로 권한 없음',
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
const stageLabels:Record<string,string> = {settings:'파일·머리말 설정',rules:'파싱 규칙',sample:'표본 검증',schema:'응답 구조',call_limit:'자동 수정 횟수',full_trial:'전체 기간 시험 파싱',full_trial_file:'전체 기간 파일 읽기',reading_samples:'표본 읽기'}
function unwrap<T>(response:BackendResult<T>):T {
  if(response.ok)return response.data
  const error=response.error
  let message=messages[error.code]||''
  if(error.code==='AI_UNAVAILABLE'){
    // Match only reviewed public server messages. Never echo arbitrary provider text.
    if(error.message==='AI 프로파일 생성기가 연결되지 않았습니다.')message='AI 생성기 초기화 실패'
    else if(error.message==='AI 제공자 또는 토크나이저를 사용할 수 없습니다.')message='AI 입력 준비 실패'
    else if(error.message==='AI 제공자를 사용할 수 없습니다.')message='AI 요청 처리 오류'
  }
  if(error.code==='VALIDATION_ERROR'&&error.details?.some(detail=>detail.field==='samples.files.source_root'))message='표본 출처가 등록 경로와 다름'
  if(error.code==='UNSUPPORTED_PROFILE'&&error.details?.length){
    const stageCode=error.details.find(d=>d.field==='generation.stage')?.reason
    if(error.details.some(d=>d.field==='generation.log_type'&&d.reason==='unknown_log_type')){
      message='종류 모르는 파일로 중단됨'
    }else if(stageCode==='full_trial_file'||stageCode==='reading_samples'){
      message=`${stageLabels[stageCode]} 실패`  // -609: not an AI candidate failure (server text is never echoed)
    }else{
      const stage=stageLabels[error.details.find(d=>d.field==='generation.stage')?.reason??'']
      const kind=error.details.find(d=>d.field==='generation.log_type')?.reason
      const label=kind&&proposalKinds.includes(kind as ApiSampleFile['log_type'])?`${kind} / `:''
      const problems=[...new Set(error.details.flatMap(d=>{
        const file=/^samples\.files\.(\d{1,3})$/.exec(d.field??'')
        return file&&Number(file[1])<MAX_PROPOSAL_FILES&&diagnosticLabels[d.reason]?[`표본 ${Number(file[1])+1}: ${diagnosticLabels[d.reason]}`]:[]
      }))]
      if(stage||problems.length)message=`AI 후보 검증 실패 (${label}${stage??'규칙·파일 검사'}). ${problems.slice(0,3).join(' / ')}${problems.length>3?' / 추가 오류 있음':''}`
    }
  }
  if(error.code==='QUERY_BUDGET_EXCEEDED'&&error.details?.some(d=>d.reason==='sample_read_budget'))message='표본 용량 초과'
  const diagnostic=apiAiDiagnostic(error,'profile')
  if(diagnostic){if(error.code==='UNSUPPORTED_PROFILE')diagnostic.notes=[message];throw new AiDiagnosticError(diagnostic)}
  throw Error(explainError(error,message||undefined,'요청 마무리 실패'))
}
export interface ProposalState { catalogs:Record<SampleSource,Catalog>; alarmConfigured:boolean|null; configuring:boolean; selecting:boolean; selectionNote:string; selected:ApiSampleFile[]; working:boolean; startedAt:number|null; progressPercent:number; progressStage:string; created:string; failed:string; error:string; diagnostic:AiDiagnostic|null; name:string; version:number; instructions:string }
const emptyCatalog=():Catalog=>({page:null,loading:false,error:''})
export class ProposalModel {
  private state:ProposalState
  private api:Api; readonly logs:LogSelection; private serial=0; private disposed=false; private viewers=0
  private catalogSerial:Record<SampleSource,number>={module:0,alarm:0}
  private selectionSources=new Map<string,SampleSource>()
  private sizes=new Map<string,number>()  // Match BE limits: Alarm 16 MiB, other files 4 MiB, selection 32 MiB.
  private initialized=false
  private progressTimer:ReturnType<typeof setTimeout>|undefined
  private progressActiveId=''
  private signature=''
  private listeners=new Set<()=>void>()
  constructor(api:Api,logs:LogSelection,name='',version=1,instructions='') {
    this.api=api;this.logs=structuredClone(logs)
    this.state={catalogs:{module:emptyCatalog(),alarm:emptyCatalog()},alarmConfigured:null,configuring:false,selecting:false,selectionNote:'',selected:[],working:false,startedAt:null,progressPercent:0,progressStage:'요청 준비',created:'',failed:'',error:'',diagnostic:null,name,version,instructions}
  }
  snapshot=()=>this.state
  subscribe=(fn:()=>void)=>{this.listeners.add(fn);return()=>{this.listeners.delete(fn)}}
  private patch(value:Partial<ProposalState>){if(!this.disposed){if('error' in value&&!('diagnostic' in value))value={...value,diagnostic:null};this.state={...this.state,...value};this.listeners.forEach(fn=>fn())}}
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
  private tooBig(keys:string[],rest:ApiSampleFile[],kind:ApiSampleFile['log_type']){
    const limit=proposalFileByteLimit(kind)
    if(keys.some(key=>(this.sizes.get(key)??0)>limit))return `${kind==='alarm'?'Alarm ':''}파일당 ${limit/1024/1024} MiB 초과`
    const bytes=rest.reduce((sum,file)=>sum+(this.sizes.get(sampleKey(file))??0),0)+keys.reduce((sum,key)=>sum+(this.sizes.get(key)??0),0)
    return bytes>PROPOSAL_TOTAL_BYTES?`표본 합계 ${PROPOSAL_TOTAL_BYTES/1024/1024} MiB 초과`:''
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
  edit(value:Partial<Pick<ProposalState,'name'|'version'|'instructions'>>){if(!this.state.working)this.patch({...value,error:''})}
  assign(files:SampleRef[],kind:ApiSampleFile['log_type']):boolean{
    if(this.state.working||this.state.configuring||this.state.selecting||this.disposed||!files.length)return false
    const unique=[...new Map(files.map(file=>[sampleKey(file),file])).values()]
    for(const file of unique){
      const catalog=this.state.catalogs[file.source]
      const known=catalog?.page?.items.some(row=>sampleKey(row)===sampleKey(file))||this.selectionSources.get(sampleKey(file))===file.source&&this.state.selected.some(row=>sampleKey(row)===sampleKey(file))
      if(!known||catalog.loading){this.patch({error:'파일 목록 변경됨. 다시 선택'});return false}
      if(!proposalKinds.includes(kind)||(file.source==='alarm'&&kind!=='alarm')||(file.source==='module'&&this.state.alarmConfigured&&kind==='alarm')){
        this.patch({error:'알람 경로 파일은 Alarm만 가능'});return false
      }
    }
    const keys=new Set(unique.map(sampleKey)),rest=this.state.selected.filter(file=>!keys.has(sampleKey(file)))
    if(rest.length+unique.length>MAX_PROPOSAL_FILES){this.patch({error:`표본은 ${MAX_PROPOSAL_FILES}개까지 선택 가능`});return false}
    const big=this.tooBig(unique.map(sampleKey),rest,kind);if(big){this.patch({error:big});return false}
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
    const big=kind?this.tooBig([sampleKey(file)],rest,kind as ApiSampleFile['log_type']):'';if(big){this.patch({error:big});return}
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
      if(source==='alarm'&&!response.ok&&['VALIDATION_ERROR','INVALID_INPUT'].includes(response.error.code))throw Error('알람 표본 조회 미지원')
      const page=unwrap(response)
      if(page.page.provisional||new Set(page.items.map(sampleKey)).size!==page.items.length)throw Error('파일 목록 확정 실패')
      if(source==='alarm'&&page.items.some(file=>file.source_root!=='alarm'))throw Error('알람 파일 출처 확인 실패')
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
      // -610: the built-in profile's file types are the known type suggestedKind prefers. Without them AGN_GSP·PHY_GAS
      // files stayed unknown and the generated candidate failed the full-period trial. No built-in: filenames only.
      const profiles=await this.api.listProfiles({query:{limit:100}})
      if(serial!==this.serial||this.disposed)return
      const builtin=profiles.ok?profiles.data.items.find(p=>p.builtin==='latest')?.profile_version:undefined
      for(const source of sources){
        let cursor:string|undefined;const seen=new Set<string>()
        for(let pageNo=0;pageNo<10;pageNo++){
          const page=unwrap(await this.api.listCatalogFiles({query:{module_id:this.logs.moduleId,target_date:this.logs.date,limit:500,...(source==='alarm'?{source:'alarm' as const}:builtin?{profile_version:builtin}:{}),...(cursor?{cursor}:{})}}))
          if(serial!==this.serial||this.disposed)return
          if(page.page.provisional||page.items.some(f=>source==='alarm'&&f.source_root!=='alarm'))throw Error('파일 목록 확정 실패')
          files.push(...page.items.map(f=>({...f,source})))
          const next=page.page.next_cursor
          if(!next)break
          if(seen.has(next))throw Error('파일 목록 반복. 자동 선택 중단')
          seen.add(next);cursor=next
        }
      }
      if(new Set(files.map(sampleKey)).size!==files.length)throw Error(messages.SOURCE_CHANGED)
      for(const file of files)this.sizes.set(sampleKey(file),file.size)
      const current=unwrap(await this.api.getSettings({}))
      if(serial!==this.serial||this.disposed)return
      if(JSON.stringify(this.context(current))!==this.signature)throw Error(messages.SOURCE_CHANGED)
      const picked=chooseSamples(files,this.state.selected,Boolean(this.state.alarmConfigured),MAX_PROPOSAL_FILES)
      const missing=this.requiredKinds().filter(k=>!picked.selected.some(f=>f.log_type===k))
      const noAlarm=!picked.selected.some(f=>f.log_type==='alarm')&&!missing.includes('alarm')
      for(const file of files)if(picked.selected.some(f=>sampleKey(f)===sampleKey(file)))this.selectionSources.set(sampleKey(file),file.source)
      const note=`${picked.added}개 추가 · 전체 ${picked.selected.length}개`+
        (picked.unknown?` 종류 미확인 ${picked.unknown}개`:'')+
        (picked.oversize+picked.omitted?` 용량·개수 제한으로 ${picked.oversize+picked.omitted}개 제외.`:'')+
        (missing.length?` ${missing.join('·')} 표본 필요`:'')+
        (noAlarm?' 알람 표본 없이 알람 규칙 없는 후보를 만듭니다(분석할 때 알람 제외 동의 필요).':'')
      this.patch({selected:picked.selected,selecting:false,selectionNote:note})
    }catch(error){if(serial===this.serial)this.patch({selecting:false,error:error instanceof Error?error.message:'표본 자동 선택 실패'})}
  }
  reason(){const s=this.state
    if(s.selecting)return '표본 파일을 자동으로 선택 중'
    if(s.working||s.configuring||Object.values(s.catalogs).some(c=>c.loading))return '요청 처리 중'
    if(s.alarmConfigured===null)return '설정·파일 목록 조회 필요'
    if(!s.catalogs.module.page)return '모듈 파일 목록 조회 필요'
    if(s.alarmConfigured&&!s.catalogs.alarm.page)return '알람 파일 목록 조회 필요'
    if(!s.name.trim()||s.name.trim().length>200||!Number.isSafeInteger(s.version)||s.version<1)return '이름·버전 입력 필요'
    if(s.instructions.length>2000)return '추가 요청 2000자 이내'
    if(!this.requiredKinds().every(kind=>s.selected.some(file=>file.log_type===kind)))return '종류별 표본 1개 이상 필요'
    return ''
  }
  /** -572: Alarm is required only when the alarm folder lists files. A module with no alarm folder (or no alarm file that
   *  day) still gets a candidate; validation then asks for the alarm-exclusion consent, as for a hand-written profile. */
  requiredKinds():ApiSampleFile['log_type'][]{const s=this.state
    return s.alarmConfigured&&s.catalogs.alarm.page?.items.length?[...proposalKinds]:['sequence','submodule']
  }
  async propose():Promise<string|null>{
    if(this.reason()||this.disposed)return null
    const serial=++this.serial,s=structuredClone(this.state),progressId=crypto.randomUUID();this.progressActiveId=progressId;this.patch({working:true,startedAt:Date.now(),progressPercent:0,progressStage:'요청 준비',created:'',failed:'',error:''})
    try{
      const settings=unwrap(await this.api.getSettings({}));if(serial!==this.serial||this.disposed)return null
      if(JSON.stringify(this.context(settings))!==this.signature)throw Error(messages.SOURCE_CHANGED)

      void this.pollProgress(progressId,serial)
      const response=await this.api.proposeProfile({body:{name:s.name.trim(),version:s.version,samples:{module_id:this.logs.moduleId,target_date:this.logs.date,files:s.selected},instructions:s.instructions.trim(),progress_id:progressId}})
      if(serial!==this.serial||this.disposed)return null
      const record=unwrap(response)
      if(!response.ok||!response.etag||!record.profile_version||record.profile.name!==s.name.trim()||record.profile.version!==s.version||record.profile.source!=='llm'||!['draft','validated'].includes(record.profile.status))throw Error('후보 응답 확인 실패')
      this.progressActiveId='';this.stopProgress()
      this.patch({progressPercent:90,progressStage:'전체 기간 시험 파싱',created:record.profile_version})
      // -611: the server stores the full-period check it already ran while generating; ask again only when it could not
      const validation=record.validation?.full_trial?record.validation:unwrap(await this.api.validateProfile({query:{profile_version:record.profile_version},if_match:response.etag,body:{selection:{module_id:this.logs.moduleId,target_date:this.logs.date},allow_alarm_unavailable:false,full:true}}))
      if(serial!==this.serial||this.disposed)return null
      if(validation.selection.module_id!==this.logs.moduleId||validation.selection.target_date!==this.logs.date||!validation.full_trial)throw Error('시험 파싱 응답 불일치')
      this.patch({working:false,progressPercent:100,progressStage:'완료'});return record.profile_version
    }catch(error){const diagnostic=error instanceof AiDiagnosticError?error.diagnostic:null;const reason=error instanceof Error?error.message:'AI 제안 요청 실패',message=`${diagnostic?.stage??this.state.progressStage} 단계 · ${reason}`;if(serial===this.serial)this.patch({working:false,progressStage:'실패',error:message,failed:message,diagnostic});return null}
    finally{this.progressActiveId='';this.stopProgress()}
  }
  // -528: only the AI request itself can be stopped; once a candidate is saved the full-period trial finishes on its own
  canCancel(){return this.state.working&&!this.state.created&&Boolean(this.progressActiveId)&&Boolean(this.api.cancelProfileProposal)}
  async cancel(){
    if(!this.canCancel())return false
    const id=this.progressActiveId;this.serial++;this.progressActiveId='';this.stopProgress()
    this.patch({working:false,progressStage:'취소',error:'',failed:''})
    try{await this.api.cancelProfileProposal!(id)}catch{/* the request may have just ended; its reply is ignored either way */}
    return true
  }
  /** -528: an open dialog shows this run itself, so no toast is needed while one is attached. */
  attach(){this.viewers++;return()=>{this.viewers--}}
  watched(){return this.viewers>0}
  dispose=()=>{this.stopProgress();this.disposed=true;this.initialized=false;this.serial++;this.catalogSerial.module++;this.catalogSerial.alarm++}
}

// -313: one proposal per module·date·path while the app runs, so the user can close the dialog or leave the step
// during a long AI request and come back to its progress or result
const kept=new Map<string,ProposalModel>()
export const proposalKey=(logs:LogSelection)=>JSON.stringify([logs.moduleId,logs.date,logs.resolvedPath])
// -528: every kept proposal is a background task; the home queue, job panel, strip and toasts read this list
export type ProposalRun={key:string;logs:LogSelection;model:ProposalModel;state:ProposalState}
let runs:ProposalRun[]=[]
const runListeners=new Set<()=>void>(),unwatch=new Map<string,()=>void>()
function publish(){runs=[...kept].map(([key,model])=>({key,logs:model.logs,model,state:model.snapshot()}));runListeners.forEach(fn=>fn())}
export const subscribeProposalRuns=(fn:()=>void)=>{runListeners.add(fn);return()=>{runListeners.delete(fn)}}
export const proposalRuns=()=>runs
function drop(key:string){unwatch.get(key)?.();unwatch.delete(key);kept.get(key)?.dispose();kept.delete(key)}
export function proposalFor(api:Api,logs:LogSelection,name='',version=1,instructions=''){
  const key=proposalKey(logs);let model=kept.get(key);const s=model?.snapshot()
  // a re-proposal (another name·version·request) replaces a finished or failed one; a running one stays
  if(model&&s&&name&&!s.working&&(s.name!==name||s.version!==version||s.instructions!==instructions)){drop(key);model=undefined}
  if(!model){model=new ProposalModel(api,logs,name,version,instructions);kept.set(key,model);unwatch.set(key,model.subscribe(publish));publish()}
  return model
}
export const keptProposal=(logs:LogSelection)=>kept.get(proposalKey(logs))
export function forgetProposal(logs:LogSelection){drop(proposalKey(logs));publish()}
/** -528: stop a running generation (the backend saves nothing) and remove it from every list. */
export async function cancelProposal(key:string){
  const model=kept.get(key)
  if(!model||!await model.cancel())return false
  if(kept.get(key)===model){drop(key);publish()}
  return true
}
