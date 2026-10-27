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
}

export const BACKEND_STATUS_CHANNEL = 'sherlog:backend-status'
export const BACKEND_RESTART_CHANNEL = 'sherlog:backend-restart'
export const operationChannel = (operation: string): string => 'sherlog:backend:' + operation
