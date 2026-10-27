export interface SettingsModule { id: string; name: string; pathTemplate: string }
export interface SettingsData {
  modules: SettingsModule[]; alarmFileTemplate: string; defaultModule: string
  rememberLast: boolean; missingEndMinutes: number; deviationPercent: number
  aiEnabled: boolean; maxEvidenceLines: number; retentionCount: number
}
export interface SettingsSnapshot { version: 1; source: 'mock'; revision: number; data: SettingsData }
export interface PathCheck {
  source: 'mock'; moduleId: string; pathTemplate: string
  status: 'available' | 'denied' | 'unknown'; days: string[]
}
export interface SettingsAdapter {
  readonly source: 'mock'
  save(data: SettingsData, revision: number, signal: AbortSignal): Promise<SettingsSnapshot>
  check(module: SettingsModule, signal: AbortSignal): Promise<PathCheck>
}
