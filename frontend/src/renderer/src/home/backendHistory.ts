import type { BackendApi } from '../../../shared/backend.ts'
import type { ApiJobProgress } from '../../../shared/api-types.ts'

export const HISTORY_IDS_KEY = 'sherlog.real-job-ids'
type Api = Pick<BackendApi,'getJob'|'getConnectionStatus'>
type Store = Pick<Storage,'getItem'|'setItem'>
export const activeJob = (job: ApiJobProgress | null) => Boolean(job && ['queued','parsing','analyzing'].includes(job.status))
export interface HistoryRow { id: string; job: ApiJobProgress | null; error: string; notFound?: boolean }
export const activeHistoryRow = (row: HistoryRow) => !row.notFound && activeJob(row.job)
interface State { rows: HistoryRow[]; loading: boolean; error: string; persistenceError: string }
function valid(job: ApiJobProgress, id: string) {
  return Boolean(id.trim()) && id.trim() === id && id.length <= 200 && job.job_id === id && ['queued','parsing','analyzing','completed','failed','cancelled'].includes(job.status) && /^\d{8}$/.test(job.target_date) && Boolean(job.pm) && Number.isFinite(Date.parse(job.created_at)) && Number.isFinite(job.progress) && job.progress >= 0 && job.progress <= 100
}
export class BackendHistoryModel {
  private state: State
  private listeners = new Set<() => void>()
  private serial = 0
  private disposed = false
  private visible = false
  private timer?: ReturnType<typeof setTimeout>
  private api: Api
  private storage: Store
  constructor(api: Api, storage: Store) {
    this.api = api
    this.storage = storage
    let ids: string[] = []
    try {
      const value: unknown = JSON.parse(storage.getItem(HISTORY_IDS_KEY) || '[]')
      if (Array.isArray(value)) ids = value.filter((id): id is string => typeof id === 'string' && Boolean(id.trim()) && id.trim() === id && id.length <= 200)
    } catch { /* A damaged local index never becomes fabricated server data. */ }
    try {
      const last = storage.getItem('sherlog.last-real-job')
      if (last && !ids.includes(last) && last.trim() === last && last.length <= 200) ids.unshift(last)
    } catch { /* The live job can still populate the session list. */ }
    this.state = { rows: [...new Set(ids)].slice(0,50).map(id => ({id,job:null,error:''})), loading:false, error:'', persistenceError:'' }
  }
  snapshot = () => this.state
  subscribe = (fn: () => void) => { this.listeners.add(fn); return () => { this.listeners.delete(fn) } }
  initialize() { this.disposed=false;this.visible=false;this.serial++;if(this.timer)clearTimeout(this.timer);this.timer=undefined;this.patch({loading:false}) }
  private patch(change: Partial<State>) { this.state = {...this.state,...change}; this.listeners.forEach(fn => fn()) }
  private persist() {
    try { this.storage.setItem(HISTORY_IDS_KEY, JSON.stringify(this.state.rows.map(row => row.id))) }
    catch { this.patch({ persistenceError:'작업 ID를 이 PC에 보관하지 못했어요. 앱을 종료하면 목록을 복원하지 못할 수 있어요.' }) }
  }
  observe(job: ApiJobProgress) {
    if (this.disposed || !valid(job,job.job_id)) return
    const exists = this.state.rows.some(row => row.id === job.job_id)
    const row = {id:job.job_id,job:structuredClone(job),error:''}
    // Observed live status is newer than an in-flight list refresh for the same ID.
    this.versions.set(job.job_id,(this.versions.get(job.job_id)||0)+1)
    this.patch({rows: exists ? this.state.rows.map(item => item.id === job.job_id ? row : item) : [row,...this.state.rows].slice(0,50)})
    if (!exists) this.persist()
    this.schedule()
  }
  private versions = new Map<string,number>()
  private schedule() {
    if (this.timer) return
    if (!this.disposed && this.visible && !this.state.loading && this.state.rows.some(activeHistoryRow)) this.timer = setTimeout(() => { this.timer=undefined; void this.refresh() },3000)
  }
  setVisible(value: boolean) {
    if (this.visible === value || this.disposed) return
    this.visible = value
    if (value) void this.refresh()
    else { if (this.timer) clearTimeout(this.timer); this.timer=undefined; this.serial++; this.patch({loading:false}) }
  }
  async refresh() {
    if (this.disposed || this.state.loading) return
    if (this.timer) clearTimeout(this.timer)
    this.timer=undefined
    const serial = ++this.serial, ids = this.state.rows.map(row => row.id)
    if (!ids.length) return
    this.patch({loading:true,error:''})
    try {
      const deadline = Date.now()+21000
      while (true) {
        const connection = await this.api.getConnectionStatus()
        if (serial !== this.serial || this.disposed) return
        if (connection.state === 'ready') break
        if (['failed','stopped'].includes(connection.state) || Date.now()>deadline) throw Error('백엔드에 연결하지 못했어요. 연결 후 목록을 새로고침해 주세요.')
        await new Promise(resolve => setTimeout(resolve,200))
      }
      for (let start=0;start<ids.length;start+=4) {
        if (serial !== this.serial || this.disposed) return
        await Promise.all(ids.slice(start,start+4).map(async id => {
          const version = this.versions.get(id)||0
          let notFound = false
          try {
            const response = await this.api.getJob({path:{job_id:id}})
            if (serial !== this.serial || this.disposed || version !== (this.versions.get(id)||0)) return
            if (!response.ok) { notFound = response.status === 404; throw Error(notFound ? '서버에서 작업을 찾지 못했어요.' : '작업 상태를 조회하지 못했어요. 다시 조회해 주세요.') }
            if (!valid(response.data,id)) throw Error('작업 상태 응답을 확인하지 못했어요.')
            this.patch({rows:this.state.rows.map(row => row.id === id ? {id,job:structuredClone(response.data),error:''} : row)})
          } catch (error) {
            if (serial === this.serial && !this.disposed && version === (this.versions.get(id)||0)) this.patch({rows:this.state.rows.map(row => row.id === id ? {...row,notFound,error:error instanceof Error?error.message:'조회 실패'} : row)})
          }
        }))
      }
    } catch (error) { if (serial === this.serial && !this.disposed) this.patch({error:error instanceof Error?error.message:'목록 조회 실패'}) }
    finally { if (serial === this.serial && !this.disposed) { this.patch({loading:false}); this.schedule() } }
  }
  hasActive() { return this.state.rows.some(activeHistoryRow) }
  dispose = () => { this.disposed=true; this.serial++; if(this.timer)clearTimeout(this.timer) }
}
