import type { BackendApi, BackendResult } from '../../../../shared/backend.ts'
import type { ApiFeedback, ApiIncidentDetail, ApiJobProgress } from '../../../../shared/api-types.ts'

export type FeedbackAction = 'confirmed' | 'irrelevant' | 'note'
export type FeedbackApi = Pick<BackendApi, 'getJob' | 'getIncident' | 'appendFeedback'>
interface State {
  loading: boolean
  saving: boolean
  status: ApiJobProgress['status'] | null
  feedback: ApiFeedback[]
  note: string
  error: string
  noteError: string
  notice: string
  needsRefresh: boolean
}
const terminal = (status: State['status']) => status === 'completed' || status === 'failed' || status === 'cancelled'
const messages: Record<string, string> = {
  JOB_ACTIVE: '아직 분석 중인 작업이에요. 작업이 종료된 뒤 판단을 남길 수 있어요.',
  RESOURCE_NOT_FOUND: '작업 또는 사건이 삭제되었거나 더 이상 존재하지 않아요.',
  FEEDBACK_LIMIT_REACHED: '이 사건의 판단 기록 한도에 도달했어요. 기존 이력은 계속 확인할 수 있어요.',
  QUERY_BUDGET_EXCEEDED: '판단 이력의 처리 한도를 초과했어요. 기존 이력을 다시 조회해 주세요.',
  VALIDATION_ERROR: '입력 내용을 확인해 주세요. 메모는 공백을 제외해 1~2000자예요.',
  BACKEND_NOT_READY: '백엔드 연결을 확인한 뒤 이력을 다시 불러와 주세요.',
}
function value<T>(result: BackendResult<T>): T {
  if (result.ok) return result.data
  throw Error(messages[result.error.code] || `판단 요청을 처리하지 못했어요. (${result.error.code})`)
}
function feedback(value: ApiFeedback) {
  if (!value || !['confirmed', 'irrelevant', 'note', 'classification_override'].includes(value.action)
    || !Number.isFinite(Date.parse(value.created_at)) || !(value.note === null || typeof value.note === 'string')
    || value.note !== null && [...value.note].length > 2000) throw Error('서버의 판단 이력 형식을 확인하지 못했어요.')
}
function same(a: ApiFeedback, b: ApiFeedback) {
  return (['action', 'note', 'analysis_id', 'before', 'after', 'created_at'] as const).every(key => a[key] === b[key])
}

/** Server is authoritative: no optimistic append, automatic POST retries or localStorage notes. */
export class IncidentFeedbackModel {
  private state: State = { loading: false, saving: false, status: null, feedback: [], note: '', error: '', noteError: '', notice: '', needsRefresh: true }
  private listeners = new Set<() => void>()
  private serial = 0
  private disposed = false
  private api: FeedbackApi
  readonly jobId: string
  readonly incidentId: string
  constructor(api: FeedbackApi, jobId: string, incidentId: string) { this.api = api; this.jobId = jobId; this.incidentId = incidentId }
  snapshot = () => this.state
  subscribe = (listener: () => void) => { this.listeners.add(listener); return () => { this.listeners.delete(listener) } }
  private patch(change: Partial<State>) { if (!this.disposed) { this.state = { ...this.state, ...change }; this.listeners.forEach(fn => fn()) } }
  initialize() { this.disposed = false; return this.refresh() }
  canWrite() { return !this.disposed && !this.state.loading && !this.state.saving && !this.state.needsRefresh && terminal(this.state.status) }
  setNote(note: string) { if (!this.state.saving) this.patch({ note, noteError: '', notice: '' }) }
  private detail(data: ApiIncidentDetail) {
    if (data.incident.job_id !== this.jobId || data.incident.incident_id !== this.incidentId
      || !Array.isArray(data.incident.feedback) || data.incident.feedback.length > 1000) throw Error('현재 사건과 서버의 판단 이력이 일치하지 않아요.')
    data.incident.feedback.forEach(feedback)
    return data.incident.feedback
  }
  async refresh() {
    if (this.disposed || this.state.saving || this.state.loading) return
    const serial = ++this.serial
    this.patch({ loading: true, error: '', notice: '' })
    try {
      const [job, detail] = await Promise.all([
        this.api.getJob({ path: { job_id: this.jobId } }).then(value),
        this.api.getIncident({ path: { job_id: this.jobId, incident_id: this.incidentId } }).then(value),
      ])
      if (serial !== this.serial || this.disposed) return
      if (job.job_id !== this.jobId || !['queued', 'parsing', 'analyzing', 'completed', 'failed', 'cancelled'].includes(job.status)) throw Error('작업 상태를 확인하지 못했어요.')
      this.patch({ status: job.status, feedback: structuredClone(this.detail(detail)), needsRefresh: false })
    } catch (error) {
      if (serial === this.serial) this.patch({ error: error instanceof Error ? error.message : '판단 이력을 불러오지 못했어요.', needsRefresh: true })
    } finally { if (serial === this.serial) this.patch({ loading: false }) }
  }
  async save(action: FeedbackAction) {
    if (!this.canWrite()) return false
    const note = action === 'note' ? this.state.note.trim() : undefined
    if (action === 'note' && (!note || [...note].length > 2000)) {
      this.patch({ noteError: '메모를 공백을 제외해 1~2000자로 입력해 주세요.', notice: '' }); return false
    }
    const serial = ++this.serial
    let acknowledged = false
    this.patch({ saving: true, error: '', noteError: '', notice: '' })
    try {
      const saved = value(await this.api.appendFeedback({ path: { job_id: this.jobId, incident_id: this.incidentId }, body: { action, ...(note === undefined ? {} : { note }) } }))
      if (serial !== this.serial || this.disposed) return false
      acknowledged = true
      feedback(saved)
      if (saved.action !== action || saved.note !== (note ?? null) || saved.analysis_id !== null || saved.before !== null || saved.after !== null) throw Error('저장 응답과 요청한 판단이 일치하지 않아요.')
      const data = value(await this.api.getIncident({ path: { job_id: this.jobId, incident_id: this.incidentId } }))
      if (serial !== this.serial || this.disposed) return false
      const current = this.detail(data)
      if (!current.some(row => same(row, saved))) throw Error('다시 조회한 이력에서 저장한 판단을 확인하지 못했어요.')
      this.patch({ feedback: structuredClone(current), note: action === 'note' ? '' : this.state.note, needsRefresh: false, notice: '판단을 저장하고 서버 이력에서 확인했어요.' })
      return true
    } catch (error) {
      if (serial === this.serial) this.patch({ error: `${acknowledged ? '저장 응답은 받았지만 이력을 확인하지 못했어요. ' : ''}${error instanceof Error ? error.message : '저장 결과를 확인하지 못했어요.'} 입력은 유지했어요. 이력을 다시 불러온 뒤 확인해 주세요.`, needsRefresh: true })
      return false
    } finally { if (serial === this.serial) this.patch({ saving: false }) }
  }
  dispose = () => { this.disposed = true; this.serial++; this.state = { ...this.state, loading: false, saving: false } }
}
