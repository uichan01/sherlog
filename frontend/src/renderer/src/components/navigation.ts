export type ResultSection = 'results' | 'anomaly' | 'comparison' | 'heatmap'
export type SettingsDestination = 'home' | 'analysis' | ResultSection
export type ResultNavigationRequest = { section: ResultSection; sequence: number }
export type ResultLinks = {
  onResults?: () => void
  onAnomaly?: () => void
  onComparison?: () => void
  onHeatmap?: () => void
  actual?: boolean
}
