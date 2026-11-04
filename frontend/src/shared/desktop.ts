import type { AiConnectionApi } from './ai-connection'
import type { BackendApi } from './backend'
import type { TimelineExportInput, TimelineExportResult } from './timeline-export.ts'

export const SELECT_FOLDER_CHANNEL = 'sherlog:select-folder'
export const SELECT_ALARM_FILE_CHANNEL = 'sherlog:select-alarm-file'

export type FolderSelection =
  | { status: 'selected'; path: string }
  | { status: 'cancelled' }
  | { status: 'error'; message: string }

export interface DesktopApi {
  aiConnection?: AiConnectionApi
  backend: BackendApi
  selectFolder: () => Promise<FolderSelection>
  selectAlarmFile: () => Promise<FolderSelection>
  exportTimeline: (input:TimelineExportInput) => Promise<TimelineExportResult>
  cancelTimelineExport: () => Promise<void>
}
