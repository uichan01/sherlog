import type { DiscoverModules } from './moduleDiscovery.ts'
import type { ApiPathTemplateResult, ApiDateItemPage, ApiRootConfig, ApiPmCandidateResult } from '../../../shared/api-types.ts'
export type SourceType = NonNullable<ApiRootConfig['source_type']>
export interface SettingsModule { id: string; equipmentId?: string; aliases?: string[]; name: string; pathTemplate: string; sourceType?: SourceType; maskingScope?: string; defaultProfileVersion?:string|null; defaultBaselineCount?:number; alarmRoot?:ApiRootConfig|null }
export interface SettingsDates {month:string;page:ApiDateItemPage|null;loading:boolean;error:string}
export interface SettingsData {
  modules: SettingsModule[]; alarmRoots?: Record<string, ApiRootConfig>; alarmFileTemplate: string; defaultModule: string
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
  discoverModules?: DiscoverModules
  load?(signal: AbortSignal): Promise<SettingsSnapshot>
  save(data: SettingsData, revision: number, signal: AbortSignal): Promise<SettingsSnapshot>
  check(module: SettingsModule, signal: AbortSignal): Promise<PathCheck>
  inferPathTemplate?(pm: string, selectedPath: string, targetDate: string, signal: AbortSignal): Promise<ApiPathTemplateResult>
  pmCandidates?(path: string, date: string, signal: AbortSignal): Promise<ApiPmCandidateResult>
  dates?(module:SettingsModule,month:string,cursor:string|undefined,signal:AbortSignal):Promise<ApiDateItemPage>
}
