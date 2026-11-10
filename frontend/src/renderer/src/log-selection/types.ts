export type PathSource = 'electron' | 'browser-mock' | 'fixture' | 'settings-api'
export interface ModuleInfo {
  id: string
  name: string
  equipmentId?: string
  pm?: string
  alarmRegistered?: boolean
  pathTemplate: string
  location: 'local' | 'shared'
  access: 'available' | 'denied' | 'missing' | 'error' | 'unknown' | 'busy'  // busy: BE path scans full even after a retry (-341)
}
export interface CalendarDay { date: string; hasLogs: boolean; analyzed: boolean }
// DATA DaySummary와 같은 필드. 이 타입은 HTTP endpoint 계약이 아니다.
export interface DaySummary {
  date: string
  file_count: number
  first_ts: string | null
  last_ts: string | null
  recipes: string[]
}
export interface Registration { modules: ModuleInfo[]; initialMonth: string; defaultModuleId?: string }
// Session-only input checkpoint. Access and file results must be queried again on restore.
export interface LogSelectionDraft {
  source: 'mock' | 'backend'
  modules: ModuleInfo[]
  moduleId: string
  month: string
  date: string
  selectedPath: string
  pathSource: PathSource
}
export interface LogSelectionAdapter {
  readonly source: 'mock' | 'backend'
  loadRegistered?(signal: AbortSignal): Promise<Registration>
  registerPath(path: string, signal: AbortSignal): Promise<Registration>
  getMonth(moduleId: string, month: string, signal: AbortSignal): Promise<CalendarDay[]>
  getSummary(moduleId: string, date: string, signal: AbortSignal): Promise<DaySummary>
}
// FE 내부 전달 계약 v1. 분석 실행 요청이나 확정된 BE DTO가 아니다.
export interface LogSelection {
  version: 1
  date: string
  moduleId: string
  moduleName?: string  // backend: the registered name shown instead of the id
  resolvedPath: string
  dataSource: 'mock' | 'backend'
  pathSource: PathSource
  selectionRule: 'process-start-date'
  summary: DaySummary
}
