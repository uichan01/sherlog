export const SELECT_FOLDER_CHANNEL = 'sherlog:select-folder'

export type FolderSelection =
  | { status: 'selected'; path: string }
  | { status: 'cancelled' }
  | { status: 'error'; message: string }

export interface DesktopApi {
  selectFolder: () => Promise<FolderSelection>
}
