import type { ComparisonSelection } from '../baseline-selection/types.ts'

export interface AnalysisPreviewRequest { version: 1; selection: ComparisonSelection; rememberDefaults: boolean; source: 'mock'; aiRequested: false }
export interface AnalysisPreviewReceipt { kind: 'mock-request-preview'; source: 'mock'; requestKey: string; request: AnalysisPreviewRequest }
export interface ConfirmationAdapter {
  readonly source: 'mock'
  previewStart(request: AnalysisPreviewRequest, signal: AbortSignal): Promise<AnalysisPreviewReceipt>
}
export const confirmationKey = (selection: ComparisonSelection): string => JSON.stringify(selection)
export const requestKey = (request: AnalysisPreviewRequest): string => JSON.stringify(request)
