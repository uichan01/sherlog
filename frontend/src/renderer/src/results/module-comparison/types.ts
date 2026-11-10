export interface ComparisonSeed {
  runId: string; executionId: string; module: string; date: string; recipe: string
  process: 'PROC' | 'POST'; profileId: string; profileVersion: number
}
export interface StepSample { key: string; occurrence: number; label: string; unit: string; value: number | null }
export interface ComparisonRun { id: string; pairing: 'paired' | 'range_cut'; endStatus: 'normal' | 'aborted' | null; steps: StepSample[] }
export interface ComparisonGroup {
  id: string; jobKey: string; module: string; date: string; recipe: string; process: 'PROC' | 'POST'
  profileId: string; profileVersion: number; access: 'available' | 'denied'; runs: ComparisonRun[]
}
export interface ComparisonCatalog { source: 'mock'; seedKey: string; groups: ComparisonGroup[] }
export interface ComparisonAdapter { load(seed: ComparisonSeed, signal: AbortSignal): Promise<ComparisonCatalog> }
export interface ComparisonCell {
  groupId: string; mean: number | null; stddev: number | null; count: number; missing: number; excluded: number
  reason: string; warning: string; deltaSeconds: number | null; deltaPercent: number | null; deltaReason: string
  tone: 'none' | 'orange' | 'red'
}
export interface ComparisonRow { id: string; key: string; occurrence: number; label: string; unit: string; reference: number | null; cells: ComparisonCell[] }
export const seedKey = (seed: ComparisonSeed) => JSON.stringify(seed)
export const groupScopeKey = (group: ComparisonGroup) => JSON.stringify([group.jobKey, group.recipe, group.process])
