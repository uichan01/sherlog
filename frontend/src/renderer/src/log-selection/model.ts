import { moveMonth } from './calendar.ts'
import type { CalendarDay, DaySummary, LogSelection, LogSelectionAdapter, LogSelectionDraft, ModuleInfo, PathSource } from './types.ts'

export interface SelectionState {
  modules: ModuleInfo[]; moduleId: string; month: string; date: string
  dates: string[]
  days: CalendarDay[]; summary: DaySummary | null
  selectedPath: string; pathSource: PathSource
  registering: boolean; calendarLoading: boolean; summaryLoading: boolean
  registrationError: string; calendarError: string; summaryError: string
  dateNotice: string
}
export class SelectionModel {
  private state: SelectionState = {
    modules: [], moduleId: '', month: '2026-10', date: '', dates: [], days: [], summary: null,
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
      if(selected)await this.loadMonth()
      if(draft?.moduleId&&!restored&&request===this.registerRequest)this.patch({dateNotice:'보관한 모듈의 경로나 접근 상태가 달라졌어요. 모듈과 날짜를 다시 선택해 주세요.'})
    }catch(error){if(request===this.registerRequest)this.patch({registering:false,registrationError:error instanceof Error?error.message:'등록된 설정을 불러오지 못했어요.'})}
  }
  snapshot = (): SelectionState => this.state
  subscribe = (listener: () => void): (() => void) => { this.listeners.add(listener); return () => { this.listeners.delete(listener) } }
  private patch(change: Partial<SelectionState>) { this.state = { ...this.state, ...change }; this.listeners.forEach(listener => listener()) }
  private clearSummary() {
    this.summaryRequest++
    this.summaryAbort?.abort()
    this.patch({ summary: null, summaryError: '', summaryLoading: false })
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
      this.patch({ registering: false, registrationError: error instanceof Error ? error.message : '경로를 등록하지 못했어요.' })
    }
  }
  async loadMonth() {
    const request = ++this.calendarRequest
    this.calendarAbort?.abort()
    const abort = this.calendarAbort = new AbortController()
    this.patch({ days: [], calendarError: '', calendarLoading: true, dateNotice: '' })
    try {
      const days = await this.adapter.getMonth(this.state.moduleId, this.state.month, abort.signal)
      if (request !== this.calendarRequest) return
      const date = this.state.date
      const month=this.state.month.replace('-','')
      const dates=this.source==='backend'?this.state.dates.filter(value=>!value.startsWith(month)||days.some(day=>day.date===value&&day.hasLogs)):[]
      const available = Boolean(date && (date.startsWith(month)?days.some(day => day.date === date && day.hasLogs):dates.includes(date)))
      this.patch({ days, dates, calendarLoading: false, date: available ? date : dates[0]||'', dateNotice: date && !available ? '선택한 모듈에는 해당 날짜의 로그 폴더가 없어요. 다른 날짜를 선택해 주세요.' : '' })
      if (this.state.date) await this.loadSummary()
    } catch (error) {
      if (request === this.calendarRequest) this.patch({ calendarError: this.source==='backend'&&error instanceof Error?error.message:'날짜 목록을 불러오지 못했어요.', calendarLoading: false })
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
    await this.loadMonth()
  }
  async chooseDate(date: string) {
    if (!this.state.days.some(day => day.date === date && day.hasLogs) || this.state.calendarLoading) return
    if(this.source==='backend'){
      const dates=this.state.dates.includes(date)?this.state.dates.filter(value=>value!==date):[...this.state.dates,date].sort()
      if(dates.length>10){this.patch({dateNotice:'날짜는 한 번에 최대 10개까지 선택할 수 있어요.'});return}
      this.clearSummary();this.patch({dates,date:dates.includes(date)?date:dates[0]||'',dateNotice:''})
    }else{this.clearSummary();this.patch({ date, dateNotice: '' })}
    await this.loadSummary()
  }
  async removeDate(date:string){
    if(this.source!=='backend'||this.state.calendarLoading)return
    const dates=this.state.dates.filter(value=>value!==date)
    this.clearSummary();this.patch({dates,date:this.state.date===date?dates[0]||'':this.state.date,dateNotice:''});await this.loadSummary()
  }
  async loadSummary(cursor?: string) {
    const { date, moduleId } = this.state
    if (!date || !moduleId) return
    this.clearSummary()
    const request = ++this.summaryRequest
    const abort = this.summaryAbort = new AbortController()
    this.patch({ summaryLoading: true })
    try {
      const summary = await this.adapter.getSummary(moduleId, date, abort.signal, cursor)
      if (request !== this.summaryRequest) return
      if (summary.date !== date || !Number.isSafeInteger(summary.file_count) || summary.file_count < 0) throw new Error('Mismatched summary')
      this.patch({ summary, summaryLoading: false })
    } catch (error) {
      if (request === this.summaryRequest) this.patch({ summaryError: this.source==='backend'&&error instanceof Error?error.message:'로그 요약을 불러오지 못했어요. 다시 조회해 주세요.', summaryLoading: false })
    }
  }
  blockedReason(): string {
    const state = this.state
    if (state.registering) return '저장된 모듈과 접근 상태를 확인하고 있어요.'
    if (state.registrationError) return '설정·접근 상태를 다시 조회해 주세요.'
    if (!state.modules.length) return this.source==='backend'?'분석 설정에서 모듈과 로그 경로를 등록해 주세요.':'먼저 로그 폴더를 등록해 주세요.'
    if (!state.moduleId) return '접근 가능한 모듈이 없어요. 경로와 권한을 확인해 주세요.'
    if (state.calendarLoading) return '로그가 있는 날짜를 조회하고 있어요.'
    if (state.calendarError) return '날짜 목록을 다시 조회해 주세요.'
    if (!state.date) return '로그가 있는 날짜를 선택해 주세요.'
    if (!state.modules.some(m => m.id === state.moduleId && m.access === 'available')) return '접근 가능한 모듈을 선택해 주세요.'
    if (state.summaryLoading) return '선택한 로그의 요약을 조회하고 있어요.'
    if (state.summaryError) return '로그 요약을 다시 조회해 주세요.'
    if (!state.summary?.file_count) return '분석할 로그 파일이 없어요.'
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
