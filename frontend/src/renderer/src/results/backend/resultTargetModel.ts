import type { ApiJobListItem, ApiJobProgress, ApiPageInfo, BackendOperations } from '../../../../shared/api-types.ts'
import type { BackendApi } from '../../../../shared/backend.ts'

type Api = Pick<BackendApi, 'listJobs' | 'getJob' | 'getSettings'>
export type TargetFilter = { start: string; end: string; module: string; status: '' | 'completed' | 'failed' | 'cancelled' }
export const defaultTargetFilter = (): TargetFilter => ({ start: '', end: '', module: '', status: 'completed' })
const emptyPage = (): ApiPageInfo => ({ next_cursor: null, previous_cursor: null, provisional: false })
const terminal = (job: ApiJobListItem) => ['completed', 'failed', 'cancelled'].includes(job.status) && job.mode === 'full'
const validDate = (date: string) => /^\d{4}-\d{2}-\d{2}$/.test(date) && Number.isFinite(Date.parse(date)) && new Date(date).toISOString().slice(0, 10) === date
function valid(job: ApiJobListItem) {
  return typeof job?.job_id === 'string' && Boolean(job.job_id.trim()) && job.job_id.length <= 200 &&
    ['module_id', 'equipment_id', 'pm', 'profile_version'].every(key => typeof job[key as keyof ApiJobListItem] === 'string') &&
    /^\d{8}$/.test(job.target_date) && Number.isFinite(Date.parse(job.created_at)) && ['completed', 'failed', 'cancelled', 'queued', 'parsing', 'analyzing'].includes(job.status) && job.mode === 'full'
}
function matches(job: ApiJobListItem, filter: TargetFilter) {
  return (!filter.start || job.target_date >= filter.start.replaceAll('-', '')) &&
    (!filter.end || job.target_date <= filter.end.replaceAll('-', '')) &&
    (!filter.module || job.module_id === filter.module) && (!filter.status || job.status === filter.status)
}
export const targetDate = (date: string) => date.replace(/^(\d{4})(\d{2})(\d{2})$/, '$1/$2/$3')
export const targetTime = (value: string) => Number.isFinite(Date.parse(value)) ? new Date(value).toLocaleString('ko-KR', { hour12: false }) : '시각 미기록'
export const targetStatus = (status: string) => ({ completed: '완료', failed: '실패', cancelled: '취소' })[status] || status
interface State {
  rows: ApiJobListItem[]; page: ApiPageInfo; pageNumber: number; filter: TargetFilter;
  modules: { id: string; label: string }[]; loading: boolean; selecting: string; error: string; notice: string; settingsNotice: string
}
export class ResultTargetModel {
  private state: State = { rows: [], page: emptyPage(), pageNumber: 1, filter: defaultTargetFilter(), modules: [], loading: false, selecting: '', error: '', notice: '', settingsNotice: '' }
  private listeners = new Set<() => void>()
  private serial = 0
  private selectionSerial = 0
  private lifecycle = 0
  private disposed = false
  private modules = new Map<string, string>()
  private api: Api
  private current: ApiJobProgress | null
  constructor(api: Api, current: ApiJobProgress | null) { this.api = api; this.current = current; if (current) this.addModule(current.module_id, current.equipment_id, current.pm) }
  snapshot = () => this.state
  subscribe = (fn: () => void) => { this.listeners.add(fn); return () => { this.listeners.delete(fn) } }
  private patch(change: Partial<State>) { this.state = { ...this.state, ...change }; this.listeners.forEach(fn => fn()) }
  private addModule(id: string, equipment: string, pm: string) { if (id) this.modules.set(id, `${equipment} / ${pm}`) }
  private options() { return [...this.modules].map(([id, label]) => ({ id, label })).sort((a, b) => a.label.localeCompare(b.label) || a.id.localeCompare(b.id)) }
  async initialize() {
    this.disposed = false
    const lifecycle = ++this.lifecycle
    this.patch({ selecting: '', modules: this.options() })
    const settings = (async () => {
      try {
        const response = await this.api.getSettings({})
        if (this.disposed || lifecycle !== this.lifecycle) return
        if (!response.ok) throw Error('settings')
        for (const module of response.data.modules) this.addModule(module.module_id || '', module.equipment_id, module.pm)
        this.patch({ modules: this.options(), settingsNotice: '' })
      } catch {
        if (!this.disposed && lifecycle === this.lifecycle) this.patch({ settingsNotice: '등록 모듈 불러오기 실패 · 현재 결과와 조회된 목록의 모듈로 선택 가능' })
      }
    })()
    await Promise.all([this.read(), settings])
  }
  dispose = () => { this.disposed = true; this.lifecycle++; this.serial++; this.selectionSerial++ }
  async apply(filter: TargetFilter) {
    if (this.state.selecting) return
    this.serial++
    this.patch({ filter: { ...filter }, rows: [], page: emptyPage(), pageNumber: 1, error: '', notice: '' })
    if ((filter.start && !validDate(filter.start)) || (filter.end && !validDate(filter.end)) || (filter.start && filter.end && filter.start > filter.end)) {
      this.patch({ error: '날짜 범위 오류 · 끝 날짜가 시작 날짜보다 앞섬', loading: false }); return
    }
    await this.read()
  }
  refresh = () => this.apply(this.state.filter)
  async page(cursor: string, delta: number) { if (!this.state.loading && !this.state.selecting) await this.read(cursor, Math.max(1, this.state.pageNumber + delta)) }
  private async read(cursor?: string, pageNumber = 1, recovered = false): Promise<void> {
    const serial = ++this.serial, filter = { ...this.state.filter }
    this.patch({ loading: true, error: '', rows: [], page: emptyPage() })
    const query: NonNullable<BackendOperations['listJobs']['input']['query']> = { mode: 'full', limit: 10 }
    if (filter.start) query.date_from = filter.start.replaceAll('-', '')
    if (filter.end) query.date_to = filter.end.replaceAll('-', '')
    if (filter.module) query.module_id = filter.module
    if (filter.status) query.status = filter.status
    if (cursor) query.cursor = cursor
    try {
      const response = await this.api.listJobs({ query })
      if (this.disposed || serial !== this.serial) return
      if (!response.ok) {
        if (cursor && !recovered && [400, 404, 409, 410, 422].includes(response.status)) {
          this.patch({ notice: '저장 목록이 바뀌어 첫 페이지부터 다시 조회함' })
          return this.read(undefined, 1, true)
        }
        throw Error('분석 목록 불러오기 실패 · 잠시 후 다시 조회')
      }
      const data = response.data
      if (!Array.isArray(data?.items) || !data.page || ['next_cursor', 'previous_cursor'].some(key => data.page[key as keyof ApiPageInfo] !== null && typeof data.page[key as keyof ApiPageInfo] !== 'string') || data.items.some(job => !valid(job) || !matches(job, filter)) || new Set(data.items.map(job => job.job_id)).size !== data.items.length) throw Error('분석 목록 응답이 선택 조건과 다름 · 다시 조회')
      data.items.forEach(job => this.addModule(job.module_id, job.equipment_id, job.pm))
      // shortcut: sorted within the page only (the server pages by analysis time), move to a server sort if results outgrow one page
      const rows = data.items.filter(terminal).sort((a, b) => b.target_date.localeCompare(a.target_date) || `${a.equipment_id} ${a.pm}`.localeCompare(`${b.equipment_id} ${b.pm}`) || b.created_at.localeCompare(a.created_at))
      this.patch({ rows, page: data.page, pageNumber, modules: this.options() })
    } catch (error) {
      if (!this.disposed && serial === this.serial) this.patch({ error: error instanceof Error ? error.message : '분석 목록 불러오기 실패' })
    } finally { if (!this.disposed && serial === this.serial) this.patch({ loading: false }) }
  }
  async choose(row: ApiJobListItem): Promise<ApiJobProgress | null> {
    if (this.disposed || this.state.loading || this.state.selecting || row.job_id === this.current?.job_id || !this.state.rows.some(item => item.job_id === row.job_id)) return null
    const serial = ++this.selectionSerial
    this.patch({ selecting: row.job_id, error: '' })
    try {
      const response = await this.api.getJob({ path: { job_id: row.job_id } })
      if (this.disposed || serial !== this.selectionSerial) return null
      if (!response.ok) throw Error(response.status === 404 ? '선택한 분석이 삭제됨 · 목록 다시 조회' : '선택한 결과 열기 실패 · 현재 결과 유지')
      const job = response.data
      if (!valid(job) || !terminal(job) || ['job_id', 'module_id', 'equipment_id', 'pm', 'target_date', 'profile_version', 'created_at'].some(key => job[key as keyof ApiJobProgress] !== row[key as keyof ApiJobListItem])) throw Error('선택한 분석의 상태나 대상이 바뀜 · 목록 다시 조회')
      return job
    } catch (error) {
      if (!this.disposed && serial === this.selectionSerial) this.patch({ error: error instanceof Error ? error.message : '선택한 결과 열기 실패' })
      return null
    } finally { if (!this.disposed && serial === this.selectionSerial) this.patch({ selecting: '' }) }
  }
}
