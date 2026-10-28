import type { BackendApi, BackendResult } from '../../../shared/backend.ts'
import type { ApiRootConfig, ApiSettings } from '../../../shared/api-types.ts'
import type { SettingsAdapter, SettingsData, SettingsSnapshot, SourceType } from './types.ts'

export class SettingsApiError extends Error { readonly conflict: boolean; constructor(message: string, conflict = false) { super(message); this.conflict=conflict } }
function failed(result: Exclude<BackendResult<unknown>, {ok:true}>): never {
  const code=result.error.code
  const messages: Record<string,string> = { EDIT_CONFLICT:'다른 곳에서 설정이 변경됐어요. 편집 내용은 유지했어요. 최신 설정을 다시 불러온 뒤 수정해 주세요.', BACKEND_NOT_READY:'백엔드가 준비되지 않았어요. 연결 상태를 확인하고 다시 불러와 주세요.', SETTINGS_WRITE_FAILED:'설정 파일을 저장하지 못했어요. 디스크 공간과 권한을 확인해 주세요.', RESOURCE_IN_USE:'다른 설정이 참조하거나 마지막으로 남은 모듈은 삭제할 수 없어요.', RESULT_DIRECTORY_CHANGE_REQUIRES_MIGRATION:'실행 중 결과 폴더를 변경할 수 없어요.' }
  throw new SettingsApiError(messages[code] || `설정 요청에 실패했어요 (${code}). 입력은 유지돼요.`,result.status===412)
}
function active(signal: AbortSignal) { if(signal.aborted)throw new DOMException('Aborted','AbortError') }
function metadata(source: SourceType | undefined, scope: string | undefined, path: string): ApiRootConfig {
  if(!source || !['REAL_MASKED','MENTOR_DUMMY','SYNTHETIC'].includes(source) || !scope?.trim())throw Error('로그 경로의 데이터 출처와 마스킹 범위를 입력해 주세요.')
  return { path_template:path,source_type:source,masking_scope:scope.trim() }
}
const canonical = (value: unknown): string => JSON.stringify(value, (_key, item) => item && typeof item === 'object' && !Array.isArray(item) ? Object.fromEntries(Object.keys(item).sort().map(key => [key,item[key]])) : item)
export const emptyBackendSettings = (): SettingsData => ({modules:[],alarmFileTemplate:'',defaultModule:'',rememberLast:true,missingEndMinutes:10,deviationPercent:5,aiEnabled:false,maxEvidenceLines:100,retentionCount:20})
export function settingsView(value: ApiSettings): SettingsData {
  return { modules:value.modules.map(row=>({id:row.pm,name:row.pm,pathTemplate:row.root.path_template,sourceType:row.root.source_type,maskingScope:row.root.masking_scope})), alarmFileTemplate:value.alarm_root?.path_template || '', alarmSourceType:value.alarm_root?.source_type,alarmMaskingScope:value.alarm_root?.masking_scope,
    resultDirectory:value.result_directory,defaultModule:value.default_pm || '',rememberLast:value.remember_last_selection,missingEndMinutes:value.defaults.missing_end_minutes,deviationPercent:value.defaults.deviation_percent,aiEnabled:value.defaults.ai_enabled,maxEvidenceLines:value.defaults.max_evidence_lines,retentionCount:value.retention_count }
}
export function settingsWrite(data: SettingsData, previous: ApiSettings): ApiSettings {
  const modules=data.modules.map(row=>{const old=previous.modules.find(item=>item.pm===row.id);if(old && old.pm!==row.name)throw Error('등록된 PM 이름은 식별자라 이 화면에서 바꿀 수 없어요.');return {...(old || {default_profile_version:null,default_baselines:[]}),pm:row.name,root:metadata(row.sourceType,row.maskingScope,row.pathTemplate)}})
  const defaultPm=data.defaultModule?data.modules.find(row=>row.id===data.defaultModule)?.name:null
  if(data.defaultModule&&!defaultPm)throw Error('처음 고를 모듈을 확인해 주세요.')
  return {...structuredClone(previous),modules,alarm_root:data.alarmFileTemplate?metadata(data.alarmSourceType,data.alarmMaskingScope,data.alarmFileTemplate):null,default_pm:defaultPm || null,remember_last_selection:data.rememberLast,retention_count:data.retentionCount,
    defaults:{...previous.defaults,missing_end_minutes:data.missingEndMinutes,deviation_percent:data.deviationPercent,ai_enabled:data.aiEnabled,max_evidence_lines:data.maxEvidenceLines} }
}
export function createBackendSettingsAdapter(api: Pick<BackendApi,'getSettings'|'replaceSettings'|'checkModule'|'getConnectionStatus'|'inferPathTemplate'>): SettingsAdapter {
  let stored: ApiSettings | null=null,etag='',revision=0,conflicted=false
  function snapshot(value: ApiSettings): SettingsSnapshot { return {version:1,source:'backend',revision:++revision,data:settingsView(value)} }
  return { source:'backend',async load(signal) {
    // Startup can still be running when React mounts. This wait is abortable and never creates mock data.
    const deadline=Date.now()+21000
    while(true){active(signal);const status=await api.getConnectionStatus();active(signal);if(status.state==='ready')break;if(status.state==='failed'||status.state==='stopped'||Date.now()>deadline)throw Error('백엔드 연결을 확인한 뒤 설정을 다시 불러와 주세요.');await new Promise<void>(resolve=>setTimeout(resolve,200))}
    const result=await api.getSettings({});active(signal);if(!result.ok)failed(result);if(!result.etag)throw Error('설정 편집 토큰(ETag)이 없어요. 다시 불러와 주세요.')
    stored=structuredClone(result.data);etag=result.etag;conflicted=false;return snapshot(stored)
  },async save(data,expected,signal) {
    active(signal);if(!stored||!etag||expected!==revision||conflicted)throw new SettingsApiError('최신 설정을 다시 불러온 뒤 저장해 주세요.',conflicted)
    const body=settingsWrite(data,stored),result=await api.replaceSettings({if_match:etag,body});active(signal)
    if(!result.ok){if(result.status===412)conflicted=true;failed(result)}
    if(!result.etag || canonical(result.data)!==canonical(body))throw Error('설정 저장 응답을 확인하지 못했어요. 최신 설정을 다시 불러와 주세요.')
    stored=structuredClone(result.data);etag=result.etag;return snapshot(stored)
  },async inferPathTemplate(pm,selectedPath,targetDate,signal) {
    active(signal)
    const response=await api.inferPathTemplate({query:{pm},body:{selected_path:selectedPath,target_date:targetDate}})
    active(signal);if(!response.ok)failed(response)
    return structuredClone(response.data)
  },async check(module,signal) {
    active(signal);const old=stored?.modules.find(row=>row.pm===module.id)
    if(!old||old.pm!==module.name||old.root.path_template!==module.pathTemplate)throw Error('서버에 저장한 경로만 확인할 수 있어요. 변경 내용을 먼저 저장해 주세요.')
    const result=await api.checkModule({query:{pm:old.pm}});active(signal);if(!result.ok)failed(result)
    if(result.data.pm!==old.pm)throw Error('다른 모듈의 접근 확인 응답이에요.')
    return {source:'backend',moduleId:module.id,pathTemplate:module.pathTemplate,status:result.data.state,days:[]}
  } }
}
