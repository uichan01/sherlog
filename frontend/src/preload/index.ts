import { contextBridge, ipcRenderer } from 'electron'
import { AI_CONNECTION_READ, AI_CONNECTION_SAVE, AI_CONNECTION_DELETE, AI_CONNECTION_TEST } from '../shared/ai-connection'
import { SELECT_FOLDER_CHANNEL, SELECT_ALARM_FILE_CHANNEL, type DesktopApi } from '../shared/desktop'
import { operationIds } from '../shared/api-types'
import { BACKEND_STATUS_CHANNEL, BACKEND_RESTART_CHANNEL, CANCEL_PROPOSAL_CHANNEL, operationChannel, type BackendApi } from '../shared/backend'
import { EXPORT_TIMELINE_CHANNEL, CANCEL_EXPORT_CHANNEL } from '../shared/timeline-export'

const desktop: DesktopApi = {
  aiConnection: Object.freeze({read:()=>ipcRenderer.invoke(AI_CONNECTION_READ),save:input=>ipcRenderer.invoke(AI_CONNECTION_SAVE,input),remove:()=>ipcRenderer.invoke(AI_CONNECTION_DELETE),test:input=>ipcRenderer.invoke(AI_CONNECTION_TEST,input)}),
  backend: Object.freeze({
    ...Object.fromEntries(operationIds.map(operation => [operation, (input: unknown) => ipcRenderer.invoke(operationChannel(operation), input)])),
    getConnectionStatus: () => ipcRenderer.invoke(BACKEND_STATUS_CHANNEL),
    restart: () => ipcRenderer.invoke(BACKEND_RESTART_CHANNEL),
    cancelProfileProposal: (progressId: string) => ipcRenderer.invoke(CANCEL_PROPOSAL_CHANNEL, progressId)
  }) as BackendApi,
  selectFolder: () => ipcRenderer.invoke(SELECT_FOLDER_CHANNEL),
  selectAlarmFile: () => ipcRenderer.invoke(SELECT_ALARM_FILE_CHANNEL),
  exportTimeline: input => ipcRenderer.invoke(EXPORT_TIMELINE_CHANNEL,input),
  cancelTimelineExport: () => ipcRenderer.invoke(CANCEL_EXPORT_CHANNEL)
}
contextBridge.exposeInMainWorld('sherlog', desktop)
