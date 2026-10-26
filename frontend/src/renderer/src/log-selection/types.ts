export type PathSource = 'electron' | 'browser-mock' | 'fixture'
export interface ModuleInfo {
  id: string
  name: string
  pathTemplate: string
  location: 'local' | 'shared'
  access: 'available' | 'denied'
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
export interface Registration { modules: ModuleInfo[]; initialMonth: string }
export interface LogSelectionAdapter {
  readonly source: 'mock'
  registerPath(path: string, signal: AbortSignal): Promise<Registration>
  getMonth(moduleId: string, month: string, signal: AbortSignal): Promise<CalendarDay[]>
  getSummary(moduleId: string, date: string, signal: AbortSignal): Promise<DaySummary>
}
// FE 내부 전달 계약 v1. 분석 실행 요청이나 확정된 BE DTO가 아니다.
export interface LogSelection {
  version: 1
  date: string
  moduleId: string
  resolvedPath: string
  dataSource: 'mock'
  pathSource: PathSource
  selectionRule: 'process-start-date'
  summary: DaySummary
}
