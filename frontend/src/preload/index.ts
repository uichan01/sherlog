import { contextBridge, ipcRenderer } from 'electron'
import { SELECT_FOLDER_CHANNEL, type DesktopApi } from '../shared/desktop'

const desktop: DesktopApi = {
  selectFolder: () => ipcRenderer.invoke(SELECT_FOLDER_CHANNEL)
}
contextBridge.exposeInMainWorld('sherlog', desktop)
