import type { ReadingSelection } from '../parsing-profile/types.ts'

export type ProcessType = 'PROC' | 'POST'
export interface RecipeScope { recipe: string; processType: ProcessType; executionCount: number }
export interface BaselineOption {
  id: string; name: string; version: number; moduleId: string
  profileId: string; recipe: string; processType: ProcessType
  trainingCount: number; excludedCount: number
}
// FE 목업 계약. 서버 BaselineSummary/JobCreate DTO와 구분한다.
export interface BaselineCatalog {
  source: 'mock'; readingKey: string; recipes: RecipeScope[]; baselines: BaselineOption[]
}
export interface BaselineAdapter {
  readonly source: 'mock'
  load(reading: ReadingSelection, signal: AbortSignal): Promise<BaselineCatalog>
}
export interface ComparisonSelection {
  version: 1; reading: ReadingSelection; dataSource: 'mock'
  choices: { recipe: string; processType: ProcessType; baseline: { id: string; name: string; version: number } | null }[]
  explicitErrorsOnly: boolean
}
export const scopeKey = (row: Pick<RecipeScope, 'recipe' | 'processType'>): string => JSON.stringify([row.recipe, row.processType])
export const readingKey = (reading: ReadingSelection): string => JSON.stringify(reading)
