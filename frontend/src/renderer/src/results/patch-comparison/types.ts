export type PatchEventKind = 'added' | 'removed' | 'reordered'
export type PatchEvidence = { file: string; timestamp: string; line: number; executionId: string }
export type PatchEventChange = {
  id: string
  kind: PatchEventKind
  label: string
  before: number | string
  after: number | string
  firstObserved: string
  evidence: PatchEvidence[]
}
export type PatchFrequency = { label: string; before: number; after: number }
export type PatchDuration = { step: string; before: number; after: number }
export type PatchSeries = { label: string; unit: string; min: number; max: number; before: number[][]; after: number[][] }
export type PatchTarget = { id: string; date: string; time: string; runs: number; versionLabel: string }
export type PatchComparisonDataset = {
  source: 'mock'
  module: string
  recipe: string
  before: PatchTarget
  after: PatchTarget
  errorRate: { before: number; after: number }
  events: PatchEventChange[]
  frequencies: PatchFrequency[]
  durations: PatchDuration[]
  parameters: Record<string, PatchSeries>
}
