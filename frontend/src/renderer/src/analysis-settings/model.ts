import type { DiscoveryRequest } from './moduleDiscovery.ts'
import type { SettingsDestination } from '../components/navigation.ts'
import type { FolderSelection } from '../../../shared/desktop.ts'
import type { PathCheck, SettingsAdapter, SettingsData, SettingsModule, SettingsSnapshot, SettingsDates } from './types.ts'

// 미리보기 API 연결판(-189)의 BE는 리눅스 컨테이너라 `/data/logs/...` 같은 서버 경로를 쓴다. Electron · 목업 빌드는 Windows 경로만.
const SERVER_PATHS = import.meta.env?.VITE_SHERLOG_API === '1'

export function pathProblem(path: string, optional = false, serverPaths = SERVER_PATHS): string {
  if (!path && optional) return ''
  if (!path.trim() || path.trim() !== path) return '앞뒤 공백 없는 절대 경로 필요'
  const value = path.replaceAll('/', '\\')
  const posix = serverPaths && /^\/[^/]/.test(path)
  if (!posix && (value.startsWith('\\\\?\\') || value.startsWith('\\\\.\\') || (!/^[a-z]:\\/i.test(value) && !/^\\\\[^\\@:\s]+\\[^\\:\s]+/.test(value)))) return serverPaths ? '/로 시작하는 서버 절대 경로 필요' : 'Windows 로컬 또는 UNC 절대 경로 필요'
  if (value.split('\\').some(part => part === '..' || part === '.') || /[<>"|?*\x00-\x1f]/.test(value) || value.slice(2).includes(':')) return '상위 이동·장치 경로·사용할 수 없는 문자 불가'
  if ((value.match(/\{날짜\}/g) || []).length !== 1 || /[{}]/.test(value.replace('{날짜}', ''))) return '{날짜} 자리는 정확히 하나'
  return ''
}
export function inferTemplate(path: string): string {
  const value = path.replaceAll('/', '\\'), pieces = value.split('\\')
  const dates = pieces.filter(part => /^\d{8}$/.test(part) && new Date(Date.UTC(Number(part.slice(0,4)), Number(part.slice(4,6))-1, Number(part.slice(6)))).toISOString().slice(0,10).replaceAll('-','') === part)
  if (dates.length !== 1) throw Error('YYYYMMDD 날짜 폴더가 정확히 하나 든 폴더 선택 필요')
  const template = pieces.map(part => part === dates[0] ? '{날짜}' : part).join('\\')
  if (pathProblem(template)) throw Error(pathProblem(template))
  return template
}
export function alarmFileProblem(path: string): string {
  const problem = pathProblem(path, true)
  if (problem || !path) return problem
  return /\.(log|txt)$/i.test(path) ? '' : '알람 로그 파일은 .log 또는 .txt'
}
export function inferAlarmTemplate(path: string): string {
  const normalized=path.replaceAll('/','\\'), parts=normalized.split('\\')
  const candidates=parts.map((part,index)=>({index,match:part.match(/^(\d{8})(\.(?:log|txt))?$/i)})).filter(row=>row.match)
  if(candidates.length!==1)throw Error('날짜(YYYYMMDD)가 한 번 든 알람 로그 파일 선택 필요')
  const candidate=candidates[0],date=candidate.match![1]
  if(new Date(Date.UTC(Number(date.slice(0,4)),Number(date.slice(4,6))-1,Number(date.slice(6)))).toISOString().slice(0,10).replaceAll('-','')!==date)throw Error('알람 파일 날짜 확인 필요')
  parts[candidate.index]=`{날짜}${candidate.match![2]||''}`
  const value=parts.join(/^\/[^/]/.test(path)?'/':'\\'),problem=alarmFileProblem(value)
  if(problem)throw Error(problem)
  return value
}
// -315: 폴더 선택과 파일 지정은 같은 틀을 만든다. 화면에 파일 이름 규칙(`{날짜}.log`)을 보여 둘의 차이를 알게 한다
export const alarmFileRule = (template: string) => { const leaf = template.split(/[\\/]/).at(-1) || ''; return leaf.includes('{날짜}') ? leaf : template }
export function checkPeriod(days: string[]): string {
  const sorted=[...new Set(days)].sort()
  if(!sorted.length)return '—'
  const display=(day:string)=>`${day.slice(4,6)}/${day.slice(6)}`
  return sorted.length===1?display(sorted[0]):`${display(sorted[0])}–${display(sorted[sorted.length-1])}`
}
export function settingsProblems(data: SettingsData, allowEmpty = false): string[] {
  const issues: string[] = []
  if ((!allowEmpty && !data.modules.length) || data.modules.length > 50) issues.push('모듈은 1~50개')
  const names = data.modules.map(row => row.name.toLowerCase())
  if (new Set(data.modules.map(row => row.id)).size !== data.modules.length || (!allowEmpty && new Set(names).size !== names.length) || data.modules.some(row => !row.id.trim() || !row.name.trim() || row.name.trim() !== row.name || row.name.toLowerCase() === 'alarm')) issues.push('모듈 이름: 공백·중복·예약어 alarm 불가')
  if(allowEmpty){
    const seen=new Set<string>()
    for(const row of data.modules){
      if(!row.equipmentId?.trim()||row.equipmentId.trim()!==row.equipmentId)issues.push('설비 식별번호: 앞뒤 공백 없이 입력')
      for(const name of [row.name,...(row.aliases??[])]){
        const key=JSON.stringify([row.equipmentId,name])
        if(!name.trim()||name.trim()!==name||/[\x00-\x1f]/.test(name)||seen.has(key))issues.push('같은 설비 안 PM 이름·별칭 중복 또는 형식 오류')
        seen.add(key)
      }
    }
    for(const [equipment,root] of Object.entries(data.alarmRoots??{})){
      if(!data.modules.some(row=>row.equipmentId===equipment))issues.push('알람 경로의 설비 확인 필요')
      if(pathProblem(root.path_template))issues.push(equipment+': 알람 경로 확인 필요')
    }
  }
  for (const row of data.modules) { const issue = pathProblem(row.pathTemplate); if (issue) issues.push(`${row.name || '새 모듈'}: ${issue}`) }
  for (const row of data.modules) { const issue = row.alarmRoot?.path_template ? alarmFileProblem(row.alarmRoot.path_template) : ''; if (issue) issues.push(`${row.name || '새 모듈'} 알람: ${issue}`) }
  const alarm = allowEmpty ? pathProblem(data.alarmFileTemplate,true) : alarmFileProblem(data.alarmFileTemplate); if (alarm) issues.push(`알람 파일: ${alarm}`)
  if (data.defaultModule && !data.modules.some(row => row.id === data.defaultModule)) issues.push('처음 고를 모듈 다시 선택 필요')
  if (!Number.isFinite(data.missingEndMinutes) || data.missingEndMinutes <= 0) issues.push('끝 기록 없음 판정 공백: 0보다 큰 분')
  if (!Number.isFinite(data.deviationPercent) || data.deviationPercent < 0 || data.deviationPercent > 100) issues.push('정상 기준 허용 편차: 0~100%')
  if (!Number.isSafeInteger(data.maxEvidenceLines) || data.maxEvidenceLines < 1 || data.maxEvidenceLines > 1000) issues.push('AI에 보낼 최대 근거 줄 수: 1~1000 정수')
  if (!Number.isSafeInteger(data.retentionCount) || data.retentionCount < 1) issues.push('보관할 분석 결과 수: 1 이상 정수')
  if (typeof data.aiEnabled !== 'boolean' || typeof data.rememberLast !== 'boolean') issues.push('사용 여부 확인 필요')
  return issues
}
interface State {
  datesMonth:string;dates:Record<string,SettingsDates|undefined>
  loaded: boolean; loading: boolean; conflict: boolean; saved: SettingsSnapshot; draft: SettingsData; saving: boolean; picking: string; notice: string; error: string
  checks: Record<string, PathCheck | undefined>; checking: Record<string, boolean>; checkErrors: Record<string,string>; leaveRequested: boolean; leaveTarget: SettingsDestination
}
export class SettingsModel {
  private state: State
  private listeners = new Set<() => void>()
  private adapter: SettingsAdapter
  private generation = 0
  private loadAbort?: AbortController
  private saveAbort?: AbortController
  private checkAbort = new Map<string,AbortController>()
  private checkSerial = new Map<string,number>()
  private dateAbort=new Map<string,AbortController>()
  private dateSerial=new Map<string,number>()
  constructor(adapter: SettingsAdapter, initial: SettingsData) { this.adapter = adapter; const now=new Date();this.state = {datesMonth:`${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,'0')}`,dates:{}, loaded:!adapter.load,loading:false,conflict:false,saved: { version:1, source:adapter.source, revision:0, data:structuredClone(initial) }, draft:structuredClone(initial), saving:false, picking:'', notice:'', error:'', checks:{}, checking:{}, checkErrors:{}, leaveRequested:false,leaveTarget:'home' } }
  get source() { return this.adapter.source }
  get discoveryAvailable() { return Boolean(this.adapter.discoverModules) }
  discoverModules = async (input:DiscoveryRequest,signal:AbortSignal) => { if(!this.adapter.discoverModules)throw Error('모듈 탐색 API 미연결');return this.adapter.discoverModules(input,signal) }
  inferPathTemplate = async (pm: string, path: string, date: string, signal: AbortSignal) => {
    if(this.source!=='backend'||!this.adapter.inferPathTemplate)throw Error('날짜 경로 추론 API 미연결')
    return this.adapter.inferPathTemplate(pm,path,date,signal)
  }
  pmCandidates = async (path:string,date:string,signal:AbortSignal) => {
    if(!this.adapter.pmCandidates)throw Error('PM 이름 후보 API 미연결')
    return this.adapter.pmCandidates(path,date,signal)
  }
  problems(data = this.state.draft) { return settingsProblems(data,this.source==='backend') }
  async load() {
    if(!this.adapter.load||this.state.saving||this.state.picking)return
    this.clearDates();this.loadAbort?.abort();this.checkAbort.forEach(value=>value.abort());const generation=++this.generation,signal=(this.loadAbort=new AbortController()).signal
    this.patch({loading:true,error:'',notice:'',checks:{},checking:{},checkErrors:{}})
    try { const result=await this.adapter.load(signal);if(generation!==this.generation)return
      if(result.source!==this.source||result.version!==1||!Number.isSafeInteger(result.revision)||result.revision<1||this.problems(result.data).length)throw Error('설정 응답 형식 오류')
      this.patch({saved:structuredClone(result),draft:structuredClone(result.data),loaded:true,loading:false,conflict:false,notice:''})
      void this.refreshChecks()
    }catch(error){if(generation===this.generation)this.patch({loading:false,error:error instanceof Error?error.message:'설정 불러오기 실패'})}
  }
  // -315: the connection column is checked on its own after load and every save, not only on the row's refresh button.
  // One request at a time, one run at a time: the BE runs at most 2 path scans at once (CatalogRunner), so a burst would
  // make the next 모듈 추가 discovery BUSY. A newer run waits for the older one, which stops at its next module.
  private refreshSerial=0
  private refreshChain=Promise.resolve()
  // -341: the generation is taken when a run is asked for, so a run still queued when the dialog closes (dispose) never starts.
  private refreshChecks(){const serial=++this.refreshSerial,generation=this.generation;this.refreshChain=this.refreshChain.then(()=>this.runChecks(serial,generation)).catch(()=>undefined);return this.refreshChain}
  private async runChecks(serial:number,generation:number){
    for(const row of [...this.state.draft.modules]){
      if(serial!==this.refreshSerial||generation!==this.generation)return
      if(this.state.checking[row.id]||pathProblem(row.pathTemplate))continue
      if(!this.state.checks[row.id])await this.check(row.id)
      // a save clears every module's log days; read them again even when the connection result is still valid
      if(this.source==='backend'&&serial===this.refreshSerial&&generation===this.generation&&!this.state.dates[row.id])await this.dates(row.id)
    }
  }
  snapshot = () => this.state
  subscribe = (listener: () => void) => { this.listeners.add(listener); return () => { this.listeners.delete(listener) } }
  private patch(change: Partial<State>) { this.state = { ...this.state, ...change }; this.listeners.forEach(listener => listener()) }
  dirty() { return JSON.stringify(this.state.draft) !== JSON.stringify(this.state.saved.data) }
  busy() { return this.state.loading || !this.state.loaded || this.state.saving || Boolean(this.state.picking) }
  capture(): SettingsSnapshot { return structuredClone(this.state.saved) }
  private invalidate(id: string) { this.dateSerial.set(id,(this.dateSerial.get(id)||0)+1);this.dateAbort.get(id)?.abort();this.patch({dates:{...this.state.dates,[id]:undefined}});this.checkSerial.set(id, (this.checkSerial.get(id)||0)+1); this.checkAbort.get(id)?.abort(); this.patch({ checks:{...this.state.checks,[id]:undefined}, checking:{...this.state.checking,[id]:false}, checkErrors:{...this.state.checkErrors,[id]:''} }) }
  private clearDates(){this.dateAbort.forEach(controller=>controller.abort());this.dateSerial.forEach((serial,id)=>this.dateSerial.set(id,serial+1));this.patch({dates:{}})}
  setDatesMonth(month:string){if(this.busy()||!/^\d{4}-(0[1-9]|1[0-2])$/.test(month)||month.startsWith('0000'))return;this.clearDates();this.patch({datesMonth:month})}
  async dates(id:string,cursor?:string){
    const module=this.state.draft.modules.find(row=>row.id===id);if(!module||this.busy()||!this.adapter.dates||this.state.dates[id]?.loading)return
    let month=this.state.datesMonth;const serial=(this.dateSerial.get(id)||0)+1,generation=this.generation
    this.dateSerial.set(id,serial);this.dateAbort.get(id)?.abort();const signal=(new AbortController());this.dateAbort.set(id,signal)
    const update=(read:SettingsDates)=>this.patch({dates:{...this.state.dates,[id]:read}})
    update({month,page:null,loading:true,error:''})
    try{let page=await this.adapter.dates(structuredClone(module),month,cursor,signal.signal);if(generation!==this.generation||serial!==this.dateSerial.get(id))return
      // 이번 달에 로그가 없으면 로그가 있는 최근 달을 보인다(11-05 점검: 10월 로그만 있으면 '—')
      // shortcut: 12개월 전까지만 찾는다, 더 오래된 로그만 있는 설비가 나오면 BE에 최근 날짜 조회를 더한다
      for(let back=1;!cursor&&!page.items.length&&back<=12;back++){
        const [y,m]=this.state.datesMonth.split('-').map(Number),d=new Date(Date.UTC(y,m-1-back,1))
        month=`${d.getUTCFullYear()}-${String(d.getUTCMonth()+1).padStart(2,'0')}`
        page=await this.adapter.dates(structuredClone(module),month,undefined,signal.signal);if(generation!==this.generation||serial!==this.dateSerial.get(id))return
      }
      if(new Set(page.items.map(row=>row.date)).size!==page.items.length||page.items.some(row=>!/^\d{8}$/.test(row.date)||!row.date.startsWith(month.replace('-',''))||new Date(`${row.date.slice(0,4)}-${row.date.slice(4,6)}-${row.date.slice(6)}T00:00:00Z`).toISOString().slice(0,10).replaceAll('-','')!==row.date))throw Error('다른 달이거나 올바르지 않은 날짜 응답')
      update({month,page:structuredClone(page),loading:false,error:''})
    }catch(error){if(generation===this.generation&&serial===this.dateSerial.get(id))update({month,page:null,loading:false,error:error instanceof Error?error.message:'날짜 조회 실패'})}
  }
  editModule(id: string, values: Partial<Omit<SettingsModule,'id'>>) {
    if (this.busy()) return
    const old=this.state.saved.data.modules.find(row=>row.id===id)
    if(this.source==='backend'&&old&&values.equipmentId!==undefined&&old.equipmentId!==values.equipmentId)return
    this.invalidate(id)
    this.patch({ draft:{...this.state.draft,modules:this.state.draft.modules.map(row => row.id === id ? {...row,...values} : row)}, notice:'', error:'' })
  }
  edit<K extends Exclude<keyof SettingsData,'modules'>>(key: K, value: SettingsData[K]) { if (!this.busy()) this.patch({ draft:{...this.state.draft,[key]:value}, notice:'',error:'' }) }
  // -328: the AI tab toggle saves at once; it refuses while other edits are unsaved so it never saves them silently
  async setAiEnabled(on: boolean): Promise<boolean> {
    if (this.busy() || this.dirty() || this.state.conflict || this.state.draft.aiEnabled === on) return false
    this.edit('aiEnabled', on)
    return this.save(on ? 'AI 사용 켬 · 저장됨' : 'AI 사용 끔 · 저장됨')
  }
  addModule(values: Omit<SettingsModule,'id'> = {name:'',pathTemplate:''}): string { if (this.busy() || this.state.draft.modules.length >= 50) return ''; const id=`custom-${crypto.randomUUID()}`; this.patch({draft:{...this.state.draft,modules:[...this.state.draft.modules,{id,...values}]},notice:''}); return id }
  async registerModule(values: Omit<SettingsModule,'id'>): Promise<boolean> { return this.registerModules([values]) }
  async registerModules(values: Omit<SettingsModule,'id'>[]): Promise<boolean> {
    if (this.busy() || this.state.conflict) return false
    values = values.map(value=>({...value,sourceType:value.sourceType ?? 'REAL',maskingScope:value.maskingScope?.trim() ?? ''}))
    // -315: built on the draft, so pending edits are saved with the new modules instead of blocking 모듈 추가
    const data = structuredClone(this.state.draft)
    if(!values.length)return false
    data.modules.push(...values.map(value=>({id:`custom-${crypto.randomUUID()}`,...value})))
    const issues = this.problems(data)
    if (issues.length) { this.patch({ error: issues[0] }); return false }
    const revision = this.state.saved.revision, generation = this.generation
    const signal = (this.saveAbort = new AbortController()).signal
    this.patch({ saving: true, error: '', notice: '' })
    try {
      const result = await this.adapter.save(data, revision, signal)
      if (generation !== this.generation) return false
      if (result.source !== this.source || result.version !== 1 || result.revision !== revision + 1 || this.problems(result.data).length || result.data.modules.length!==data.modules.length || new Set(result.data.modules.map(row=>row.id)).size!==result.data.modules.length || values.some(value=>!result.data.modules.some(row=>row.equipmentId===value.equipmentId && row.name===value.name && row.pathTemplate===value.pathTemplate && row.sourceType===value.sourceType && row.maskingScope===value.maskingScope && JSON.stringify(row.aliases||[])===JSON.stringify(value.aliases||[])))) throw Error('모듈 등록 응답 확인 실패 · 최신 목록 다시 조회 필요')
      this.clearDates()
      this.patch({ saved: structuredClone(result), draft: structuredClone(result.data), saving: false, notice: `모듈 ${values.length}개 등록 · 저장됨` })
      void this.refreshChecks()
      return true
    } catch (error) {
      if (generation === this.generation) this.patch({ saving: false, conflict: Boolean(error && typeof error === 'object' && 'conflict' in error && error.conflict), error: error instanceof Error ? error.message : '모듈 등록 실패 · 입력 확인 후 다시 시도' })
      return false
    }
  }
  // -315: removing or editing a module saves at once; the draft keeps the change if the save fails
  async removeModule(id: string) {
    if (this.busy() || this.state.draft.modules.length <= 1) return false
    this.invalidate(id)
    this.patch({draft:{...this.state.draft,modules:this.state.draft.modules.filter(row=>row.id!==id),alarmRoots:Object.fromEntries(Object.entries(this.state.draft.alarmRoots??{}).filter(([equipment])=>this.state.draft.modules.some(row=>row.id!==id&&row.equipmentId===equipment))),defaultModule:this.state.draft.defaultModule===id?'':this.state.draft.defaultModule},notice:''})
    return this.save('모듈 삭제 · 저장됨')
  }
  async updateModule(id: string, values: Partial<Omit<SettingsModule,'id'>>) {
    if (this.busy() || !this.state.draft.modules.some(row=>row.id===id)) return false
    this.editModule(id, values)
    if (!this.dirty()) { void this.refreshChecks(); return true }  // nothing changed: editModule only cleared the row's check
    return this.save('모듈 수정 · 저장됨')
  }
  async pick(id: string, choose: () => Promise<FolderSelection>, browserMock = false, onTemplate?: (value: string) => void) {
    if (this.busy() || (!onTemplate && !this.state.draft.modules.some(row=>row.id===id))) return
    const generation=this.generation;this.patch({picking:id,error:'',notice:''})
    try {
      const selected=await choose()
      if(generation!==this.generation)return
      if(selected.status==='cancelled'){this.patch({notice:'폴더 선택 취소 · 기존 경로 유지'});return}
      if(selected.status==='error')throw Error(selected.message)
      const path=browserMock?'C:\\SHERLOG_DEMO\\20261014\\Module1':selected.path
      const template=inferTemplate(path)
      this.patch({picking:''});if(onTemplate)onTemplate(template);else this.editModule(id,{pathTemplate:template})
      this.patch({notice:browserMock?'브라우저 목업 경로 · 실제 폴더 아님':'선택 경로의 날짜 자리만 {날짜}로 바꿈 · 접근 권한·파일 존재는 저장 뒤 확인'})
    } catch(error){if(generation===this.generation)this.patch({error:error instanceof Error?error.message:'폴더 선택 실패'})}
    finally{if(generation===this.generation)this.patch({picking:''})}
  }
  async pickAlarm(choose: () => Promise<FolderSelection>, browserMock = false, equipmentId?: string) {
    if(this.busy()||(equipmentId&&!this.state.draft.modules.some(row=>row.equipmentId===equipmentId)))return
    const generation=this.generation;this.patch({picking:'alarm-file',notice:'',error:''})
    try{
      const selected=await choose()
      if(generation!==this.generation)return
      if(selected.status==='cancelled'){this.patch({notice:'알람 파일 선택 취소 · 기존 경로 유지'});return}
      if(selected.status==='error')throw Error(selected.message)
      const value=inferAlarmTemplate(browserMock?'D:\\SCAMS\\Alarm\\20261014.log':selected.path)
      this.patch({picking:''});if(equipmentId){const old=this.state.draft.alarmRoots?.[equipmentId];this.edit('alarmRoots',{...this.state.draft.alarmRoots,[equipmentId]:{path_template:value,source_type:old?.source_type ?? 'REAL',masking_scope:old?.masking_scope ?? ''}})}else this.edit('alarmFileTemplate',value)
      this.patch({notice:browserMock?'브라우저 목업 알람 파일 경로 · 실제 파일 아님':'알람 파일 경로만 선택 · 파일 내용·접근 권한 미확인'})
    }catch(error){if(generation===this.generation)this.patch({error:error instanceof Error?error.message:'알람 파일 선택 실패'})}
    finally{if(generation===this.generation)this.patch({picking:''})}
  }
  // -234: 알람 로그는 PM(모듈)마다. 폴더를 고르면 그 안의 날짜 파일 `YYYYMMDD.log`, 파일을 고르면 그 이름의 날짜 자리를 쓴다
  // -315: 고르면 바로 저장한다(모듈 표와 같은 규칙)
  async pickModuleAlarm(id: string, choose: () => Promise<FolderSelection>, folder: boolean) {
    const module=this.state.draft.modules.find(row=>row.id===id)
    if(this.busy()||!module)return
    const generation=this.generation;this.patch({picking:`alarm:${id}`,notice:'',error:''})
    try{
      const selected=await choose()
      if(generation!==this.generation)return
      if(selected.status==='cancelled'){this.patch({notice:'선택 취소 · 기존 알람 경로 유지'});return}
      if(selected.status==='error')throw Error(selected.message)
      const path=selected.path.replace(/[\\/]+$/,''),slash=path.includes('/')&&!path.includes('\\')?'/':'\\'
      const value=folder?`${path}${slash}{날짜}.log`:inferAlarmTemplate(path),problem=alarmFileProblem(value)
      if(problem)throw Error(problem)
      this.patch({picking:''})  // editModule refuses while busy
      this.editModule(id,{alarmRoot:{path_template:value,source_type:module.alarmRoot?.source_type??'REAL',masking_scope:module.alarmRoot?.masking_scope??''}})
      if(this.dirty())await this.save(`알람 경로 저장 · 파일 이름 규칙 ${alarmFileRule(value)}`)
      else{this.patch({notice:'같은 알람 경로 · 변경 없음'});void this.refreshChecks()}
    }catch(error){if(generation===this.generation)this.patch({error:error instanceof Error?error.message:'알람 경로 지정 실패'})}
    finally{if(generation===this.generation)this.patch({picking:''})}
  }
  async clearModuleAlarm(id: string) {
    if(this.busy()||!this.state.draft.modules.find(row=>row.id===id)?.alarmRoot)return false
    this.editModule(id,{alarmRoot:null})
    return this.save('알람 경로 지움 · 저장됨')
  }
  async check(id: string) {
    const module=this.state.draft.modules.find(row=>row.id===id)
    if(!module||this.busy()||this.state.checking[id]||pathProblem(module.pathTemplate))return
    const serial=(this.checkSerial.get(id)||0)+1;this.checkSerial.set(id,serial)
    this.checkAbort.get(id)?.abort();const signal=new AbortController();this.checkAbort.set(id,signal)
    const generation=this.generation;this.patch({checking:{...this.state.checking,[id]:true},checkErrors:{...this.state.checkErrors,[id]:''}})
    try {
      const result=await this.adapter.check(structuredClone(module),signal.signal)
      if(generation!==this.generation||serial!==this.checkSerial.get(id))return
      if(result.source!==this.source||result.moduleId!==id||result.pathTemplate!==module.pathTemplate||!['available','denied','unknown','missing','error'].includes(result.status)||!Array.isArray(result.days)||result.days.some(day=>!/^\d{8}$/.test(day)))throw Error('Mismatched check')
      this.patch({checks:{...this.state.checks,[id]:structuredClone(result)},checking:{...this.state.checking,[id]:false}})
    }catch(error){if(generation===this.generation&&serial===this.checkSerial.get(id))this.patch({checking:{...this.state.checking,[id]:false},checkErrors:{...this.state.checkErrors,[id]:this.source==='backend'&&error instanceof Error?error.message:'목업 연결 확인 실패'}})}
  }
  async save(notice?: string): Promise<boolean> {
    if(this.busy()||this.state.conflict||!this.dirty())return false
    const issues=this.problems();if(issues.length){this.patch({error:issues[0]});return false}  // an immediate save must not fail silently
    this.clearDates();const data=structuredClone(this.state.draft),revision=this.state.saved.revision,generation=this.generation
    const signal=(this.saveAbort=new AbortController()).signal;this.patch({saving:true,error:'',notice:''})
    try {
      const result=await this.adapter.save(structuredClone(data),revision,signal)
      if(generation!==this.generation)return false
      if(result.source!==this.source||result.version!==1||result.revision!==revision+1||(this.source==='mock'&&JSON.stringify(result.data)!==JSON.stringify(data))||this.problems(result.data).length)throw Error('Mismatched save')
      this.patch({saved:structuredClone(result),draft:structuredClone(result.data),saving:false,notice:notice??(this.source==='backend'?'설정 저장됨 · 새 분석부터 적용':'목업 설정 저장됨 · 이번 세션만 · 실제 API·디스크 저장 없음')})
      void this.refreshChecks()
      return true
    }catch(error){if(generation===this.generation)this.patch({saving:false,conflict:Boolean(error && typeof error==='object' && 'conflict' in error && error.conflict),error:this.source==='backend'&&error instanceof Error?error.message:'목업 설정 저장 실패 · 편집 내용 유지'});return false}
  }
  discard() {
    if(this.busy())return
    this.clearDates();this.generation++;this.checkAbort.forEach(abort=>abort.abort());this.patch({draft:structuredClone(this.state.saved.data),checks:{},checking:{},checkErrors:{},notice:this.source==='backend'?'마지막 서버 저장값으로 되돌림':'마지막 세션 저장값으로 되돌림',error:'',leaveRequested:false})
  }
  requestLeave(target: SettingsDestination = 'home') { if(!this.state.loaded&&!this.state.loading)return true;if(this.busy())return false;if(this.dirty()){this.patch({leaveRequested:true,leaveTarget:target});return false}return true }
  cancelLeave() { this.patch({leaveRequested:false}) }
  dispose = () => {this.generation++;this.dateAbort.forEach(abort=>abort.abort());this.loadAbort?.abort();this.saveAbort?.abort();this.checkAbort.forEach(abort=>abort.abort())}
}
