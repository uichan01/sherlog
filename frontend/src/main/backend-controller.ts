import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process'
import { randomBytes, randomUUID } from 'node:crypto'
import { request, type ClientRequest } from 'node:http'
import type { BackendResult, ConnectionStatus } from '../shared/backend.ts'
import { prepareOperation, validResponse, OperationInputError, type InputIssue } from './backend-protocol.ts'
import { saveTimelineCsv } from './timeline-export.ts'
import type { TimelineExportResult } from '../shared/timeline-export.ts'
import type { AiConnection } from './ai-connection.ts'
import { code, debugLog, errorFields } from './debug-log.ts'

type Options = { command: string; args: string[]; cwd: string; resultDirectory: string; startupMs?: number; shutdownMs?: number
  aiConnection?: () => AiConnection | null }
type Run = { child: ChildProcessWithoutNullStreams; token: string; port: number | null; stopping: boolean;
  closed: boolean; exit: Promise<void>; requests: Set<ClientRequest>; abortStartup: () => void }

export function localError(code: string, status = 0, details: InputIssue[] = []): BackendResult<never> {
  return { ok: false, status, error: { code, message: '백엔드 연결 상태와 요청 확인 필요',
    retryable: code !== 'VALIDATION_ERROR', request_id: randomUUID(), details } }
}

function proposalProgressId(input: unknown): string | null {
  const id = (input as { body?: { progress_id?: unknown } } | null)?.body?.progress_id
  return typeof id === 'string' && id ? id : null
}

/** Failures and state-changing calls only: polling reads (GET) that succeed would flood the file. BACKEND_NOT_READY
 * is left out too: screens keep polling while the backend is down, and backend_start_failed/backend_exit already say why. */
function traced(operationId: string, method: string | null, result: BackendResult<unknown>, started: number): BackendResult<unknown> {
  if (result.ok ? method !== 'GET' : result.error?.code !== 'BACKEND_NOT_READY') {
    // The backend's request_id (32 hex, also in its exception line); local errors carry a throwaway UUID.
    const id = result.ok ? null : result.error?.request_id
    debugLog('request', { op: code(operationId), method, status: result.status, ok: result.ok, code: result.ok ? null : code(result.error?.code),
      request_id: typeof id === 'string' && /^[0-9a-f]{32}$/.test(id) ? id : null, ms: Date.now() - started })
  }
  return result
}

async function within(exit: Promise<void>, milliseconds: number): Promise<boolean> {
  let timer: ReturnType<typeof setTimeout> | undefined
  try { return await Promise.race([exit.then(() => true), new Promise<boolean>(resolve => { timer = setTimeout(() => resolve(false), milliseconds) })]) }
  finally { clearTimeout(timer) }
}

export class BackendController {
  private options: Options
  private run: Run | null = null
  private status: ConnectionStatus = { state: 'stopped', code: null }
  private starting: Promise<ConnectionStatus> | null = null
  private stopping: Promise<ConnectionStatus> | null = null
  // -528: running AI profile proposals by progress_id; closing the request makes the backend stop and save nothing
  private proposals = new Map<string, () => void>()

  constructor(options: Options) { this.options = options }
  getStatus(): ConnectionStatus { return { ...this.status } }
  hasPendingRequests(): boolean { return Boolean(this.run?.requests.size) }
  getProcessId(): number | undefined { return this.run?.child.pid }

  start(): Promise<ConnectionStatus> {
    if (this.starting) return this.starting
    if (this.run || this.stopping) return Promise.resolve(this.getStatus())
    this.status = { state: 'starting', code: null }
    const token = randomBytes(32).toString('base64url')
    const child = spawn(this.options.command, this.options.args, { cwd: this.options.cwd,
      stdio: ['pipe', 'pipe', 'pipe'], shell: false, windowsHide: true, detached: process.platform !== 'win32' })
    let exited!: () => void
    const run: Run = { child, token, port: null, stopping: false, closed: false,
      exit: new Promise(resolve => { exited = resolve }), requests: new Set(), abortStartup: () => {} }
    this.run = run
    const startedAt = Date.now()
    child.stderr.on('data', () => {}) // Drain diagnostics; never copy raw child output to renderer/logs.
    child.stdin.on('error', () => {})
    child.once('close', (exitCode, signal) => {
      debugLog('backend_exit', { code: exitCode, signal, stopping: run.stopping, ms: Date.now() - startedAt })
      run.closed = true
      exited()
      run.abortStartup()
      for (const pending of run.requests) pending.destroy()
      this.killGroup(run)
      if (this.run === run) {
        this.run = null
        if (run.stopping) this.status = { state: 'stopped', code: null }
        else if (this.status.state !== 'failed') this.status = { state: 'failed', code: 'BACKEND_EXITED' }
      }
    })
    const started = new Promise<ConnectionStatus>(resolve => {
      let settled = false
      let readySeen = false
      let buffer = ''
      let timer: ReturnType<typeof setTimeout>
      const finish = (code: string | null) => {
        if (settled) return
        settled = true
        clearTimeout(timer)
        debugLog(code ? 'backend_start_failed' : 'backend_ready', { code, stopping: run.stopping, ms: Date.now() - startedAt })
        if (code && !run.stopping && this.run === run) {
          this.status = { state: 'failed', code }
          this.force(run)
        }
        resolve(this.getStatus())
      }
      run.abortStartup = () => finish(run.stopping ? null : 'BACKEND_EXITED')
      child.once('error', error => { debugLog('backend_spawn_error', errorFields(error)); finish('BACKEND_START_FAILED') })
      timer = setTimeout(() => finish('BACKEND_START_TIMEOUT'), this.options.startupMs ?? 20_000)
      child.stdout.setEncoding('utf8')
      child.stdout.on('data', (chunk: string) => {
        buffer += chunk
        if (Buffer.byteLength(buffer) > 4096) { finish('BACKEND_PROTOCOL_ERROR'); this.force(run); return }
        const newline = buffer.indexOf('\n')
        if (newline < 0) return
        const line = buffer.slice(0, newline)
        buffer = buffer.slice(newline + 1)
        try {
          const frame = JSON.parse(line)
          if (readySeen || buffer.length || Object.keys(frame).sort().join(',') !== 'port,type' ||
              frame.type !== 'ready' || !Number.isInteger(frame.port) || frame.port < 1 || frame.port > 65535) throw new Error()
          readySeen = true
          run.port = frame.port
          void this.transport(run, 'getHealth', {}).then(result => {
            if (!settled && !run.stopping && this.run === run && result.ok && result.status === 200) {
              this.status = { state: 'ready', code: null }
              finish(null)
            } else if (!settled) finish('BACKEND_HEALTH_FAILED')
          })
        } catch { finish('BACKEND_PROTOCOL_ERROR'); this.force(run) }
      })
      const ai = this.options.aiConnection?.() ?? null // Read per start so a restart picks up a new value.
      const bootstrap = JSON.stringify({ session: token, result_directory: this.options.resultDirectory, ...(ai ? { ai } : {}) }) + '\n'
      if (Buffer.byteLength(bootstrap) > 4096) finish('BACKEND_START_FAILED')
      else child.stdin.write(bootstrap)
    })
    this.starting = started.finally(() => { this.starting = null })
    return this.starting
  }

  private killGroup(run: Run): void {
    // A Windows backend owns a KILL_ON_JOB_CLOSE job; POSIX owns a detached group.
    if (process.platform !== 'win32' && run.child.pid) {
      try { process.kill(-run.child.pid, 'SIGKILL') } catch { /* Already gone. */ }
    }
  }
  private force(run: Run): void {
    this.killGroup(run)
    if (!run.closed) run.child.kill('SIGKILL')
  }

  stop(): Promise<ConnectionStatus> {
    if (this.stopping) return this.stopping
    const run = this.run
    if (!run) { this.status = { state: 'stopped', code: null }; return Promise.resolve(this.getStatus()) }
    run.stopping = true
    this.status = { state: 'stopping', code: null }
    run.abortStartup()
    for (const pending of run.requests) pending.destroy()
    run.child.stdin.end(JSON.stringify({ type: 'shutdown' }) + '\n')
    this.stopping = (async () => {
      if (!await within(run.exit, this.options.shutdownMs ?? 10_000)) {
        this.force(run)
        if (!await within(run.exit, 500)) this.status = { state: 'failed', code: 'BACKEND_STOP_FAILED' }
      }
      return this.getStatus()
    })().finally(() => { this.stopping = null })
    return this.stopping
  }

  async restart(): Promise<ConnectionStatus> {
    await this.stop()
    return this.start()
  }

  async invoke(operationId: string, input: unknown): Promise<BackendResult<unknown>> {
    if (this.status.state !== 'ready' || !this.run) return traced(operationId, null, localError('BACKEND_NOT_READY'), Date.now())
    return this.transport(this.run, operationId, input)
  }

  cancelProposal(progressId: string): boolean {
    const cancel = this.proposals.get(progressId)
    cancel?.()
    return Boolean(cancel)
  }

  async exportTimeline(input:unknown,destination:string,signal:AbortSignal):Promise<TimelineExportResult>{
    const run=this.run
    if(this.status.state!=='ready'||!run?.port||run.stopping||run.closed)return {status:'error',code:'BACKEND_NOT_READY'}
    return saveTimelineCsv({port:run.port,token:run.token,input,destination,signal,requests:run.requests})
  }

  private transport(run: Run, operationId: string, input: unknown): Promise<BackendResult<unknown>> {
    const started = Date.now()
    let prepared: ReturnType<typeof prepareOperation>
    try { prepared = prepareOperation(operationId, input) } catch (error) { return Promise.resolve(traced(operationId, null, localError('VALIDATION_ERROR', 422, error instanceof OperationInputError ? error.details : []), started)) }
    if (!run.port || run.stopping || run.closed) return Promise.resolve(traced(operationId, prepared.method, localError('BACKEND_NOT_READY'), started))
    return new Promise(resolve => {
      let done = false
      let timer: ReturnType<typeof setTimeout>
      const progressId = operationId === 'proposeProfile' ? proposalProgressId(input) : null
      const finish = (result: BackendResult<unknown>) => {
        if (done) return
        done = true
        clearTimeout(timer)
        run.requests.delete(req)
        if (progressId) this.proposals.delete(progressId)
        resolve(traced(operationId, prepared.method, result, started))
      }
      const req = request({ hostname: '127.0.0.1', port: run.port, path: prepared.path, method: prepared.method,
        agent: false, headers: { 'X-Sherlog-Session': run.token, ...(prepared.body === undefined ? {} : { 'Content-Type': 'application/json' }),
          ...(prepared.ifMatch === undefined ? {} : { 'If-Match': prepared.ifMatch }) } }, response => {
        const chunks: Buffer[] = []
        let size = 0
        response.on('data', (chunk: Buffer) => {
          size += chunk.length
          if (size > 8 * 1024 * 1024) { req.destroy(); finish(localError('BACKEND_RESPONSE_TOO_LARGE')); return }
          chunks.push(chunk)
        })
        response.on('error', () => finish(localError('BACKEND_REQUEST_FAILED')))
        response.on('end', () => {
          const status = response.statusCode || 0
          try {
            const bytes = Buffer.concat(chunks)
            if (status === 204 && prepared.responses['204'] && !prepared.responses['204'].content && bytes.length === 0) {
              finish({ ok: true, status, data: null, etag: response.headers.etag || null })
              return
            }
            const body = JSON.parse(bytes.toString('utf8'))
            const schema = prepared.responses[String(status)]?.content?.['application/json']?.schema
            if (!schema || !validResponse(schema, body)) throw new Error()
            if (status >= 200 && status < 300) finish({ ok: true, status, data: body, etag: response.headers.etag || null })
            else finish({ ok: false, status, error: body.error })
          } catch { finish(localError('BACKEND_PROTOCOL_ERROR')) }
        })
      })
      run.requests.add(req)
      if (progressId) this.proposals.set(progressId, () => { req.destroy(); finish(localError('REQUEST_CANCELLED')) })
      req.on('error', () => finish(localError('BACKEND_REQUEST_FAILED')))
      timer = setTimeout(() => { req.destroy(); finish(localError('BACKEND_REQUEST_TIMEOUT')) },
        operationId === 'proposeProfile' ? 930_000 : operationId === 'createAnalysis' ? 130_000 : operationId === 'validateProfile' ? (JSON.parse(prepared.body || '{}').full ? 650_000 : 70_000)
          : operationId === 'discoverModules' ? 35_000 : 10_000) // -563: backend discovery limit is 30 s on slow shares
      req.end(prepared.body)
    })
  }
}
