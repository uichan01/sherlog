import type { DiscoveryApi } from './moduleDiscovery.ts'
import type { BackendApi, BackendResult } from '../../../shared/backend.ts'
import type { ApiRootConfig, ApiSettings } from '../../../shared/api-types.ts'
import type { SettingsAdapter, SettingsData, SettingsSnapshot, SourceType } from './types.ts'
import { BUSY_CHECK, BUSY_RETRY_MS, retryBusy } from '../lib/catalogBusy.ts'

export class SettingsApiError extends Error { readonly conflict: boolean; constructor(message: string, conflict = false) { super(message); this.conflict=conflict } }
function failed(result: Exclude<BackendResult<unknown>, {ok:true}>): never {
  const code=result.error.code
  const messages: Record<string,string> = { EDIT_CONFLICT:'다른 곳에서 설정 변경됨 · 편집 내용 유지 · 최신 설정을 불러온 뒤 수정', BACKEND_NOT_READY:'백엔드 준비 안 됨 · 연결 상태 확인 후 다시 불러오기', SETTINGS_WRITE_FAILED:'설정 파일 저장 실패 · 디스크 공간과 권한 확인', RESOURCE_IN_USE:'다른 설정이 참조하거나 마지막 남은 모듈은 삭제 불가', RESULT_DIRECTORY_CHANGE_REQUIRES_MIGRATION:'실행 중 결과 폴더 변경 불가', BUSY:BUSY_CHECK }
  throw new SettingsApiError(messages[code] || `설정 요청 실패 (${code}) · 입력 유지`,result.status===412)
}
function active(signal: AbortSignal) { if(signal.aborted)throw new DOMException('Aborted','AbortError') }
function metadata(source: SourceType | undefined, scope: string | undefined, path: string): ApiRootConfig {
  return { path_template:path,source_type:source ?? 'REAL',masking_scope:scope?.trim() ?? '' }
}
const canonical = (value: unknown): string => JSON.stringify(value, (_key, item) => item && typeof item === 'object' && !Array.isArray(item) ? Object.fromEntries(Object.keys(item).sort().map(key => [key,item[key]])) : item)
export const emptyBackendSettings = (): SettingsData => ({modules:[],alarmFileTemplate:'',defaultModule:'',rememberLast:true,missingEndMinutes:10,deviationPercent:5,aiEnabled:false,maxEvidenceLines:100,retentionCount:20})
export function settingsView(value: ApiSettings): SettingsData {
  return { modules:value.modules.map(row=>{if(!row.module_id)throw Error('서버 모듈 ID 없음 · 최신 설정 다시 불러오기');return {id:row.module_id,equipmentId:row.equipment_id,aliases:[...row.aliases],name:row.pm,pathTemplate:row.root.path_template,sourceType:row.root.source_type ?? 'REAL',maskingScope:row.root.masking_scope ?? '',defaultProfileVersion:row.default_profile_version,defaultBaselineCount:row.default_baselines.length,alarmRoot:row.alarm_root?structuredClone(row.alarm_root):null}}), alarmRoots:structuredClone(value.alarm_roots), alarmFileTemplate:'',
    resultDirectory:value.result_directory,defaultModule:value.default_module_id || '',rememberLast:value.remember_last_selection,missingEndMinutes:value.defaults.missing_end_minutes,deviationPercent:value.defaults.deviation_percent,aiEnabled:value.defaults.ai_enabled,maxEvidenceLines:value.defaults.max_evidence_lines,retentionCount:value.retention_count }
}
export function settingsWrite(data: SettingsData, previous: ApiSettings): ApiSettings {
  const modules=data.modules.map(row=>{
    const old=previous.modules.find(item=>item.module_id===row.id)
    if(!row.equipmentId?.trim()||row.equipmentId.trim()!==row.equipmentId)throw Error('설비 식별번호 입력 필요')
    if(old&&old.equipment_id!==row.equipmentId)throw Error('등록된 모듈의 설비 식별번호는 변경 불가 · 삭제 후 다시 등록')
    const profile=row.defaultProfileVersion===undefined?old?.default_profile_version??null:row.defaultProfileVersion
    if(old?.default_baselines.length&&profile!==old.default_profile_version)throw Error('기본 정상 기준 참조가 있는 모듈의 프로파일은 이 화면에서 변경 불가 · 기존 참조 유지')
    return {...(old || {default_profile_version:null,default_baselines:[]}),module_id:old?.module_id??null,equipment_id:row.equipmentId,aliases:[...(row.aliases??old?.aliases??[])],default_profile_version:profile,pm:row.name,root:metadata(row.sourceType,row.maskingScope,row.pathTemplate),
      // -234: the PM's own alarm log; the server stores null when unset, so send it every time
      alarm_root:row.alarmRoot?.path_template?metadata(row.alarmRoot.source_type,row.alarmRoot.masking_scope,row.alarmRoot.path_template):null}
  })
  if(data.defaultModule&&!modules.some(row=>row.module_id===data.defaultModule))throw Error('새 모듈은 먼저 등록한 뒤 기본 모듈로 선택')
  const equipment=new Set(modules.map(row=>row.equipment_id)),alarm_roots:ApiSettings['alarm_roots']={}
  for(const [id,root] of Object.entries(data.alarmRoots??previous.alarm_roots))if(equipment.has(id)&&root.path_template)alarm_roots[id]=metadata(root.source_type,root.masking_scope,root.path_template)
  return {...structuredClone(previous),modules,alarm_roots,default_module_id:data.defaultModule||null,remember_last_selection:data.rememberLast,retention_count:data.retentionCount,
    defaults:{...previous.defaults,missing_end_minutes:data.missingEndMinutes,deviation_percent:data.deviationPercent,ai_enabled:data.aiEnabled,max_evidence_lines:data.maxEvidenceLines} }
}
// New IDs are the only fields the server may add; every other saved value must match.
export function savedSettingsMatch(body:ApiSettings,saved:ApiSettings,previous:ApiSettings):boolean {
  if(saved.modules.length!==body.modules.length)return false
  const ids=saved.modules.map(row=>row.module_id)
  if(ids.some(id=>typeof id!=='string'||!id.trim())||new Set(ids).size!==ids.length)return false
  const normalized=structuredClone(body)
  for(let i=0;i<normalized.modules.length;i++){
    const requested=normalized.modules[i],received=saved.modules[i]
    if(requested.module_id===null){if(previous.modules.some(row=>row.module_id===received.module_id))return false;requested.module_id=received.module_id}
  }
  return canonical(normalized)===canonical(saved)
}
// -341: the -315 checks after a load or save may overlap the log selection reload; a BUSY check or date read is asked once more
export function createBackendSettingsAdapter(api: Pick<BackendApi,'getSettings'|'replaceSettings'|'checkModule'|'getConnectionStatus'|'inferPathTemplate'|'listLogDates'|'findPmCandidates'> & DiscoveryApi, busyRetryMs = BUSY_RETRY_MS): SettingsAdapter {
  let stored: ApiSettings | null=null,etag='',revision=0,conflicted=false
  function snapshot(value: ApiSettings): SettingsSnapshot { return {version:1,source:'backend',revision:++revision,data:settingsView(value)} }
  return { source:'backend',discoverModules:api.discoverModules?async(input,signal)=>{active(signal);const result=await api.discoverModules!({body:input});active(signal);if(!result.ok)failed(result);return structuredClone(result.data)}:undefined,async load(signal) {
    // Startup can still be running when React mounts. This wait is abortable and never creates mock data.
    const deadline=Date.now()+21000
    while(true){active(signal);const status=await api.getConnectionStatus();active(signal);if(status.state==='ready')break;if(status.state==='failed'||status.state==='stopped'||Date.now()>deadline)throw Error('백엔드 연결 확인 후 설정 다시 불러오기');await new Promise<void>(resolve=>setTimeout(resolve,200))}
    const result=await api.getSettings({});active(signal);if(!result.ok)failed(result);if(!result.etag)throw Error('설정 편집 토큰(ETag) 없음 · 다시 불러오기')
    stored=structuredClone(result.data);etag=result.etag;conflicted=false;return snapshot(stored)
  },async save(data,expected,signal) {
    active(signal);if(!stored||!etag||expected!==revision||conflicted)throw new SettingsApiError('최신 설정을 다시 불러온 뒤 저장',conflicted)
    const body=settingsWrite(data,stored),result=await api.replaceSettings({if_match:etag,body});active(signal)
    if(!result.ok){if(result.status===412)conflicted=true;failed(result)}
    if(!result.etag || !savedSettingsMatch(body,result.data,stored))throw Error('설정 저장 응답 확인 실패 · 최신 설정 다시 불러오기')
    stored=structuredClone(result.data);etag=result.etag;return snapshot(stored)
  },async inferPathTemplate(pm,selectedPath,targetDate,signal) {
    active(signal)
    const response=await api.inferPathTemplate({body:{selected_path:selectedPath,target_date:targetDate}})
    active(signal);if(!response.ok)failed(response)
    return structuredClone(response.data)
  },async pmCandidates(path,date,signal) {
    active(signal);const result=await api.findPmCandidates({body:{path_template:path,target_date:date}});active(signal);if(!result.ok)failed(result);return structuredClone(result.data)
  },async dates(module,month,cursor,signal) {
    active(signal);const saved=stored?.modules.find(row=>row.module_id===module.id),expected=etag
    if(!saved||saved.equipment_id!==module.equipmentId||saved.pm!==module.name||saved.root.path_template!==module.pathTemplate)throw Error('저장된 모듈 경로만 날짜 조회 가능 · 먼저 저장')
    const before=await api.getSettings({});active(signal);if(!before.ok)failed(before);if(before.etag!==expected)throw Error('조회 뒤 서버 설정 변경됨 · 최신 설정 다시 불러오기')
    const result=await retryBusy(()=>api.listLogDates({query:{module_id:saved.module_id!,month:month.replace('-',''),limit:100,...(cursor?{cursor}:{})}}),signal,busyRetryMs);active(signal);if(!result.ok)failed(result)
    const after=await api.getSettings({});active(signal);if(!after.ok)failed(after);if(after.etag!==expected)throw Error('날짜 조회 중 서버 설정 변경됨 · 최신 설정 다시 불러오기')
    return structuredClone(result.data)
  },async check(module,signal) {
    active(signal);const old=stored?.modules.find(row=>row.module_id===module.id)
    if(!old||old.equipment_id!==module.equipmentId||old.pm!==module.name||old.root.path_template!==module.pathTemplate)throw Error('저장된 경로만 확인 가능 · 변경 내용 먼저 저장')
    const result=await retryBusy(()=>api.checkModule({query:{module_id:old.module_id!}}),signal,busyRetryMs);active(signal);if(!result.ok)failed(result)
    if(result.data.module_id!==old.module_id)throw Error('다른 모듈의 접근 확인 응답')
    return {source:'backend',moduleId:module.id,pathTemplate:module.pathTemplate,status:result.data.state,days:[]}
  } }
}
