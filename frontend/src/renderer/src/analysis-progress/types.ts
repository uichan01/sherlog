import type { AnalysisPreviewRequest } from '../analysis-confirmation/types.ts'

export const STAGES = ['files', 'parse', 'pair', 'detect', 'compare'] as const
export const STAGE_NAMES = ['파일 읽기', '파싱', 'Run–End 짝 맞추기', '특이사항 검출', '정상 기준 비교'] as const
export type StageId = typeof STAGES[number]
export type Scenario = 'success' | 'partial' | 'failure'
export type RunStatus = 'running' | 'completed' | 'partial' | 'failed' | 'cancelled'
export interface ProgressStage { id: StageId; status: 'pending' | 'running' | 'completed' | 'skipped' | 'failed'; elapsedMs: number }
export interface ProgressSnapshot {
  source: 'mock'; runId: string; requestKey: string; revision: number; status: RunStatus
  percent: number; elapsedMs: number; stages: ProgressStage[]; resultAvailable: boolean
  failure: { stage: StageId; file: string; message: string } | null
}
export interface ProgressAdapter {
  readonly source: 'mock'
  start(request: AnalysisPreviewRequest, scenario: Scenario, signal: AbortSignal): Promise<ProgressSnapshot>
  read(runId: string, signal: AbortSignal): Promise<ProgressSnapshot>
  cancel(runId: string, signal: AbortSignal): Promise<ProgressSnapshot>
}
export interface ResultHandoff {
  kind: 'mock-result-handoff'; source: 'mock'; runId: string
  request: AnalysisPreviewRequest; snapshot: ProgressSnapshot
}
