import { contextBridge, ipcRenderer } from 'electron'
import { SELECT_FOLDER_CHANNEL, SELECT_ALARM_FILE_CHANNEL, type DesktopApi } from '../shared/desktop'
import { operationIds } from '../shared/api-types'
import { BACKEND_STATUS_CHANNEL, BACKEND_RESTART_CHANNEL, operationChannel, type BackendApi } from '../shared/backend'

const desktop: DesktopApi = {
  backend: Object.freeze({
    ...Object.fromEntries(operationIds.map(operation => [operation, (input: unknown) => ipcRenderer.invoke(operationChannel(operation), input)])),
    getConnectionStatus: () => ipcRenderer.invoke(BACKEND_STATUS_CHANNEL),
    restart: () => ipcRenderer.invoke(BACKEND_RESTART_CHANNEL)
  }) as BackendApi,
  selectFolder: () => ipcRenderer.invoke(SELECT_FOLDER_CHANNEL),
  selectAlarmFile: () => ipcRenderer.invoke(SELECT_ALARM_FILE_CHANNEL)
}
contextBridge.exposeInMainWorld('sherlog', desktop)
