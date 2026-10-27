import { selectionProblem } from '../analysis-confirmation/model.ts'
import { requestKey, type AnalysisPreviewReceipt } from '../analysis-confirmation/types.ts'
import { STAGES, type ProgressAdapter, type ProgressSnapshot, type ResultHandoff, type Scenario } from './types.ts'

export function validSnapshot(value: ProgressSnapshot, key: string, previous: ProgressSnapshot | null): boolean {
  try {
    if (value.source !== 'mock' || !value.runId.startsWith('mock-') || value.requestKey !== key || !Number.isSafeInteger(value.revision) || value.revision < 0 || !Number.isFinite(value.percent) || value.percent < 0 || value.percent > 100 || !Number.isFinite(value.elapsedMs) || value.elapsedMs < 0) return false
    if (!['running', 'completed', 'partial', 'failed', 'cancelled'].includes(value.status) || value.resultAvailable !== ['completed', 'partial'].includes(value.status)) return false
    if (value.stages.length !== 5 || value.stages.some((s, i) => s.id !== STAGES[i] || !['pending', 'running', 'completed', 'skipped', 'failed'].includes(s.status) || !Number.isFinite(s.elapsedMs) || s.elapsedMs < 0)) return false
    if (value.status === 'completed' && (value.percent !== 100 || value.stages.some(s => !['completed', 'skipped'].includes(s.status)))) return false
    if (value.status !== 'running' && value.stages.some(s => s.status === 'running')) return false
    if (['partial', 'failed'].includes(value.status)) {
      if (!value.failure || !STAGES.includes(value.failure.stage) || !value.failure.file.trim() || !value.failure.message.trim() || !value.stages.some(s => s.id === value.failure!.stage && s.status === 'failed')) return false
    } else if (value.failure !== null || value.stages.some(s => s.status === 'failed')) return false
    if (previous && (value.runId !== previous.runId || value.revision <= previous.revision || value.percent < previous.percent || value.elapsedMs < previous.elapsedMs)) return false
    return true
  } catch { return false }
}
interface State { snapshot: ProgressSnapshot | null; starting: boolean; cancelling: boolean; error: string; scenario: Scenario; handoff: ResultHandoff | null }
export class ProgressModel {
  private state: State = { snapshot: null, starting: false, cancelling: false, error: '', scenario: 'success', handoff: null }
  private listeners = new Set<() => void>()
  private serial = 0
  private controller?: AbortController
  private timer?: ReturnType<typeof setTimeout>
  private reading = false
  private receipt: AnalysisPreviewReceipt
  private adapter: ProgressAdapter
  private pollMs: number
  constructor(adapter: ProgressAdapter, receipt: AnalysisPreviewReceipt, pollMs = 500, initial?: ProgressSnapshot) {
    this.adapter = adapter; this.pollMs = pollMs; this.receipt = structuredClone(receipt)
    if (initial && initial.status !== 'running' && validSnapshot(initial, receipt.requestKey, null)) this.state = { ...this.state, snapshot: structuredClone(initial) }
  }
  snapshot = () => this.state
  subscribe = (listener: () => void) => { this.listeners.add(listener); return () => { this.listeners.delete(listener) } }
  private patch(change: Partial<State>) { this.state = { ...this.state, ...change }; this.listeners.forEach(listener => listener()) }
  active() { return this.state.starting || this.state.cancelling || this.state.snapshot?.status === 'running' }
  setScenario(scenario: Scenario) { if (!this.active() && ['success', 'partial', 'failure'].includes(scenario)) this.patch({ scenario }) }
  private schedule() { clearTimeout(this.timer); if (this.state.snapshot?.status === 'running') this.timer = setTimeout(() => void this.refresh(), this.pollMs) }
  async start() {
    if (this.active()) return
    const r = this.receipt
    if (r.kind !== 'mock-request-preview' || r.source !== 'mock' || r.request.source !== 'mock' || r.request.version !== 1 || r.request.aiRequested !== false || typeof r.request.rememberDefaults !== 'boolean' || r.requestKey !== requestKey(r.request) || selectionProblem(r.request.selection)) { this.patch({ error: '설정 확인이 필요해요. ④로 돌아가 다시 준비해 주세요.' }); return }
    this.controller?.abort(); clearTimeout(this.timer); const serial = ++this.serial
    const signal = (this.controller = new AbortController()).signal
    this.patch({ starting: true, snapshot: null, handoff: null, error: '' })
    try {
      const snapshot = await this.adapter.start(structuredClone(r.request), this.state.scenario, signal)
      if (serial !== this.serial) return
      if (!validSnapshot(snapshot, r.requestKey, null)) throw Error('Invalid start')
      this.patch({ starting: false, snapshot: structuredClone(snapshot) }); this.schedule()
    } catch { if (serial === this.serial) this.patch({ starting: false, error: '목업 진행을 시작하지 못했어요. 다시 시도할 수 있어요.' }) }
  }
  async refresh() {
    if (this.reading || this.state.cancelling || this.state.snapshot?.status !== 'running') return
    clearTimeout(this.timer); this.reading = true
    const serial = this.serial, previous = this.state.snapshot
    try {
      const value = await this.adapter.read(previous.runId, this.controller!.signal)
      if (serial !== this.serial) return
      if (!validSnapshot(value, this.receipt.requestKey, previous)) throw Error('Invalid status')
      this.patch({ snapshot: structuredClone(value), error: '' }); this.schedule()
    } catch { if (serial === this.serial) this.patch({ error: '목업 상태를 확인하지 못했어요. 마지막 상태를 유지하며 재조회 또는 취소할 수 있어요.' }) }
    finally { if (serial === this.serial) this.reading = false }
  }
  async cancel() {
    if (this.state.cancelling || this.state.snapshot?.status !== 'running') return
    this.controller?.abort(); clearTimeout(this.timer); this.reading = false
    const serial = ++this.serial, previous = this.state.snapshot
    const signal = (this.controller = new AbortController()).signal
    this.patch({ cancelling: true, error: '' })
    try {
      const value = await this.adapter.cancel(previous.runId, signal)
      if (serial !== this.serial) return
      if (!validSnapshot(value, this.receipt.requestKey, previous) || value.status === 'running') throw Error('Invalid cancellation')
      this.patch({ cancelling: false, snapshot: structuredClone(value) })
    } catch { if (serial === this.serial) this.patch({ cancelling: false, error: '취소 여부를 확인하지 못했어요. 취소 완료로 표시하지 않으며 재조회 또는 취소를 다시 요청할 수 있어요.' }) }
  }
  showResult() {
    if (!this.state.snapshot?.resultAvailable || this.state.cancelling) return
    this.patch({ handoff: structuredClone({ kind: 'mock-result-handoff', source: 'mock', runId: this.state.snapshot.runId, request: this.receipt.request, snapshot: this.state.snapshot }) })
  }
  dispose = () => { this.serial++; this.controller?.abort(); clearTimeout(this.timer); this.reading = false; this.state = { ...this.state, starting: false, cancelling: false } }
}
