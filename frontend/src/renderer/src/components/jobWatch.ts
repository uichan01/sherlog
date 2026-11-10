import type { BackendApi } from '../../../shared/backend.ts'
import type { ApiJobListItem } from '../../../shared/api-types.ts'
import { activeJob, queueOrder } from '../home/backendHistory.ts'

// -527: watch the analysis queue on every screen (the home history only polls while home is visible),
// so the app bar strip, the off-home job panel and the completion toast stay current.
type Api = Pick<BackendApi, 'listJobs' | 'getJob'>
// -536: a cancelled job is the user's own doing, so it leaves the lists at once; completed and failed ones stay until opened or dismissed
export type FinishedJob = { job: ApiJobListItem; status: 'completed' | 'failed' }
// -528: a toast opens either a job (결과 보기) or an AI profile generation run (검토 / 확인)
export type JobToast = { id: number; text: string; job?: ApiJobListItem; run?: string; action?: string; failed?: boolean }
export interface JobWatchState { active: ApiJobListItem[]; finished: FinishedJob[]; toast: JobToast | null; collapsed: boolean; ready: boolean; clearedRuns: string[] }
type RunState = { name: string; working: boolean; startedAt: number | null; created: string; failed: string; progressStage: string }
/** -528: id of one generation run (the same module·date can run again later) */
export const runId = (key: string, state: Pick<RunState, 'startedAt'>) => `${key}:${state.startedAt ?? ''}`
/** -528: the toast for a generation that just stopped working, unless its own dialog shows it or it was cancelled. */
export function proposalNotice(wasWorking: boolean, state: RunState, watched: boolean): Pick<JobToast, 'text' | 'action' | 'failed'> | null {
  if (!wasWorking || state.working || watched || state.progressStage === '취소') return null
  if (state.created && !state.failed) return { text: `${state.name} 프로파일이 준비됐어요`, action: '검토' }
  if (state.created) return { text: `${state.name} 프로파일을 확인해 주세요`, action: '확인', failed: true }
  return state.failed ? { text: 'AI 프로파일을 만들지 못했어요', action: '확인', failed: true } : null
}

const ACTIVE_MS = 1500, IDLE_MS = 8000, TOAST_MS = 4000, COLLAPSED_KEY = 'sherlog.jobPanelCollapsed'
const date = (value: string) => /^\d{8}$/.test(value) ? `${value.slice(4, 6)}/${value.slice(6)}` : value
export const jobName = (job: Pick<ApiJobListItem, 'equipment_id' | 'pm'>) => `${job.equipment_id} / ${job.pm}`
export const completionText = (job: ApiJobListItem) => `${job.equipment_id} · ${date(job.target_date)} 분석이 끝났어요`

// collapsed unless the user opened it before
function storedCollapsed(storage?: Pick<Storage, 'getItem'>) { try { return storage?.getItem(COLLAPSED_KEY) !== '0' } catch { return true } }

export class JobWatchModel {
  private state: JobWatchState
  private listeners = new Set<() => void>()
  private timer?: ReturnType<typeof setTimeout>
  private toastTimer?: ReturnType<typeof setTimeout>
  private polling = false
  private again = false
  private disposed = false
  private generation = 0
  private toastSerial = 0
  private api: Api
  private storage: Pick<Storage, 'getItem' | 'setItem'> | undefined
  private delays: { active: number; idle: number; toast: number }
  constructor(api: Api, storage: Pick<Storage, 'getItem' | 'setItem'> | undefined = globalThis.localStorage, delays = { active: ACTIVE_MS, idle: IDLE_MS, toast: TOAST_MS }) {
    this.api = api; this.storage = storage; this.delays = delays
    this.state = { active: [], finished: [], toast: null, collapsed: storedCollapsed(storage), ready: false, clearedRuns: [] }
  }
  subscribe = (listener: () => void) => { this.listeners.add(listener); return () => { this.listeners.delete(listener) } }
  snapshot = () => this.state
  private patch(next: Partial<JobWatchState>) { this.state = { ...this.state, ...next }; for (const listener of this.listeners) listener() }
  start() { this.disposed = false; this.generation++; void this.poll() }
  /** Poll now, e.g. right after the app submits or cancels a job. */
  nudge() { void this.poll() }
  dispose() { this.disposed = true; this.generation++; this.again = false; clearTimeout(this.timer); clearTimeout(this.toastTimer); this.listeners.clear() }
  setCollapsed(collapsed: boolean) {
    try { this.storage?.setItem(COLLAPSED_KEY, collapsed ? '1' : '0') } catch { /* keep it for this run only */ }
    this.patch({ collapsed })
  }
  /** Clears finished jobs and hides the given finished generation runs (their card stays on the analysis' ② until reviewed). */
  clearFinished(runs: string[] = []) { this.patch({ finished: [], clearedRuns: [...this.state.clearedRuns, ...runs].slice(-20) }) }
  /** -541: a plain result toast from any screen (no action) */
  notify(text: string) { this.show({ text }) }
  /** -536: a job the app itself submitted or shows; a fast one can end before a poll ever lists it as active. */
  observe(job: ApiJobListItem) {
    if (this.disposed || !activeJob(job) || this.state.active.some(item => item.job_id === job.job_id)) return
    this.patch({ active: [...this.state.active, job].sort(queueOrder) }); this.schedule()
  }
  /** -536: the user opened or dismissed a finished job / generation run, so the home queue and the panel drop it. */
  dismissJob(id: string) { if (this.state.finished.some(item => item.job.job_id === id)) this.patch({ finished: this.state.finished.filter(item => item.job.job_id !== id) }) }
  dismissRun(id: string) { if (!this.state.clearedRuns.includes(id)) this.patch({ clearedRuns: [...this.state.clearedRuns, id].slice(-20) }) }
  notifyProposal(run: string, notice: Pick<JobToast, 'text' | 'action' | 'failed'>) { this.show({ ...notice, run }) }
  dismissToast() { clearTimeout(this.toastTimer); this.patch({ toast: null }) }
  private schedule() {
    clearTimeout(this.timer)
    if (!this.disposed) this.timer = setTimeout(() => void this.poll(), this.state.active.length ? this.delays.active : this.delays.idle)
  }
  private async poll() {
    if (this.disposed) return
    if (this.polling) { this.again = true; return }
    const generation = this.generation
    this.polling = true
    try {
      const results = await Promise.all((['full', 'process_index'] as const).flatMap(mode =>
        (['queued', 'parsing', 'analyzing'] as const).map(status => this.api.listJobs({ query: { mode, status, limit: 20 } }))))
      if (this.disposed || generation !== this.generation) return
      // a partial answer could make a running job look finished; wait for a full one instead
      if (!results.every(result => result.ok && Array.isArray(result.data.items))) return
      const listed = [...new Map(results.flatMap(result => result.ok ? result.data.items : []).filter(activeJob).map(job => [job.job_id, job])).values()].sort(queueOrder)
      const now = new Set(listed.map(job => job.job_id))
      const ended = this.state.active.filter(job => !now.has(job.job_id))
      const finished: FinishedJob[] = [], unresolved: ApiJobListItem[] = []
      for (const job of ended) {
        const response = await this.api.getJob({ path: { job_id: job.job_id } }).catch(() => null)
        if (this.disposed || generation !== this.generation) return
        const status = response?.ok && response.data.job_id === job.job_id ? response.data.status : null
        if (status === 'completed' || status === 'failed') finished.push({ job: { ...job, status, progress: response?.ok ? response.data.progress : job.progress }, status })
        else if (status === 'cancelled') continue
        // the final state is unknown (read failed or not finished yet): keep it and ask again next time
        else unresolved.push(job)
      }
      const active = [...listed, ...unresolved].sort(queueOrder)
      const keep = this.state.finished.filter(item => !finished.some(next => next.job.job_id === item.job.job_id))
      this.patch({ active, ready: true, finished: [...finished, ...keep].slice(0, 10) })
      const done = finished.filter(item => item.status === 'completed')
      if (done.length) this.show({ text: done.length === 1 ? completionText(done[0].job) : `분석 ${done.length}건이 끝났어요`, job: done[0].job, action: '결과 보기' })
    } catch {
      // the connection notice already explains backend failures; keep the last known queue and retry
    } finally {
      this.polling = false
      if (!this.disposed && (this.again || generation !== this.generation)) { this.again = false; void this.poll() } else this.schedule()
    }
  }
  private show(toast: Omit<JobToast, 'id'>) {
    clearTimeout(this.toastTimer)
    this.patch({ toast: { id: ++this.toastSerial, ...toast } })
    this.toastTimer = setTimeout(() => this.patch({ toast: null }), this.delays.toast)
  }
}
