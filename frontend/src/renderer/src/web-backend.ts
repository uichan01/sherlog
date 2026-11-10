// 미리보기 API 연결판(S15P31B107-189): 브라우저에서 preload와 같은 모양의 window.sherlog를 만든다.
// 요청은 같은 사이트의 /api로 보내고, 서버 Caddy가 세션 토큰·Host·Origin을 맞춰 BE 컨테이너로 넘긴다.
// 목업 빌드에서는 VITE_SHERLOG_API가 없어 아무것도 하지 않는다. main.tsx에서 App보다 먼저 import해야 platform.isDesktop이 맞다.
import { operationIds } from '../../shared/api-types'
import type { BackendApi, BackendResult, ConnectionStatus } from '../../shared/backend'
import type { DesktopApi, FolderSelection } from '../../shared/desktop'
import { prepareOperation, validResponse, OperationInputError, type InputIssue } from '../../main/backend-protocol'

function localError(code: string, status = 0, details: InputIssue[] = []): BackendResult<never> {
  return { ok: false, status, error: { code, message: '백엔드 연결 상태와 요청 확인 필요',
    retryable: code !== 'VALIDATION_ERROR', request_id: crypto.randomUUID(), details } }
}

const proposals = new Map<string, AbortController>()
async function invoke(operationId: string, input: unknown): Promise<BackendResult<unknown>> {
  let prepared: ReturnType<typeof prepareOperation>
  try { prepared = prepareOperation(operationId, input) } catch (error) { return localError('VALIDATION_ERROR', 422, error instanceof OperationInputError ? error.details : []) }
  const timeout = operationId === 'proposeProfile' ? 930_000 : operationId === 'createAnalysis' ? 130_000 : operationId === 'validateProfile' ? (JSON.parse(prepared.body || '{}').full ? 650_000 : 70_000) : 10_000
  // -528: a running AI proposal can be stopped by its progress_id (closing the request makes the backend save nothing)
  const progressId = operationId === 'proposeProfile' ? (input as { body?: { progress_id?: unknown } })?.body?.progress_id : undefined
  const cancel = typeof progressId === 'string' && progressId ? new AbortController() : null
  if (cancel) proposals.set(progressId as string, cancel)
  let response: Response
  try {
    response = await fetch(prepared.path, { method: prepared.method, body: prepared.body, signal: cancel ? AbortSignal.any([AbortSignal.timeout(timeout), cancel.signal]) : AbortSignal.timeout(timeout),
      headers: { ...(prepared.body === undefined ? {} : { 'Content-Type': 'application/json' }), ...(prepared.ifMatch === undefined ? {} : { 'If-Match': prepared.ifMatch }) } })
  } catch (error) { return localError(cancel?.signal.aborted ? 'REQUEST_CANCELLED' : error instanceof DOMException && error.name === 'TimeoutError' ? 'BACKEND_REQUEST_TIMEOUT' : 'BACKEND_REQUEST_FAILED') }
  finally { if (cancel) proposals.delete(progressId as string) }
  try {
    const text = await response.text()
    const etag = response.headers.get('etag')
    if (response.status === 204 && prepared.responses['204'] && !prepared.responses['204'].content && !text) return { ok: true, status: 204, data: null, etag }
    const body = JSON.parse(text)
    const schema = prepared.responses[String(response.status)]?.content?.['application/json']?.schema
    if (!schema || !validResponse(schema, body)) throw new Error()
    return response.ok ? { ok: true, status: response.status, data: body, etag } : { ok: false, status: response.status, error: body.error }
  } catch { return localError('BACKEND_PROTOCOL_ERROR') }
}

async function connectionStatus(): Promise<ConnectionStatus> {
  const health = await invoke('getHealth', {})
  return health.ok ? { state: 'ready', code: null } : { state: 'failed', code: 'BACKEND_HEALTH_FAILED' }
}

// 브라우저는 PC 경로를 알려 주지 않고 서버도 PC 디스크를 못 읽으므로, 서버 컨테이너 안 경로를 직접 받는다.
function askPath(message: string, example: string): Promise<FolderSelection> {
  const path = window.prompt(message, example)?.trim()
  return Promise.resolve(path ? { status: 'selected', path } : { status: 'cancelled' })
}

if (import.meta.env.VITE_SHERLOG_API === '1') {
  const desktop: DesktopApi = {
    backend: Object.freeze({
      ...Object.fromEntries(operationIds.map(operation => [operation, (input: unknown) => invoke(operation, input)])),
      getConnectionStatus: connectionStatus,
      restart: connectionStatus,
      cancelProfileProposal: async (progressId: string) => { proposals.get(progressId)?.abort() }
    }) as BackendApi,
    selectFolder: () => askPath('서버의 로그 폴더 경로 (합성 로그: /data/logs/YYYYMMDD/PMn)', '/data/logs/20261006/PM1'),
    selectAlarmFile: () => askPath('서버의 알람 파일 경로', '/data/logs/Module1_alarm/20261006.log'),
    exportTimeline: async () => ({ status: 'error', code: 'DESKTOP_ONLY' }),
    cancelTimelineExport: async () => {}
  }
  window.sherlog = desktop
}
