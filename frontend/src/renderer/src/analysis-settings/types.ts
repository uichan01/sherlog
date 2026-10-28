import type { ApiPathTemplateResult, ApiDateItemPage } from '../../../shared/api-types.ts'
export type SourceType = 'REAL_MASKED' | 'MENTOR_DUMMY' | 'SYNTHETIC'
export interface SettingsModule { id: string; name: string; pathTemplate: string; sourceType?: SourceType; maskingScope?: string; defaultProfileVersion?:string|null; defaultBaselineCount?:number }
export interface SettingsDates {month:string;page:ApiDateItemPage|null;loading:boolean;error:string}
export interface SettingsData {
  modules: SettingsModule[]; alarmFileTemplate: string; defaultModule: string
  rememberLast: boolean; missingEndMinutes: number; deviationPercent: number
  aiEnabled: boolean; maxEvidenceLines: number; retentionCount: number
  alarmSourceType?: SourceType; alarmMaskingScope?: string; resultDirectory?: string
}
export interface SettingsSnapshot { version: 1; source: 'mock' | 'backend'; revision: number; data: SettingsData }
export interface PathCheck {
  source: 'mock' | 'backend'; moduleId: string; pathTemplate: string
  status: 'available' | 'denied' | 'unknown' | 'missing' | 'error'; days: string[]
}
export interface SettingsAdapter {
  readonly source: 'mock' | 'backend'
  load?(signal: AbortSignal): Promise<SettingsSnapshot>
  save(data: SettingsData, revision: number, signal: AbortSignal): Promise<SettingsSnapshot>
  check(module: SettingsModule, signal: AbortSignal): Promise<PathCheck>
  inferPathTemplate?(pm: string, selectedPath: string, targetDate: string, signal: AbortSignal): Promise<ApiPathTemplateResult>
  dates?(module:SettingsModule,month:string,cursor:string|undefined,signal:AbortSignal):Promise<ApiDateItemPage>
}
