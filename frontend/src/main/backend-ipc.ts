import type { BrowserWindow, IpcMain, IpcMainInvokeEvent } from 'electron'
import { operationIds } from '../shared/api-types.ts'
import { BACKEND_STATUS_CHANNEL, BACKEND_RESTART_CHANNEL, CANCEL_PROPOSAL_CHANNEL, operationChannel } from '../shared/backend.ts'
import { BackendController, localError } from './backend-controller.ts'

export function trustedFrame(event: IpcMainInvokeEvent, win: BrowserWindow | null, rendererUrl: string): boolean {
  return Boolean(win && !win.isDestroyed() && event.sender === win.webContents &&
    event.senderFrame === win.webContents.mainFrame && event.senderFrame?.url === new URL(rendererUrl).href)
}

export function registerBackendIpc(ipc: Pick<IpcMain, 'handle'>, backend: BackendController,
                                   authorized: (event: IpcMainInvokeEvent) => boolean, blocked:()=>boolean=()=>false): void {
  ipc.handle(BACKEND_STATUS_CHANNEL, (event, ...args) => authorized(event) && !args.length ? backend.getStatus() : { state: 'failed', code: 'CALLER_NOT_ALLOWED' })
  ipc.handle(BACKEND_RESTART_CHANNEL, (event, ...args) => authorized(event) && !args.length ? blocked() ? {state:'failed',code:'AI_CONFIGURATION_BUSY'} : backend.restart() : { state: 'failed', code: 'CALLER_NOT_ALLOWED' })
  ipc.handle(CANCEL_PROPOSAL_CHANNEL, (event, ...args) => {
    if (authorized(event) && args.length === 1 && typeof args[0] === 'string' && /^[0-9a-f-]{36}$/i.test(args[0])) backend.cancelProposal(args[0])
  })
  for (const operation of operationIds) ipc.handle(operationChannel(operation), (event, ...args) => {
    if (!authorized(event)) return localError('CALLER_NOT_ALLOWED', 403)
    if (blocked()) return localError('AI_CONFIGURATION_BUSY')
    if (args.length !== 1) return localError('VALIDATION_ERROR', 422)
    return backend.invoke(operation, args[0])
  })
}
