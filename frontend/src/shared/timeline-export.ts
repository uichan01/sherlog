import type { BackendOperations } from './api-types.ts'

export type TimelineExportInput = BackendOperations['getTimelineOverview']['input']
export type TimelineExportResult = {status:'saved';path:string;bytes:number} | {status:'cancelled'} | {status:'error';code:string}
export const EXPORT_TIMELINE_CHANNEL='sherlog:export-timeline'
export const CANCEL_EXPORT_CHANNEL='sherlog:cancel-timeline-export'
