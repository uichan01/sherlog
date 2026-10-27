import type { LogSelection } from '../log-selection/types.ts'
import type { LogType, ProfileOption } from '../parsing-profile/types.ts'

export interface SampleSetup { name: string; samples: Record<LogType, string[]> }
export interface ReviewLaunch extends SampleSetup { id: string; logs: LogSelection }
export interface ReviewRule { id: string; kind: LogType; label: string; pattern: string; mode: 'extract' | 'ignore'; required: boolean; reason: string }
export interface ReviewCandidate { id: string; name: string; version: number; launchKey: string; rules: ReviewRule[]; source: 'mock' }
export interface SampleLine { kind: LogType; file: string; line: number; text: string; failed: boolean; ruleIds: string[]; highlight?: { ruleId: string; start: number; end: number } }
export interface RuleResult { id: string; matched: number; sampled: number; status: 'pass' | 'review' | 'ignored' }
export interface ReviewReport { candidateKey: string; source: 'mock'; canProceed: boolean; counts: Record<LogType, { sampled: number; parsed: number }>; rules: RuleResult[]; warnings: string[]; occurrenceCount: number; responseCount: number }
export interface ReviewApproval { source: 'mock'; launchKey: string; candidateKey: string; profile: ProfileOption }
export interface ReviewAdapter {
  readonly source: 'mock'
  propose(launch: ReviewLaunch, version: number, feedback: string, signal: AbortSignal): Promise<ReviewCandidate>
  validate(candidate: ReviewCandidate, signal: AbortSignal): Promise<ReviewReport>
  approve(candidate: ReviewCandidate, report: ReviewReport, warningsAccepted: boolean, signal: AbortSignal): Promise<ReviewApproval>
}
export const launchKey = (launch: ReviewLaunch): string => JSON.stringify(launch)
export const candidateKey = (candidate: ReviewCandidate): string => JSON.stringify(candidate)
