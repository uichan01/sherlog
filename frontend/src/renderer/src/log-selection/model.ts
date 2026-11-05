import { formatDate, moveMonth } from './calendar.ts'
import type { CalendarDay, DaySummary, LogSelection, LogSelectionAdapter, LogSelectionDraft, ModuleInfo, PathSource } from './types.ts'

export interface SelectionState {
  modules: ModuleInfo[]; moduleId: string; month: string; date: string
  dates: string[]
  days: CalendarDay[]; summary: DaySummary | null
  counts: Record<string, number>  // file count of every selected date, loaded with the summary
  selectedPath: string; pathSource: PathSource
  registering: boolean; calendarLoading: boolean; summaryLoading: boolean
  registrationError: string; calendarError: string; summaryError: string
  dateNotice: string
}
export class SelectionModel {
  private state: SelectionState = {
    modules: [], moduleId: '', month: '2026-10', date: '', dates: [], days: [], summary: null, counts: {},
    selectedPath: '', pathSource: 'browser-mock', registering: false, calendarLoading: false,
    summaryLoading: false, registrationError: '', calendarError: '', summaryError: '', dateNotice: ''
  }
  private listeners = new Set<() => void>()
  private calendarRequest = 0
  private summaryRequest = 0
  private registerRequest = 0
  private calendarAbort?: AbortController
  private summaryAbort?: AbortController
  private registerAbort?: AbortController
  private adapter: LogSelectionAdapter
  private pendingDraft: LogSelectionDraft | null
  constructor(adapter: LogSelectionAdapter, draft?: LogSelectionDraft | null) {
    this.adapter = adapter
    this.pendingDraft = draft?.source === adapter.source ? structuredClone(draft) : null
  }
  get source() { return this.adapter.source }
  draft(): LogSelectionDraft {
    if (this.pendingDraft) return structuredClone(this.pendingDraft)
    const { modules, moduleId, month, date, dates, selectedPath, pathSource } = this.state
    return structuredClone({ source: this.source, modules, moduleId, month, date, dates, selectedPath, pathSource })
  }
  async loadRegistered() {
    if(!this.adapter.loadRegistered){
      const draft=this.pendingDraft
      if(draft){this.pendingDraft=null;this.patch({modules:structuredClone(draft.modules),moduleId:draft.moduleId,month:draft.month,date:draft.date,selectedPath:draft.selectedPath,pathSource:draft.pathSource})}
      if(this.state.modules.length){this.clearSummary();await this.loadMonth()}
      return
    }
    const request=++this.registerRequest;this.registerAbort?.abort();this.calendarAbort?.abort();this.calendarRequest++;this.clearSummary()
    const abort=this.registerAbort=new AbortController()
    const previous=this.draft()
    this.patch({modules:[],moduleId:'',date:'',dates:[],days:[],selectedPath:'',pathSource:'settings-api',registering:true,registrationError:'',calendarError:'',calendarLoading:false})
    try { const registration=await this.adapter.loadRegistered(abort.signal);if(request!==this.registerRequest)return
      const draft=this.pendingDraft||(previous.moduleId?previous:null), saved=draft?.modules.find(row=>row.id===draft.moduleId)
      const restored=draft&&registration.modules.find(row=>row.id===draft.moduleId&&row.access==='available'&&row.pathTemplate===saved?.pathTemplate)
      const selected=restored||registration.modules.find(row=>row.id===registration.defaultModuleId&&row.access==='available')||registration.modules.find(row=>row.access==='available')
      this.pendingDraft=null
      this.patch({modules:registration.modules,moduleId:selected?.id||'',month:draft?.month||registration.initialMonth,date:restored?draft!.date:'',dates:restored?[...new Set(draft!.dates||[draft!.date])].filter(Boolean).slice(0,10):[],registering:false})
      if(selected)await this.loadMonth(!restored)
      if(draft?.moduleId&&!restored&&request===this.registerRequest)this.patch({dateNotice:'보관한 모듈의 경로나 접근 상태 변경됨 · 모듈과 날짜 다시 선택'})
    }catch(error){if(request===this.registerRequest)this.patch({registering:false,registrationError:error instanceof Error?error.message:'등록된 설정 조회 실패'})}
  }
  snapshot = (): SelectionState => this.state
  subscribe = (listener: () => void): (() => void) => { this.listeners.add(listener); return () => { this.listeners.delete(listener) } }
  private patch(change: Partial<SelectionState>) { this.state = { ...this.state, ...change }; this.listeners.forEach(listener => listener()) }
  private clearSummary() {
    this.summaryRequest++
    this.summaryAbort?.abort()
    this.patch({ summary: null, counts: {}, summaryError: '', summaryLoading: false })
  }
  async registerPath(path: string, pathSource: PathSource) {
    const request = ++this.registerRequest
    this.registerAbort?.abort()
    const abort = this.registerAbort = new AbortController()
    this.patch({ selectedPath: path, pathSource, registering: true, registrationError: '' })
    try {
      const registration = await this.adapter.registerPath(path, abort.signal)
      if (request !== this.registerRequest) return
      this.clearSummary()
      this.patch({ modules: registration.modules, moduleId: registration.modules.find(m => m.access === 'available')?.id || '', month: registration.initialMonth, date: '', registering: false })
      await this.loadMonth()
    } catch (error) {
      if (request !== this.registerRequest) return
      this.patch({ registering: false, registrationError: error instanceof Error ? error.message : '경로 등록 실패' })
    }
  }
  // seek: when this month has no logs, open the latest earlier month that has some
  async loadMonth(seek = false) {
    const request = ++this.calendarRequest
    this.calendarAbort?.abort()
    const abort = this.calendarAbort = new AbortController()
    this.patch({ days: [], calendarError: '', calendarLoading: true, dateNotice: '' })
    try {
      const start = this.state.month
      let days = await this.adapter.getMonth(this.state.moduleId, start, abort.signal)
      // shortcut: looks back 12 months at most; an older last log keeps the starting month, add a latest-date API if that matters
      for (let back = 1; seek && back <= 12 && !days.some(day => day.hasLogs); back++) {
        if (request !== this.calendarRequest) return
        const earlier = moveMonth(start, -back), found = await this.adapter.getMonth(this.state.moduleId, earlier, abort.signal)
        if (request === this.calendarRequest && found.some(day => day.hasLogs)) { days = found; this.patch({ month: earlier }) }
      }
      if (request !== this.calendarRequest) return
      const date = this.state.date
      const month=this.state.month.replace('-','')
      const dates=this.source==='backend'?this.state.dates.filter(value=>!value.startsWith(month)||days.some(day=>day.date===value&&day.hasLogs)):[]
      const available = Boolean(date && (date.startsWith(month)?days.some(day => day.date === date && day.hasLogs):dates.includes(date)))
      this.patch({ days, dates, calendarLoading: false, date: available ? date : dates[0]||'', dateNotice: date && !available ? '선택한 모듈에 이 날짜의 로그 폴더 없음 · 다른 날짜 선택' : '' })
      if (this.state.date) await this.loadSummary()
    } catch (error) {
      if (request === this.calendarRequest) this.patch({ calendarError: this.source==='backend'&&error instanceof Error?error.message:'날짜 목록 조회 실패', calendarLoading: false })
    }
  }
  async changeMonth(delta: number) {
    this.clearSummary()
    this.patch({ month: moveMonth(this.state.month, delta), date: this.source==='backend'?this.state.date:'', dateNotice: '' })
    if (this.state.modules.length) await this.loadMonth()
  }
  async chooseModule(moduleId: string) {
    const module = this.state.modules.find(m => m.id === moduleId)
    if (!module || module.access !== 'available' || module.id === this.state.moduleId) return
    this.clearSummary()
    this.patch({ moduleId, ...(this.source==='backend'?{dates:[],date:''}:{}) })
    await this.loadMonth(this.source==='backend')
  }
  async chooseDate(date: string) {
    if (!this.state.days.some(day => day.date === date && day.hasLogs) || this.state.calendarLoading) return
    if(this.source==='backend'){
      const dates=this.state.dates.includes(date)?this.state.dates.filter(value=>value!==date):[...this.state.dates,date].sort()
      if(dates.length>10){this.patch({dateNotice:'날짜는 최대 10개'});return}
      this.clearSummary();this.patch({dates,date:dates.includes(date)?date:dates[0]||'',dateNotice:''})
    }else{this.clearSummary();this.patch({ date, dateNotice: '' })}
    await this.loadSummary()
  }
  async removeDate(date:string){
    if(this.source!=='backend'||this.state.calendarLoading)return
    const dates=this.state.dates.filter(value=>value!==date)
    this.clearSummary();this.patch({dates,date:this.state.date===date?dates[0]||'':this.state.date,dateNotice:''});await this.loadSummary()
  }
  // The previewed date first, then every other selected date: each becomes its own analysis, so each needs files.
  async loadSummary() {
    const { date, moduleId } = this.state
    if (!date || !moduleId) return
    this.clearSummary()
    const request = ++this.summaryRequest
    const abort = this.summaryAbort = new AbortController()
    this.patch({ summaryLoading: true })
    let current = date
    try {
      const counts: Record<string, number> = {}
      let summary: DaySummary | null = null
      for (const value of [date, ...this.state.dates.filter(item => item !== date)]) {
        current = value
        const day = await this.adapter.getSummary(moduleId, value, abort.signal)
        if (request !== this.summaryRequest) return
        if (day.date !== value || !Number.isSafeInteger(day.file_count) || day.file_count < 0) throw new Error('Mismatched summary')
        counts[value] = day.file_count; summary ??= day
      }
      this.patch({ summary, counts, summaryLoading: false })
    } catch (error) {
      const message = this.source==='backend'&&error instanceof Error?error.message:'로그 요약 조회 실패 · 다시 조회'
      if (request === this.summaryRequest) this.patch({ summaryError: current === date ? message : `${formatDate(current)}: ${message}`, summaryLoading: false })
    }
  }
  blockedReason(): string {
    const state = this.state
    if (state.registering) return '저장된 모듈과 접근 상태 확인 중'
    if (state.registrationError) return '설정·접근 상태 다시 조회 필요'
    if (!state.modules.length) return this.source==='backend'?'분석 설정에서 모듈과 로그 경로 등록 필요':'로그 폴더 등록 필요'
    if (!state.moduleId) return '접근 가능한 모듈 없음 · 경로와 권한 확인'
    if (state.calendarLoading) return '로그가 있는 날짜 조회 중'
    if (state.calendarError) return '날짜 목록 다시 조회 필요'
    if (!state.date) return '로그가 있는 날짜 선택 필요'
    if (!state.modules.some(m => m.id === state.moduleId && m.access === 'available')) return '접근 가능한 모듈 선택 필요'
    if (state.summaryLoading) return '날짜별 파일 수 조회 중'
    if (state.summaryError) return '날짜별 파일 수 다시 조회 필요'
    const empty = [state.date, ...state.dates].find(value => !state.counts[value])
    if (!state.summary?.file_count || empty) return `${formatDate(empty || state.date)}: 분석할 로그 파일 없음`
    return ''
  }
  selection(): LogSelection | null {
    if (this.blockedReason()) return null
    const { date, moduleId, pathSource, summary, modules } = this.state
    const module = modules.find(m => m.id === moduleId)!
    return { version: 1, date, ...(this.source==='backend'?{dates:[...this.state.dates]}:{}), moduleId, resolvedPath: module.pathTemplate.replaceAll('{날짜}', date), pathSource: this.source==='backend'?'settings-api':moduleId === 'module1' ? pathSource : 'fixture', dataSource: this.source, selectionRule: 'process-start-date', summary: structuredClone(summary!) }
  }
  dispose = () => {
    this.calendarRequest++; this.summaryRequest++; this.registerRequest++
    this.calendarAbort?.abort(); this.summaryAbort?.abort(); this.registerAbort?.abort()
  }
}
