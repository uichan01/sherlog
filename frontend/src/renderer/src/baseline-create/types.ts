import type { BaselineOption, ProcessType } from '../baseline-selection/types.ts'
import type { ReadingSelection } from '../parsing-profile/types.ts'

export interface CreationScope { id: string; reading: ReadingSelection; recipe: string; processType: ProcessType }
export interface TrainingRun { id: string; moduleId: string; profileId: string; recipe: string; processType: ProcessType; start: string; duration: number; status: 'completed' | 'aborted' | 'error'; values: Record<string, number | null> }
export interface TrainingItem { id: string; label: string; unit: string; category: 'duration' | 'parameter' }
export interface TrainingData { source: 'mock'; scopeKey: string; runs: TrainingRun[]; items: TrainingItem[] }
export interface RangeInput { mode: 'auto' | 'percent' | 'manual'; automatic: 'minmax' | 'sigma'; percent: string; lower: string; upper: string }
export interface RangePreview { item: TrainingItem; count: number; mean: number | null; sigma: number | null; automatic: [number, number] | null; applied: [number, number] | null; adjusted: boolean; error: string }
export interface BaselineDraft { name: string; runIds: string[]; ranges: Record<string, RangeInput> }
export interface CreatedBaseline { source: 'mock'; scopeKey: string; draftKey: string; baseline: BaselineOption; draft: BaselineDraft; preview: RangePreview[] }
export interface CreationAdapter {
  readonly source: 'mock'
  load(scope: CreationScope, signal: AbortSignal): Promise<TrainingData>
  save(scope: CreationScope, data: TrainingData, draft: BaselineDraft, signal: AbortSignal): Promise<CreatedBaseline>
}
export const creationKey = (scope: CreationScope): string => JSON.stringify(scope)
export const draftKey = (draft: BaselineDraft): string => JSON.stringify(draft)
export const defaultRange = (): RangeInput => ({ mode: 'auto', automatic: 'minmax', percent: '5', lower: '', upper: '' })
