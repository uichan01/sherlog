import type { ResultHandoff } from '../analysis-progress/types.ts'

export type ResultStatus = 'stopped' | 'unknown' | 'warning' | 'normal'
export type Judgment = { value: 'checked' | 'irrelevant' | 'memo'; memo: string; at: string }
export interface ResultEvent {
  id: string; time: string; file: string; line: number; kind: 'Sequence' | 'Submodule' | 'Alarm'
  submodule: string; level: 'ERROR' | 'WARN' | 'INFO' | 'DEBUG'
  type: 'run' | 'end' | 'alarm' | 'parameter' | 'message'; message: string; raw: string
}
export interface Candidate {
  id: string; title: string; kind: string; fact: string; impact: string; check: string
  evidence: string[]; classification: null
}
export interface ExecutionResult {
  id: string; waferId: string; slot: number; recipe: string; process: 'PROC' | 'POST'
  start: string | null; end: string | null; durationSeconds: number | null
  pairing: 'paired' | 'range_cut' | 'not_run'; endStatus: 'normal' | 'aborted' | null
  status: ResultStatus; reason: string; completedSteps: number; totalSteps: number
  events: ResultEvent[]; candidates: Candidate[]
}
export interface ResultDataset {
  source: 'mock'; runId: string; requestKey: string; executions: ExecutionResult[]
}
// FE-only adapter. No job/execution HTTP DTO or real job ID is assumed here.
export interface ResultAdapter { load(handoff: ResultHandoff, signal: AbortSignal): Promise<ResultDataset> }
