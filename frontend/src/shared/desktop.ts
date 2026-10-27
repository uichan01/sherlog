import type { BackendApi } from './backend'

export const SELECT_FOLDER_CHANNEL = 'sherlog:select-folder'
export const SELECT_ALARM_FILE_CHANNEL = 'sherlog:select-alarm-file'

export type FolderSelection =
  | { status: 'selected'; path: string }
  | { status: 'cancelled' }
  | { status: 'error'; message: string }

export interface DesktopApi {
  backend: BackendApi
  selectFolder: () => Promise<FolderSelection>
  selectAlarmFile: () => Promise<FolderSelection>
}
