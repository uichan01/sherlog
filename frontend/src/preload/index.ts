import { contextBridge, ipcRenderer } from 'electron'
import { SELECT_FOLDER_CHANNEL, SELECT_ALARM_FILE_CHANNEL, type DesktopApi } from '../shared/desktop'

const desktop: DesktopApi = {
  selectFolder: () => ipcRenderer.invoke(SELECT_FOLDER_CHANNEL),
  selectAlarmFile: () => ipcRenderer.invoke(SELECT_ALARM_FILE_CHANNEL)
}
contextBridge.exposeInMainWorld('sherlog', desktop)
