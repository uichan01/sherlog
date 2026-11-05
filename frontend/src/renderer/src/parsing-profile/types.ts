import type { LogSelection, PathSource } from '../log-selection/types.ts'
export const LOG_TYPES = ['Sequence', 'Submodule', 'Alarm'] as const
export type LogType = typeof LOG_TYPES[number]
// FE 목록/미리보기 계약. DATA ParsingProfile JSON이나 확정된 BE endpoint가 아니다.
export interface ProfileOption {
  id: string; name: string; version: number
  status: 'draft' | 'validated' | 'approved'; recommended: boolean
  description: string
  sampleReadCounts: Record<LogType, number>
  moduleAliases: Record<string, string>
}
export interface PreviewRow {
  kind: LogType; fileName: string; totalLines: number
  sampledLines: number; readLines: number; failedLines: number
}
export interface ProfilePreview {
  logKey: string; profileId: string; alarmFolder: string
  rows: PreviewRow[]; source: 'mock'
}
export interface ProfileAdapter {
  readonly source: 'mock'
  listProfiles(logs: LogSelection, signal: AbortSignal): Promise<{ profiles: ProfileOption[]; alarmFolder: string }>
  preview(logs: LogSelection, profile: ProfileOption, alarmFolder: string, signal: AbortSignal): Promise<ProfilePreview>
}
export interface ReadingSelection {
  version: 1; logs: LogSelection
  profile: { id: string; name: string; version: number }
  alarm: { folder: string; pathSource: PathSource; include: boolean }
  preview: ProfilePreview; dataSource: 'mock'
}
export function logKey(logs: LogSelection): string {
  return JSON.stringify([logs.date, logs.dates, logs.moduleId, logs.resolvedPath, logs.pathSource, logs.dataSource, logs.summary, logs.targets])
}
