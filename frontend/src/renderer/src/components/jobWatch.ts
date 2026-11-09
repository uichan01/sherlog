import type { BackendApi } from '../../../shared/backend.ts'
import type { ApiJobListItem } from '../../../shared/api-types.ts'
import { activeJob, queueOrder } from '../home/backendHistory.ts'

// -527: watch the analysis queue on every screen (the home history only polls while home is visible),
// so the app bar strip, the off-home job panel and the completion toast stay current.
type Api = Pick<BackendApi, 'listJobs' | 'getJob'>
export type FinishedJob = { job: ApiJobListItem; status: 'completed' | 'failed' | 'cancelled' }
export type JobToast = { id: number; text: string; job: ApiJobListItem }
export interface JobWatchState { active: ApiJobListItem[]; finished: FinishedJob[]; toast: JobToast | null; collapsed: boolean; ready: boolean }

const ACTIVE_MS = 1500, IDLE_MS = 8000, TOAST_MS = 4000, COLLAPSED_KEY = 'sherlog.jobPanelCollapsed'
const date = (value: string) => /^\d{8}$/.test(value) ? `${value.slice(4, 6)}/${value.slice(6)}` : value
export const jobName = (job: Pick<ApiJobListItem, 'equipment_id' | 'pm'>) => `${job.equipment_id} / ${job.pm}`
export const completionText = (job: ApiJobListItem) => `${job.equipment_id} · ${date(job.target_date)} 분석이 끝났어요`

function storedCollapsed(storage?: Pick<Storage, 'getItem'>) { try { return storage?.getItem(COLLAPSED_KEY) === '1' } catch { return false } }

export class JobWatchModel {
  private state: JobWatchState
  private listeners = new Set<() => void>()
  private timer?: ReturnType<typeof setTimeout>
  private toastTimer?: ReturnType<typeof setTimeout>
  private polling = false
  private again = false
  private disposed = false
  private toastSerial = 0
  private api: Api
  private storage: Pick<Storage, 'getItem' | 'setItem'> | undefined
  private delays: { active: number; idle: number; toast: number }
  constructor(api: Api, storage: Pick<Storage, 'getItem' | 'setItem'> | undefined = globalThis.localStorage, delays = { active: ACTIVE_MS, idle: IDLE_MS, toast: TOAST_MS }) {
    this.api = api; this.storage = storage; this.delays = delays
    this.state = { active: [], finished: [], toast: null, collapsed: storedCollapsed(storage), ready: false }
  }
  subscribe = (listener: () => void) => { this.listeners.add(listener); return () => { this.listeners.delete(listener) } }
  snapshot = () => this.state
  private patch(next: Partial<JobWatchState>) { this.state = { ...this.state, ...next }; for (const listener of this.listeners) listener() }
  start() { if (!this.disposed) void this.poll() }
  /** Poll now, e.g. right after the app submits or cancels a job. */
  nudge() { void this.poll() }
  dispose() { this.disposed = true; clearTimeout(this.timer); clearTimeout(this.toastTimer); this.listeners.clear() }
  setCollapsed(collapsed: boolean) {
    try { this.storage?.setItem(COLLAPSED_KEY, collapsed ? '1' : '0') } catch { /* keep it for this run only */ }
    this.patch({ collapsed })
  }
  clearFinished() { this.patch({ finished: [] }) }
  dismissToast() { clearTimeout(this.toastTimer); this.patch({ toast: null }) }
  private schedule() {
    clearTimeout(this.timer)
    if (!this.disposed) this.timer = setTimeout(() => void this.poll(), this.state.active.length ? this.delays.active : this.delays.idle)
  }
  private async poll() {
    if (this.disposed) return
    if (this.polling) { this.again = true; return }
    this.polling = true
    try {
      const results = await Promise.all((['full', 'process_index'] as const).flatMap(mode =>
        (['queued', 'parsing', 'analyzing'] as const).map(status => this.api.listJobs({ query: { mode, status, limit: 20 } }))))
      if (this.disposed) return
      // a partial answer could make a running job look finished; wait for a full one instead
      if (!results.every(result => result.ok && Array.isArray(result.data.items))) return
      const active = [...new Map(results.flatMap(result => result.ok ? result.data.items : []).filter(activeJob).map(job => [job.job_id, job])).values()].sort(queueOrder)
      const before = new Set(this.state.active.map(job => job.job_id)), now = new Set(active.map(job => job.job_id))
      const started = this.state.ready && active.some(job => !before.has(job.job_id))
      const ended = this.state.active.filter(job => !now.has(job.job_id))
      const finished: FinishedJob[] = []
      for (const job of ended) {
        const response = await this.api.getJob({ path: { job_id: job.job_id } })
        if (this.disposed) return
        const status = response.ok && response.data.job_id === job.job_id ? response.data.status : null
        if (status === 'completed' || status === 'failed' || status === 'cancelled') finished.push({ job: { ...job, status, progress: response.ok ? response.data.progress : job.progress }, status })
      }
      const keep = this.state.finished.filter(item => !finished.some(next => next.job.job_id === item.job.job_id))
      this.patch({ active, ready: true, finished: [...finished, ...keep].slice(0, 10), ...(started && this.state.collapsed ? { collapsed: false } : {}) })
      if (started && this.state.collapsed === false) { try { this.storage?.setItem(COLLAPSED_KEY, '0') } catch { /* ignore */ } }
      const done = finished.filter(item => item.status === 'completed')
      if (done.length) this.toast(done.length === 1 ? completionText(done[0].job) : `분석 ${done.length}건이 끝났어요`, done[0].job)
    } catch {
      // the connection notice already explains backend failures; keep the last known queue and retry
    } finally {
      this.polling = false
      if (this.again) { this.again = false; void this.poll() } else this.schedule()
    }
  }
  private toast(text: string, job: ApiJobListItem) {
    clearTimeout(this.toastTimer)
    this.patch({ toast: { id: ++this.toastSerial, text, job } })
    this.toastTimer = setTimeout(() => this.patch({ toast: null }), this.delays.toast)
  }
}
