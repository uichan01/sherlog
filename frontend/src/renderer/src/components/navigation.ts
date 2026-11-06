export type ResultSection = 'results' | 'anomaly' | 'comparison' | 'patch' | 'heatmap'
export type SettingsDestination = 'home' | 'analysis' | ResultSection
export type ResultNavigationRequest = { section: ResultSection; sequence: number; processExecutionId?: string }
export type ResultLinks = {
  onResults?: () => void
  onAnomaly?: () => void
  onComparison?: () => void
  onPatch?: () => void
  onHeatmap?: () => void
  actual?: boolean
}
