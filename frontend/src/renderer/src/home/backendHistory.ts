import type { BackendApi } from '../../../shared/backend.ts'
import type { ApiJobListItem, ApiJobProgress, ApiPageInfo, BackendOperations } from '../../../shared/api-types.ts'
import { analysisDeleted } from '../results/deletedAnalyses.ts'
import { explainError } from '../components/error-info.ts'

type Api = Pick<BackendApi, 'listJobs' | 'deleteJob' | 'cancelJob' | 'getConnectionStatus'>
export type HistoryFilter = { start: string; end: string; module: string; status: '' | ApiJobListItem['status']; mode: ApiJobListItem['mode'] }
export const emptyHistoryFilter = (): HistoryFilter => ({ start: '', end: '', module: '', status: '', mode: 'full' })
export const queueOrder = (a:ApiJobListItem,b:ApiJobListItem) => Date.parse(a.created_at)-Date.parse(b.created_at)||a.job_id.localeCompare(b.job_id)
export const activeJob = (job: ApiJobListItem | null) => Boolean(job && ['queued', 'parsing', 'analyzing'].includes(job.status))
export interface HistoryRow { id: string; job: ApiJobListItem; error: string; notFound?: boolean }
// -331: the calendar opens on this month only if it has analyses; otherwise on the latest month that has some
export function historyMonth(dates: Iterable<string>, current: string) {
  let latest = ''
  for (const date of dates) { if (!/^\d{8}$/.test(date)) continue; const month = `${date.slice(0,4)}-${date.slice(4,6)}`; if (month === current) return current; if (month > latest) latest = month }
  return latest || current
}
// The month the history calendar shows: the user's pick, else the date filter's month, else the month already shown
// while a reload has emptied the rows, else the latest month with analyses (-331)
export function calendarMonth(picked: string, filterStart: string, dates: string[], loading: boolean, shown: string, current: string) {
  if (picked) return picked
  if (/^\d{4}-\d{2}-\d{2}$/.test(filterStart)) return filterStart.slice(0, 7)
  if (!dates.length && loading && shown) return shown
  return historyMonth(dates, current)
}
export const activeHistoryRow = (row: HistoryRow) => !row.notFound && activeJob(row.job)
// -372: a 409 baseline_sample names each baseline as JSON {recipe, process_type, version, ...} in a 'baseline' detail
function baselineLabel(reason: string) {
  try { const b = JSON.parse(reason); return typeof b?.recipe === 'string' && typeof b.process_type === 'string' && Number.isInteger(b.version) ? `${b.recipe} · ${b.process_type} · v${b.version}` : '' } catch { return '' }
}
export interface BaselineWarning { id: string; baselines: string[] }
interface State { calendarDates: string[]; calendarScope: string; calendarError: string; baselineWarning: BaselineWarning | null; activeRows: ApiJobListItem[]; queueError: string; cancelling: string; cancelRequested: string[]; rows: HistoryRow[]; freshCompleted: string[]; active: boolean; loading: boolean; error: string; notice: string; deletedId: string; deleting: string; deleteError: string; page: ApiPageInfo; pageNumber: number; filter: HistoryFilter; modules: { id: string; label: string }[] }
const blankPage = (): ApiPageInfo => ({ next_cursor: null, previous_cursor: null, provisional: false })
function valid(job: ApiJobListItem) {
  return typeof job?.job_id === 'string' && Boolean(job.job_id.trim()) && job.job_id.length <= 200 && typeof job.module_id === 'string' && typeof job.equipment_id === 'string' && typeof job.pm === 'string' && ['queued','parsing','analyzing','completed','failed','cancelled'].includes(job.status) && /^\d{8}$/.test(job.target_date) && Number.isFinite(Date.parse(job.created_at)) && Number.isFinite(job.progress) && job.progress >= 0 && job.progress <= 100
}
const calendarScope = (f: HistoryFilter) => JSON.stringify([f.mode, f.module, f.status])
function matches(job: ApiJobListItem, f: HistoryFilter) { return job.mode === f.mode && (!f.start || job.target_date >= f.start.replaceAll('-', '')) && (!f.end || job.target_date <= f.end.replaceAll('-', '')) && (!f.module || job.module_id === f.module) && (!f.status || job.status === f.status) }
export class BackendHistoryModel {
  private state: State = { calendarDates: [], calendarScope: '', calendarError: '', baselineWarning: null, activeRows: [], queueError: '', cancelling: '', cancelRequested: [], rows: [], freshCompleted: [], active: false, loading: false, error: '', notice: '', deletedId: '', deleting: '', deleteError: '', page: blankPage(), pageNumber: 1, filter: emptyHistoryFilter(), modules: [] }
  private listeners = new Set<() => void>()
  private serial = 0
  private observed = new Map<string, ApiJobListItem>()
  private disposed = false
  private visible = false
  private timer?: ReturnType<typeof setTimeout>
  private api: Api
  constructor(api: Api) { this.api = api }
  snapshot = () => this.state
  subscribe = (fn: () => void) => { this.listeners.add(fn); return () => { this.listeners.delete(fn) } }
  private patch(change: Partial<State>) { this.state = { ...this.state, ...change }; this.listeners.forEach(fn => fn()) }
  initialize() { this.disposed = false; this.visible = false; this.serial++; this.clearTimer(); this.patch({ loading: false, deleting: '', cancelling: '' }) }
  private clearTimer() { if (this.timer) clearTimeout(this.timer); this.timer = undefined }
  private schedule() { this.clearTimer(); if (!this.disposed && this.visible && !this.state.loading && !this.state.deleting && !this.state.cancelling && (this.hasActive() || Boolean(this.state.queueError) || Boolean(this.state.error))) this.timer = setTimeout(() => { this.timer = undefined; void this.read() }, 3000) }
  observe(job: ApiJobProgress) {
    if (this.disposed || !valid(job)) return
    const previous = this.observed.get(job.job_id) || this.state.activeRows.find(row => row.job_id === job.job_id) || this.state.rows.find(row => row.id === job.job_id)?.job
    const freshCompleted = previous && activeJob(previous) && job.status === 'completed' && !this.state.freshCompleted.includes(job.job_id) ? [job.job_id, ...this.state.freshCompleted] : this.state.freshCompleted
    this.observed.set(job.job_id, structuredClone(job))
    const rows = this.state.rows.map(row => row.id === job.job_id ? { id: job.job_id, job: structuredClone(job), error: '' } : row).filter(row => matches(row.job, this.state.filter))
    if (this.state.pageNumber === 1 && matches(job, this.state.filter) && !rows.some(row => row.id === job.job_id)) rows.unshift({ id: job.job_id, job: structuredClone(job), error: '' })
    const activeRows=this.state.activeRows.filter(row=>row.job_id!==job.job_id)
    if(activeJob(job))activeRows.push(structuredClone(job))
    const scope = calendarScope(this.state.filter)
    const knownDates = scope === this.state.calendarScope ? this.state.calendarDates : []
    const calendarDates = !activeJob(job) && matches(job, { ...this.state.filter, start: '', end: '' })
      ? [...new Set([...knownDates, job.target_date])] : knownDates
    this.patch({ calendarDates, calendarScope: scope, activeRows: activeRows.sort(queueOrder), rows, freshCompleted, modules: this.modules([...rows.map(row => row.job), job]) }); this.schedule()
  }
  private modules(items: ApiJobListItem[]) { return [...new Map([...this.state.modules, ...items.map(job => ({ id: job.module_id, label: `${job.equipment_id} / ${job.pm}` }))].map(item => [item.id, item])).values()].sort((a,b) => a.label.localeCompare(b.label)) }
  setVisible(value: boolean) { if (this.visible === value || this.disposed) return; this.visible = value; if (value) void this.refresh(); else { this.clearTimer(); this.serial++; this.patch({ loading: false }) } }
  setFilter(change: Partial<HistoryFilter>) { if(this.state.deleting || this.state.cancelling || this.disposed) return; this.serial++; this.clearTimer(); this.patch({ filter: { ...this.state.filter, ...change }, pageNumber: 1, loading: false, error: '', notice: '', deleteError: '' }); void this.refresh() }
  page(pageNumber: number) {
    if (this.state.deleting || this.state.cancelling || this.disposed) return
    const terminalCount = this.state.rows.filter(row => !activeJob(row.job)).length
    const pageCount = Math.max(1, Math.ceil(terminalCount / 10))
    this.patch({ pageNumber: Math.max(1, Math.min(pageNumber, pageCount)) })
  }
  markSeen(id: string) { if (this.state.freshCompleted.includes(id)) this.patch({ freshCompleted: this.state.freshCompleted.filter(value => value !== id) }) }
  async refresh() { if (this.disposed || this.state.loading || this.state.deleting || this.state.cancelling) return; await this.read() }
  private async read(staleRetried = false): Promise<void> {
    if (this.disposed) return
    this.clearTimer(); const serial = ++this.serial, f = { ...this.state.filter }, observed = new Map(this.observed)
    if (f.start && f.end && f.start > f.end) { this.patch({ error: '시작 날짜가 끝 날짜보다 늦음', loading: false }); return }
    this.patch({ loading: true, error: '' })
    try {
      const deadline = Date.now() + 21000
      while (true) {
        const connection = await this.api.getConnectionStatus()
        if (serial !== this.serial || this.disposed) return
        if (connection.state === 'ready') break
        if (['failed','stopped'].includes(connection.state) || Date.now() > deadline) throw Error('백엔드 연결 실패')
        await new Promise(resolve => setTimeout(resolve, 200))
      }
      const baseQuery: NonNullable<BackendOperations['listJobs']['input']['query']> = { mode: f.mode, limit: 500, ...(f.start && { date_from: f.start.replaceAll('-', '') }), ...(f.end && { date_to: f.end.replaceAll('-', '') }), ...(f.module && { module_id: f.module }), ...(f.status && { status: f.status }) }
      // Calendar marks use the same module/status/mode, independently of the selected date range.
      const calendarQuery = { ...baseQuery }; delete calendarQuery.date_from; delete calendarQuery.date_to
      const scope = calendarScope(f)
      let historyItems: ApiJobListItem[] = [], calendarItems: ApiJobListItem[] | null = null, provisional = false, calendarError = ''
      for (const [index, query] of (f.start || f.end ? [baseQuery, calendarQuery] : [baseQuery]).entries()) {
        try {
          const items: ApiJobListItem[] = []
          const cursors = new Set<string>()
          let cursor: string | undefined
          while (true) {
            const response = await this.api.listJobs({ query: { ...query, ...(cursor && { cursor }) } })
            if (serial !== this.serial || this.disposed) return
            if (!response.ok) {
              if (index === 0 && cursor && !staleRetried && ['CURSOR_STALE','INVALID_CURSOR'].includes(response.error.code)) { this.patch({ notice: '목록 갱신 중', loading: false }); await this.read(true); return }
              throw Error(explainError(response.error, response.error.code === 'QUERY_BUDGET_EXCEEDED' ? '조회 범위 초과' : undefined, '이력 불러오기 실패'))
            }
            const page = response.data.page
            if (!Array.isArray(response.data.items) || response.data.items.some(job => !valid(job)) || !page || typeof page.provisional !== 'boolean' || ![page.next_cursor, page.previous_cursor].every(value => value === null || typeof value === 'string')) throw Error('응답 확인 실패')
            items.push(...response.data.items)
            if (index === 0) provisional ||= page.provisional
            const next = page.next_cursor
            if (!next) break
            if (cursors.has(next) || items.length > 5000) throw Error('응답 확인 실패')
            cursors.add(next); cursor = next
          }
          if (new Set(items.map(job => job.job_id)).size !== items.length) throw Error('응답 확인 실패')

          calendarItems = items
          if (index === 0) historyItems = items
        } catch (error) {
          if (index === 0) throw error
          if (serial !== this.serial || this.disposed) return
          calendarItems = null
          calendarError = scope === this.state.calendarScope && this.state.calendarDates.length
            ? '달력 갱신 실패'
            : '달력 불러오기 실패'
        }
      }
      const items = historyItems
      const page = { ...blankPage(), provisional }
      // Separate status queries keep an active job visible to admission checks even when the history filter hides it.
      const active: Awaited<ReturnType<Api['listJobs']>>[] = []
      for (const mode of ['full','process_index'] as const) {
        active.push(...await Promise.all((['queued','parsing','analyzing'] as const).map(status => this.api.listJobs({ query: { mode, status, limit: 10 } }))))
        if (serial !== this.serial || this.disposed) return
      }
      if (serial !== this.serial || this.disposed) return
      const knownActive = active.some(result => result.ok && Array.isArray(result.data.items) && result.data.items.some(job => valid(job) && activeJob(job)))
      const activeKnown = active.every(result => result.ok && Array.isArray(result.data.items) && result.data.items.every(valid))
      if (activeKnown && !knownActive) for (const [id, job] of observed) if (activeJob(job) && this.observed.get(id) === job) this.observed.delete(id)
      const queue=new Map<string,ApiJobListItem>()
      for(const response of active)if(response.ok)for(const job of response.data.items)if(valid(job)&&activeJob(job)){
        const live=this.observed.get(job.job_id)
        const current=live&&live!==observed.get(job.job_id)?live:job
        if(activeJob(current))queue.set(current.job_id,current)
      }
      for(const [id,live] of this.observed)if(live!==observed.get(id)){
        if(activeJob(live))queue.set(id,live);else queue.delete(id)
      }
      const previouslyActive = new Set([...this.state.activeRows, ...observed.values()].filter(activeJob).map(job => job.job_id))
      const newlyCompleted = items.filter(job => job.status === 'completed' && previouslyActive.has(job.job_id)).map(job => job.job_id)
      const freshCompleted = [...new Set([...newlyCompleted, ...this.state.freshCompleted])]
      const activeRows=activeKnown?[...queue.values()].sort(queueOrder):this.state.activeRows
      const rows = items.map(job => { const live = this.observed.get(job.job_id); return { id: job.job_id, job: live && live !== observed.get(job.job_id) ? live : job, error: '' } }).filter(row => matches(row.job, f))
      for (const job of items) if (this.observed.get(job.job_id) === observed.get(job.job_id)) this.observed.delete(job.job_id)
      const calendarDates = calendarItems === null
        ? scope === this.state.calendarScope ? this.state.calendarDates : []
        : [...new Set(calendarItems.map(job => {
        const live = this.observed.get(job.job_id)
        return live && live !== observed.get(job.job_id) ? live : job
      }).filter(job => !activeJob(job) && matches(job, { ...f, start: '', end: '' })).map(job => job.target_date))]
      const terminalCount = rows.filter(row => !activeJob(row.job)).length
      const pageCount = Math.max(1, Math.ceil(terminalCount / 10))
      this.patch({ calendarDates, calendarScope: scope, calendarError, activeRows, queueError: activeKnown?'':'진행·대기 확인 실패', cancelRequested: this.state.cancelRequested.filter(id=>activeRows.some(row=>row.job_id===id)), rows, freshCompleted, page, pageNumber: Math.min(this.state.pageNumber, pageCount), modules: this.modules(items), active: activeKnown ? knownActive : this.state.active || knownActive })
    } catch (error) { if (serial === this.serial && !this.disposed) this.patch({ error: error instanceof Error ? error.message : '목록 조회 실패', queueError:'진행·대기 확인 실패' }) }
    finally { if (serial === this.serial && !this.disposed) { this.patch({ loading: false }); this.schedule() } }
  }
  cancelBaselineWarning() { if (!this.state.deleting) this.patch({ baselineWarning: null }) }
  // detachBaselines: the user confirmed the warning; baselines keep their values, only this analysis's samples go (-372)
  async remove(id: string, detachBaselines = false): Promise<boolean> {
    if (this.disposed || this.state.deleting || this.state.cancelling || this.state.loading) return false
    const row = this.state.rows.find(row => row.id === id)
    if (!row) { this.patch({deleteError:'목록 변경, 새로고침 필요'}); return false }
    if (activeJob(row.job)) return false
    const serial = ++this.serial; this.clearTimer(); this.patch({ deleting: id, deleteError: '', notice: '', baselineWarning: null })
    try {
      const response = await this.api.deleteJob({ path: { job_id: id }, ...(detachBaselines && { query: { detach_baselines: true } }) })
      // The server deletion still affects other screens if this history view was closed meanwhile.
      if (response.ok && response.status === 204 && response.data === null) analysisDeleted(this.api, id)
      if (this.disposed || serial !== this.serial) return false
      if (!response.ok) {
        const details = response.error.details ?? []
        // The server reports every other reason first, so this one only needs the user's confirmation.
        if (!detachBaselines && response.error.code === 'RESOURCE_IN_USE' && details[0]?.reason === 'baseline_sample') {
          this.patch({ baselineWarning: { id, baselines: details.filter(detail => detail.field === 'baseline').map(detail => baselineLabel(detail.reason)).filter(Boolean) } })
          return false
        }
        const reasons: Record<string,string> = { job_executor: '실행기 정리', active_ai: 'AI 처리', export_lease: 'CSV 저장', baseline_sample: '정상 기준 학습 표본', baseline_evidence: '정상 기준 근거', profile_evidence: '프로파일 근거', ai_evidence: '다른 분석의 AI 근거', incident_evidence: '다른 사건의 근거' }
        const reason = details.map(detail => typeof detail.reason === 'string' ? reasons[detail.reason] : '').filter(Boolean).join(', ')
        throw Error(response.error.code === 'RESOURCE_IN_USE' ? `이 분석은 ${reason || '다른 데이터'}에서 사용 중이라 삭제 불가` : response.error.code === 'JOB_ACTIVE' ? '진행 중 삭제 불가' : response.status === 404 ? '이미 삭제된 분석' : '삭제 결과 확인 실패')
      }
      if (response.status !== 204 || response.data !== null) throw Error('삭제 응답 확인 실패')
      this.observed.delete(id); this.patch({ rows: this.state.rows.filter(row => row.id !== id), freshCompleted: this.state.freshCompleted.filter(value => value !== id), notice: '', deletedId: id, deleting: '' }); await this.refresh(); return true
    } catch (error) { if (!this.disposed && serial === this.serial) this.patch({ deleteError: error instanceof Error ? error.message : '삭제 실패' }); return false }
    finally { if (!this.disposed && (serial === this.serial || this.state.deleting === '')) { this.patch({ deleting: '' }); this.schedule() } }
  }
  async cancel(id: string): Promise<boolean> {
    if(this.disposed||this.state.cancelling||this.state.deleting||this.state.cancelRequested.includes(id))return false
    const row=this.state.activeRows.find(job=>job.job_id===id)
    if(!row||!activeJob(row))return false
    const serial=++this.serial;this.clearTimer();this.patch({cancelling:id,loading:false,queueError:''})
    try{
      const response=await this.api.cancelJob({path:{job_id:id}})
      if(this.disposed||serial!==this.serial)return false
      if(!response.ok)throw Error('취소 결과 확인 실패')
      const job=response.data
      if(!valid(job)||job.job_id!==id||job.module_id!==row.module_id||job.target_date!==row.target_date||job.mode!==row.mode)throw Error('취소 응답 확인 실패')
      this.observe(job)
      this.patch({cancelling:'',cancelRequested:activeJob(job)?[...this.state.cancelRequested,id]:this.state.cancelRequested.filter(value=>value!==id),notice:activeJob(job)?'취소 요청됨':''})
      await this.refresh();return true
    }catch(error){if(serial===this.serial&&!this.disposed)this.patch({queueError:error instanceof Error?error.message:'취소 요청 실패'});return false}
    finally{if(serial===this.serial&&!this.disposed){this.patch({cancelling:''});this.schedule()}}
  }
  hasActive() { return this.state.activeRows.some(activeJob) || this.state.active || [...this.observed.values()].some(activeJob) || this.state.rows.some(activeHistoryRow) }
  dispose = () => { this.disposed = true; this.serial++; this.clearTimer() }
}
