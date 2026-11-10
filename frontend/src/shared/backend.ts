import type { ApiErrorResponse, BackendOperations } from './api-types'

export type ConnectionStatus = {
  state: 'stopped' | 'starting' | 'ready' | 'stopping' | 'failed'
  code: string | null
}
export type BackendResult<T> =
  | { ok: true; status: number; data: T; etag: string | null }
  | { ok: false; status: number; error: ApiErrorResponse['error'] }

export type OperationApi = {
  [K in keyof BackendOperations]: (input: BackendOperations[K]['input']) => Promise<BackendResult<BackendOperations[K]['output']>>
}
export type BackendApi = OperationApi & {
  getConnectionStatus: () => Promise<ConnectionStatus>
  restart: () => Promise<ConnectionStatus>
  /** -528: stop a running proposeProfile by its progress_id (the backend then saves nothing). Absent where it cannot be done. */
  cancelProfileProposal?: (progressId: string) => Promise<void>
}

export const BACKEND_STATUS_CHANNEL = 'sherlog:backend-status'
export const BACKEND_RESTART_CHANNEL = 'sherlog:backend-restart'
export const CANCEL_PROPOSAL_CHANNEL = 'sherlog:backend-cancel-proposal'
export const operationChannel = (operation: string): string => 'sherlog:backend:' + operation
