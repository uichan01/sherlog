import type { BackendApi, BackendResult } from '../../../../shared/backend.ts'
import type { ApiParsingProfile, ApiProfileRecord, ApiProfileSummaryPage, ApiProfileValidation } from '../../../../shared/api-types.ts'
import type { LogSelection } from '../../log-selection/types.ts'
import { manualError, type ManualError } from './manualErrors.ts'

export type ProfileApi = Pick<BackendApi,'getSettings'|'listProfiles'|'getProfile'|'createProfile'|'replaceProfileDraft'|'validateProfile'|'approveProfile'|'deleteProfile'>
export type StatusFilter = '' | 'draft' | 'validated' | 'approved'
class RequestError extends Error { code: string; response?: Extract<BackendResult<never>,{ok:false}>['error']; constructor(code: string,message: string,response?: Extract<BackendResult<never>,{ok:false}>['error']){super(message);this.code=code;this.response=response} }
const messages: Record<string,string> = {EDIT_CONFLICT:'다른 곳에서 프로파일이 변경됨 · 입력은 유지함 · 편집을 취소하고 최신 프로파일을 다시 조회 필요',REVALIDATION_REQUIRED:'규칙·설정·표본이 바뀜 · 현재 파일로 다시 검증 필요',CURSOR_STALE:'프로파일 목록이 바뀜 · 첫 페이지부터 다시 조회 필요',BUSY:'다른 표본 검증이 진행 중 · 잠시 후 다시 시도 필요',QUERY_BUDGET_EXCEEDED:'표본 검증 시간이 초과됨 · 파일과 규칙 확인 필요',BACKEND_NOT_READY:'분석 엔진이 준비되지 않음 · 연결 상태 확인 필요',BACKEND_REQUEST_FAILED:'분석 엔진 연결이 끊김 · 분석 엔진을 다시 연결한 뒤 다시 시도 필요',RESOURCE_NOT_FOUND:'프로파일이나 등록된 모듈 찾기 실패 · 최신 목록과 설정 확인 필요',VALIDATION_ERROR:'요청 입력 형식이 맞지 않음 · 앱과 분석 엔진을 재시작해 버전을 맞춘 뒤 다시 시도하세요. 계속되면 선택 날짜·모듈과 입력값을 확인하세요'}
// -394: what a manual registration's refusal means for the person who typed the rules
const createMessages: Record<string,string> = {VALIDATION_ERROR:'규칙 JSON이 서버 형식 검사를 통과하지 못함 · 각 항목의 log_type·file_patterns·header·rules와 정규식 확인 필요',RESOURCE_IN_USE:'같은 이름·버전의 프로파일이 이미 있음 · 버전을 올려 저장 필요'}
function result<T>(response: BackendResult<T>, own: Record<string,string> = {}): T {if(response.ok)return response.data;const error=response.error,details=(error.details||[]).slice(0,5).map(item=>[item.field,item.reason].filter(Boolean).join(': ')).join(' · '),message=own[error.code]||messages[error.code]||`프로파일 요청 실패 (${error.code})`;throw new RequestError(error.code,`${message}${details?` · 서버 검사: ${details}`:''}${error.request_id?` (요청 ID: ${error.request_id})`:''}`,error)}
function tagged<T>(response: BackendResult<T>, own?: Record<string,string>) {const value=result(response,own);if(!response.ok||!response.etag)throw Error('편집 토큰(ETag)이 없음 · 다시 조회 필요');return {value,etag:response.etag}}
export function reportAllows(validation: ApiProfileValidation | null) {
  if(!validation)return false
  const kinds=new Map(validation.report.log_types.map(row=>[row.log_type,row])),alarm=kinds.get('alarm')
  return validation.report.can_proceed && ['sequence','submodule'].every(kind=>kinds.has(kind)&&kinds.get(kind)!.verdict!=='none') && (Boolean(alarm&&alarm.verdict!=='none'&&!Object.keys(alarm.failed_files||{}).length)||validation.allow_alarm_unavailable)
}
interface State { manualError:ManualError|null; page:ApiProfileSummaryPage|null; filter:StatusFilter; listing:boolean; listError:string; record:ApiProfileRecord|null; selectedId:string; etag:string; loading:boolean; working:boolean; error:string; notice:string; live:ApiProfileValidation|null; fresh:boolean; allowAlarm:boolean; warningsAccepted:boolean; conflict:boolean }
export class BackendProfileModel {
  private state:State={manualError:null,page:null,filter:'',listing:false,listError:'',record:null,selectedId:'',etag:'',loading:false,working:false,error:'',notice:'',live:null,fresh:false,allowAlarm:false,warningsAccepted:false,conflict:false}
  private listeners=new Set<()=>void>();private listSerial=0;private detailSerial=0;private mutationSerial=0
  private api:ProfileApi;private logs:LogSelection
  constructor(api:ProfileApi,logs:LogSelection){this.api=api;this.logs=structuredClone(logs)}
  snapshot=()=>this.state
  subscribe=(fn:()=>void)=>{this.listeners.add(fn);return()=>{this.listeners.delete(fn)}}
  private patch(change:Partial<State>){this.state={...this.state,...change};this.listeners.forEach(fn=>fn())}
  clearManualError(){this.patch({manualError:null})}
  busy(){return this.state.working||this.state.loading}
  async load(cursor?:string){
    const serial=++this.listSerial,filter=this.state.filter;this.patch({listing:true,listError:''})
    try {const page=result(await this.api.listProfiles({query:{limit:100,...(filter?{status:filter}:{}),...(cursor?{cursor}:{})}}));if(serial!==this.listSerial)return
      if(page.page.provisional||new Set(page.items.map(row=>row.profile_version)).size!==page.items.length)throw Error('확정되지 않았거나 중복된 프로파일 목록')
      this.patch({page:structuredClone(page),listing:false})
      // every first-page load re-reads the AI setting, so turning AI on shows after a list refresh (-310)
      const settings=cursor?null:result(await this.api.getSettings({}));if(serial!==this.listSerial)return

      if(!this.state.selectedId){
        let preferred:string|null=null
        if(settings&&!filter){const module=settings.modules.find(row=>row.module_id===this.logs.moduleId);if(!module||module.root.path_template.replaceAll('{날짜}',this.logs.date)!==this.logs.resolvedPath)throw Error('선택 후 모듈 경로가 바뀜 · 로그 선택에서 다시 확인 필요');preferred=module.default_profile_version||null}
        if(serial!==this.listSerial||this.state.selectedId)return
        if(preferred)await this.select(preferred)
        // -348: without a module default the app's latest built-in profile comes first, then any approved one
        else if(page.items.length)await this.select(page.items.find(row=>row.builtin==='latest')?.profile_version||page.items.find(row=>row.status==='approved')?.profile_version||page.items[0].profile_version)
      }
    }catch(error){if(serial===this.listSerial)this.patch({listing:false,listError:error instanceof Error?error.message:'목록 불러오기 실패'})}
  }
  async filter(value:StatusFilter){if(this.state.working)return;this.patch({filter:value,page:null});await this.load()}
  async select(id:string){
    if(this.state.working)return
    const serial=++this.detailSerial;this.patch({selectedId:id,record:null,etag:'',loading:true,error:'',notice:'',live:null,fresh:false,allowAlarm:false,warningsAccepted:false,conflict:false})
    try {const detail=tagged(await this.api.getProfile({query:{profile_version:id}}));if(serial!==this.detailSerial)return;if(detail.value.profile_version!==id)throw Error('다른 프로파일의 조회 결과');this.patch({record:structuredClone(detail.value),etag:detail.etag,loading:false});const saved=detail.value.validation;const root=saved&&Object.entries(saved.roots).find(([key])=>key!=='alarm')?.[1];if(detail.value.profile.source==='llm'&&saved?.full_trial&&saved.selection.module_id===this.logs.moduleId&&saved.selection.target_date===this.logs.date&&root?.path_template.replaceAll('{날짜}',this.logs.date)===this.logs.resolvedPath){this.patch({live:structuredClone(saved),fresh:true,allowAlarm:saved.allow_alarm_unavailable})}else await this.validate(detail.value.profile.source==='llm')}
    catch(error){if(serial===this.detailSerial)this.patch({loading:false,error:error instanceof Error?error.message:'상세 조회 실패'})}
  }
  allowAlarm(value:boolean){if(this.busy())return;this.patch({allowAlarm:value,fresh:false,warningsAccepted:false,notice:''})}
  acceptWarnings(value:boolean){if(!this.busy())this.patch({warningsAccepted:value})}
  private fail(error:unknown){const code=error instanceof RequestError?error.code:'';this.patch({working:false,error:error instanceof Error?error.message:'프로파일 요청 실패',fresh:false,warningsAccepted:false,conflict:code==='EDIT_CONFLICT'})}
  private async scope(){
    if(this.logs.dataSource!=='backend')throw Error('실제 로그 선택이 필요함')
    const settings=result(await this.api.getSettings({})),module=settings.modules.find(row=>row.module_id===this.logs.moduleId)
    if(!module||module.root.path_template.replaceAll('{날짜}',this.logs.date)!==this.logs.resolvedPath)throw Error('선택 후 모듈 경로가 바뀜 · 로그 선택에서 다시 조회 필요')
  }
  // Replaces the selected draft's rules; the old proof is invalid from the start.
  async save(profile:ApiParsingProfile):Promise<boolean>{
    if(this.busy()||this.state.conflict||!this.state.record||this.state.record.profile.status==='approved')return false
    const serial=++this.mutationSerial,id=this.state.selectedId;this.patch({manualError:null,working:true,error:'',notice:'',fresh:false,live:null,warningsAccepted:false})
    try {const saved=tagged(await this.api.replaceProfileDraft({query:{profile_version:id},if_match:this.state.etag,body:{profile:structuredClone(profile)}}));if(serial!==this.mutationSerial)return false
      if(!this.matches(saved.value,profile)||saved.value.profile_version!==id)throw Error('저장 응답의 프로파일 ID가 다름')
      this.detailSerial++;this.patch({record:structuredClone(saved.value),selectedId:saved.value.profile_version,etag:saved.etag,working:false,conflict:false,notice:'프로파일을 저장함 · 현재 파일의 표본 확인 중'});await this.load();await this.validate();return true
    }catch(error){if(serial===this.mutationSerial){this.fail(error);const display=manualError(error instanceof RequestError&&error.response?error.response:{code:"SAVE_FAILED",message:"",details:[],retryable:false,request_id:""},profile.log_types);this.patch({error:display.summary,manualError:display})}return false}
  }
  // -394: '' when registered, else the reason for the editor. A refused registration keeps the current selection and its validation.
  async create(profile:ApiParsingProfile):Promise<string>{
    if(this.busy())return '요청이 진행 중'
    const serial=++this.mutationSerial;this.patch({manualError:null,working:true,notice:''})
    try {const saved=tagged(await this.api.createProfile({body:{profile:structuredClone(profile)}}),createMessages);if(serial!==this.mutationSerial)return ''
      if(!this.matches(saved.value,profile))throw Error('저장 응답의 프로파일이 다름')
      this.detailSerial++;this.patch({record:structuredClone(saved.value),selectedId:saved.value.profile_version,etag:saved.etag,working:false,error:'',conflict:false,live:null,fresh:false,warningsAccepted:false,notice:'프로파일을 저장함 · 현재 파일의 표본 확인 중'});await this.load();await this.validate();return ''
    }catch(error){if(serial===this.mutationSerial)this.patch({working:false,manualError:manualError(error instanceof RequestError&&error.response?error.response:{code:'SAVE_FAILED',message:'',details:[],retryable:false,request_id:''},profile.log_types)});return error instanceof Error?error.message:'프로파일 저장 실패'}
  }
  private matches(saved:ApiProfileRecord,profile:ApiParsingProfile){return saved.profile.status==='draft'&&saved.profile.name===profile.name&&saved.profile.version===profile.version&&saved.profile.source===profile.source&&saved.validation===null}
  async validate(full=false){
    if(this.busy()||!this.state.record||this.state.conflict)return
    const serial=++this.mutationSerial,id=this.state.selectedId,allow=this.state.allowAlarm,etag=this.state.etag
    this.patch({working:true,error:'',notice:'',fresh:false,live:null,warningsAccepted:false})
    try {await this.scope();if(serial!==this.mutationSerial)return
      const validation=tagged(await this.api.validateProfile({query:{profile_version:id},if_match:etag,body:{selection:{module_id:this.logs.moduleId,target_date:this.logs.date},allow_alarm_unavailable:allow,...(full?{full:true}:{})}}));if(serial!==this.mutationSerial)return
      const live=validation.value,root=Object.entries(live.roots).find(([key])=>key!=='alarm')?.[1]
      if(live.selection.module_id!==this.logs.moduleId||live.selection.target_date!==this.logs.date||live.report.profile_version!==id||live.allow_alarm_unavailable!==allow||!root||root.path_template.replaceAll('{날짜}',this.logs.date)!==this.logs.resolvedPath)throw Error('현재 모듈·날짜·경로와 검증 결과가 다름')
      const detail=tagged(await this.api.getProfile({query:{profile_version:id}}));if(serial!==this.mutationSerial)return
      if(detail.etag!==validation.etag||detail.value.profile_version!==id)throw new RequestError('EDIT_CONFLICT',messages.EDIT_CONFLICT)
      this.patch({record:structuredClone(detail.value),etag:detail.etag,live:structuredClone(live),fresh:true,working:false,notice:full?'선택 기간 전체 시험 파싱을 완료했습니다. 실행 짝과 메타데이터 결과를 확인하세요.':'대표 파일 앞 200줄을 검증했습니다.'})
    }catch(error){if(serial===this.mutationSerial)this.fail(error)}
  }
  approvalReason(){const s=this.state;if(this.busy())return '요청이 진행 중';if(s.conflict)return '최신 프로파일 다시 조회 필요';if(s.record?.profile.status==='approved')return '이미 승인된 프로파일';if(!s.fresh||!s.live)return '현재 모듈·날짜로 먼저 검증 필요';if(s.record?.profile.source==='llm'&&!s.live.full_trial)return '선택 기간 전체 시험 파싱 필요';if(s.live.full_trial&&!s.live.full_trial.can_approve)return '전체 시험 파싱의 미파싱 줄·누락 메타데이터 확인 필요';if(!reportAllows(s.live)||s.record?.profile.status!=='validated')return '필수 로그 또는 알람 제외 동의 확인 필요';return ''}
  async approve(){
    if(this.approvalReason())return
    const serial=++this.mutationSerial,id=this.state.selectedId;this.patch({working:true,error:'',notice:''})
    try {const saved=tagged(await this.api.approveProfile({query:{profile_version:id},if_match:this.state.etag}));if(serial!==this.mutationSerial)return
      if(saved.value.profile_version!==id||saved.value.profile.status!=='approved')throw Error('승인 상태 확인 실패')
      this.patch({record:structuredClone(saved.value),etag:saved.etag,working:false,notice:'프로파일을 승인해 실제 저장함 · 승인된 규칙은 불변이며 변경하려면 새 버전으로 복사 필요'});await this.load()
    }catch(error){if(serial===this.mutationSerial)this.fail(error)}
  }
  // -349: '' when deleted, else the reason to show. A refusal keeps the current selection and its validation as they are;
  // deleting the selected profile clears it first, then the list reload picks the default again.
  async remove(row:{profile_version:string}):Promise<string>{
    if(this.busy())return '요청이 진행 중'
    const serial=++this.mutationSerial,id=row.profile_version,selected=id===this.state.selectedId&&Boolean(this.state.etag);this.patch({working:true,error:'',notice:''})
    try {const etag=selected?this.state.etag:tagged(await this.api.getProfile({query:{profile_version:id}})).etag;if(serial!==this.mutationSerial)return ''
      const response=await this.api.deleteProfile({query:{profile_version:id},if_match:etag});if(serial!==this.mutationSerial)return ''
      if(!response.ok){const {code,message,details}=response.error;this.patch({working:false})
        return code==='PROFILE_IN_USE'?[message,...(details||[]).map(item=>item.reason)].join(' '):code==='EDIT_CONFLICT'?'다른 곳에서 프로파일이 바뀜 · 목록을 다시 조회한 뒤 삭제 필요':messages[code]||`프로파일 삭제 실패 (${code})`}
      if(id===this.state.selectedId){this.detailSerial++;this.patch({selectedId:'',record:null,etag:'',live:null,fresh:false,allowAlarm:false,warningsAccepted:false,conflict:false})}
      this.patch({working:false});await this.load();return ''
    }catch(error){if(serial===this.mutationSerial)this.patch({working:false});return error instanceof Error?error.message:'프로파일 삭제 실패'}
  }
  selection(){const s=this.state;if(this.busy()||s.conflict||s.record?.profile.status!=='approved'||!s.fresh||!s.live||!reportAllows(s.live))return null;return structuredClone({source:'backend' as const,logs:this.logs,profile_version:s.record.profile_version,allow_alarm_unavailable:s.live.allow_alarm_unavailable,validation:s.live})}
  dispose=()=>{this.listSerial++;this.detailSerial++;this.mutationSerial++}
}
export type BackendReadingSelection = NonNullable<ReturnType<BackendProfileModel['selection']>> & {baselines?:import('../../../../shared/api-types.ts').ApiBaselineChoice[]}
