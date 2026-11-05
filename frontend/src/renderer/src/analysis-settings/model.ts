import type { DiscoveryRequest } from './moduleDiscovery.ts'
import type { SettingsDestination } from '../components/navigation.ts'
import type { FolderSelection } from '../../../shared/desktop.ts'
import type { PathCheck, SettingsAdapter, SettingsData, SettingsModule, SettingsSnapshot, SettingsDates } from './types.ts'

// 미리보기 API 연결판(-189)의 BE는 리눅스 컨테이너라 `/data/logs/...` 같은 서버 경로를 쓴다. Electron · 목업 빌드는 Windows 경로만.
const SERVER_PATHS = import.meta.env?.VITE_SHERLOG_API === '1'

export function pathProblem(path: string, optional = false, serverPaths = SERVER_PATHS): string {
  if (!path && optional) return ''
  if (!path.trim() || path.trim() !== path) return '앞뒤 공백 없는 절대 경로를 입력해 주세요.'
  const value = path.replaceAll('/', '\\')
  const posix = serverPaths && /^\/[^/]/.test(path)
  if (!posix && (value.startsWith('\\\\?\\') || value.startsWith('\\\\.\\') || (!/^[a-z]:\\/i.test(value) && !/^\\\\[^\\@:\s]+\\[^\\:\s]+/.test(value)))) return serverPaths ? '/로 시작하는 서버 절대 경로가 필요해요.' : 'Windows 로컬 또는 UNC 절대 경로가 필요해요.'
  if (value.split('\\').some(part => part === '..' || part === '.') || /[<>"|?*\x00-\x1f]/.test(value) || value.slice(2).includes(':')) return '상위 이동·장치 경로·사용할 수 없는 문자는 넣을 수 없어요.'
  if ((value.match(/\{날짜\}/g) || []).length !== 1 || /[{}]/.test(value.replace('{날짜}', ''))) return '{날짜} 자리를 정확히 하나 넣어 주세요.'
  return ''
}
export function inferTemplate(path: string): string {
  const value = path.replaceAll('/', '\\'), pieces = value.split('\\')
  const dates = pieces.filter(part => /^\d{8}$/.test(part) && new Date(Date.UTC(Number(part.slice(0,4)), Number(part.slice(4,6))-1, Number(part.slice(6)))).toISOString().slice(0,10).replaceAll('-','') === part)
  if (dates.length !== 1) throw Error('YYYYMMDD 날짜 폴더가 정확히 하나 있는 폴더를 골라 주세요.')
  const template = pieces.map(part => part === dates[0] ? '{날짜}' : part).join('\\')
  if (pathProblem(template)) throw Error(pathProblem(template))
  return template
}
export function alarmFileProblem(path: string): string {
  const problem = pathProblem(path, true)
  if (problem || !path) return problem
  return /\.(log|txt)$/i.test(path) ? '' : '알람 로그 파일은 .log 또는 .txt 경로로 지정해 주세요.'
}
export function inferAlarmTemplate(path: string): string {
  const normalized=path.replaceAll('/','\\'), parts=normalized.split('\\')
  const candidates=parts.map((part,index)=>({index,match:part.match(/^(\d{8})(\.(?:log|txt))?$/i)})).filter(row=>row.match)
  if(candidates.length!==1)throw Error('날짜(YYYYMMDD)가 한 번 포함된 알람 로그 파일을 골라 주세요.')
  const candidate=candidates[0],date=candidate.match![1]
  if(new Date(Date.UTC(Number(date.slice(0,4)),Number(date.slice(4,6))-1,Number(date.slice(6)))).toISOString().slice(0,10).replaceAll('-','')!==date)throw Error('알람 파일의 날짜를 확인해 주세요.')
  parts[candidate.index]=`{날짜}${candidate.match![2]||''}`
  const value=parts.join(/^\/[^/]/.test(path)?'/':'\\'),problem=alarmFileProblem(value)
  if(problem)throw Error(problem)
  return value
}
export function checkPeriod(days: string[]): string {
  const sorted=[...new Set(days)].sort()
  if(!sorted.length)return '—'
  const display=(day:string)=>`${day.slice(4,6)}/${day.slice(6)}`
  return sorted.length===1?display(sorted[0]):`${display(sorted[0])}–${display(sorted[sorted.length-1])}`
}
export function settingsProblems(data: SettingsData, allowEmpty = false): string[] {
  const issues: string[] = []
  if ((!allowEmpty && !data.modules.length) || data.modules.length > 50) issues.push('모듈은 1~50개로 유지해 주세요.')
  const names = data.modules.map(row => row.name.toLowerCase())
  if (new Set(data.modules.map(row => row.id)).size !== data.modules.length || (!allowEmpty && new Set(names).size !== names.length) || data.modules.some(row => !row.id.trim() || !row.name.trim() || row.name.trim() !== row.name || row.name.toLowerCase() === 'alarm')) issues.push('모듈 이름은 공백·중복·예약어 alarm 없이 입력해 주세요.')
  if(allowEmpty){
    const seen=new Set<string>()
    for(const row of data.modules){
      if(!row.equipmentId?.trim()||row.equipmentId.trim()!==row.equipmentId)issues.push('설비 식별번호를 앞뒤 공백 없이 입력해 주세요.')
      for(const name of [row.name,...(row.aliases??[])]){
        const key=JSON.stringify([row.equipmentId,name])
        if(!name.trim()||name.trim()!==name||/[\x00-\x1f]/.test(name)||seen.has(key))issues.push('같은 설비 안에서 PM 이름·별칭이 중복되었거나 올바르지 않아요.')
        seen.add(key)
      }
    }
    for(const [equipment,root] of Object.entries(data.alarmRoots??{})){
      if(!data.modules.some(row=>row.equipmentId===equipment))issues.push('알람 경로의 설비를 확인해 주세요.')
      if(pathProblem(root.path_template))issues.push(equipment+': 알람 경로를 확인해 주세요.')
    }
  }
  for (const row of data.modules) { const issue = pathProblem(row.pathTemplate); if (issue) issues.push(`${row.name || '새 모듈'}: ${issue}`) }
  for (const row of data.modules) { const issue = row.alarmRoot?.path_template ? alarmFileProblem(row.alarmRoot.path_template) : ''; if (issue) issues.push(`${row.name || '새 모듈'} 알람: ${issue}`) }
  const alarm = allowEmpty ? pathProblem(data.alarmFileTemplate,true) : alarmFileProblem(data.alarmFileTemplate); if (alarm) issues.push(`알람 파일: ${alarm}`)
  if (data.defaultModule && !data.modules.some(row => row.id === data.defaultModule)) issues.push('처음 고를 모듈을 다시 선택해 주세요.')
  if (!Number.isFinite(data.missingEndMinutes) || data.missingEndMinutes <= 0) issues.push('End 누락 기준은 0보다 큰 분 단위 숫자예요.')
  if (!Number.isFinite(data.deviationPercent) || data.deviationPercent < 0 || data.deviationPercent > 100) issues.push('기준 초과 비율은 0~100%예요.')
  if (!Number.isSafeInteger(data.maxEvidenceLines) || data.maxEvidenceLines < 1 || data.maxEvidenceLines > 1000) issues.push('최대 근거 줄 수는 1~1000 정수예요.')
  if (!Number.isSafeInteger(data.retentionCount) || data.retentionCount < 1) issues.push('보관 건수는 1 이상의 정수예요.')
  if (typeof data.aiEnabled !== 'boolean' || typeof data.rememberLast !== 'boolean') issues.push('사용 여부를 확인해 주세요.')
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
  discoverModules = async (input:DiscoveryRequest,signal:AbortSignal) => { if(!this.adapter.discoverModules)throw Error('새 모듈 탐색 API가 아직 연결되지 않았어요.');return this.adapter.discoverModules(input,signal) }
  inferPathTemplate = async (pm: string, path: string, date: string, signal: AbortSignal) => {
    if(this.source!=='backend'||!this.adapter.inferPathTemplate)throw Error('실제 날짜 경로 추론 API가 연결되지 않았어요.')
    return this.adapter.inferPathTemplate(pm,path,date,signal)
  }
  pmCandidates = async (path:string,date:string,signal:AbortSignal) => {
    if(!this.adapter.pmCandidates)throw Error('PM 이름 후보 API가 연결되지 않았어요.')
    return this.adapter.pmCandidates(path,date,signal)
  }
  problems(data = this.state.draft) { return settingsProblems(data,this.source==='backend') }
  async load() {
    if(!this.adapter.load||this.state.saving||this.state.picking)return
    this.clearDates();this.loadAbort?.abort();this.checkAbort.forEach(value=>value.abort());const generation=++this.generation,signal=(this.loadAbort=new AbortController()).signal
    this.patch({loading:true,error:'',notice:'',checks:{},checking:{},checkErrors:{}})
    try { const result=await this.adapter.load(signal);if(generation!==this.generation)return
      if(result.source!==this.source||result.version!==1||!Number.isSafeInteger(result.revision)||result.revision<1||this.problems(result.data).length)throw Error('설정 응답 형식을 확인해 주세요.')
      this.patch({saved:structuredClone(result),draft:structuredClone(result.data),loaded:true,loading:false,conflict:false,notice:''})
    }catch(error){if(generation===this.generation)this.patch({loading:false,error:error instanceof Error?error.message:'설정을 불러오지 못했어요.'})}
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
    const month=this.state.datesMonth,serial=(this.dateSerial.get(id)||0)+1,generation=this.generation
    this.dateSerial.set(id,serial);this.dateAbort.get(id)?.abort();const signal=(new AbortController());this.dateAbort.set(id,signal)
    const update=(read:SettingsDates)=>this.patch({dates:{...this.state.dates,[id]:read}})
    update({month,page:null,loading:true,error:''})
    try{const page=await this.adapter.dates(structuredClone(module),month,cursor,signal.signal);if(generation!==this.generation||serial!==this.dateSerial.get(id))return
      if(new Set(page.items.map(row=>row.date)).size!==page.items.length||page.items.some(row=>!/^\d{8}$/.test(row.date)||!row.date.startsWith(month.replace('-',''))||new Date(`${row.date.slice(0,4)}-${row.date.slice(4,6)}-${row.date.slice(6)}T00:00:00Z`).toISOString().slice(0,10).replaceAll('-','')!==row.date))throw Error('다른 월이거나 올바르지 않은 날짜 응답이에요.')
      update({month,page:structuredClone(page),loading:false,error:''})
    }catch(error){if(generation===this.generation&&serial===this.dateSerial.get(id))update({month,page:null,loading:false,error:error instanceof Error?error.message:'날짜를 조회하지 못했어요.'})}
  }
  editModule(id: string, values: Partial<Omit<SettingsModule,'id'>>) {
    if (this.busy()) return
    const old=this.state.saved.data.modules.find(row=>row.id===id)
    if(this.source==='backend'&&old&&values.equipmentId!==undefined&&old.equipmentId!==values.equipmentId)return
    this.invalidate(id)
    this.patch({ draft:{...this.state.draft,modules:this.state.draft.modules.map(row => row.id === id ? {...row,...values} : row)}, notice:'', error:'' })
  }
  edit<K extends Exclude<keyof SettingsData,'modules'>>(key: K, value: SettingsData[K]) { if (!this.busy()) this.patch({ draft:{...this.state.draft,[key]:value}, notice:'',error:'' }) }
  addModule(values: Omit<SettingsModule,'id'> = {name:'',pathTemplate:''}) { if (!this.busy() && this.state.draft.modules.length < 50) this.patch({draft:{...this.state.draft,modules:[...this.state.draft.modules,{id:`custom-${crypto.randomUUID()}`,...values}]},notice:''}) }
  async registerModule(values: Omit<SettingsModule,'id'>): Promise<boolean> { return this.registerModules([values]) }
  async registerModules(values: Omit<SettingsModule,'id'>[]): Promise<boolean> {
    if (this.busy() || this.dirty() || this.state.conflict) return false
    values = values.map(value=>({...value,sourceType:value.sourceType ?? 'REAL',maskingScope:value.maskingScope?.trim() ?? ''}))
    const data = structuredClone(this.state.saved.data)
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
      if (result.source !== this.source || result.version !== 1 || result.revision !== revision + 1 || this.problems(result.data).length || result.data.modules.length!==data.modules.length || new Set(result.data.modules.map(row=>row.id)).size!==result.data.modules.length || values.some(value=>!result.data.modules.some(row=>row.equipmentId===value.equipmentId && row.name===value.name && row.pathTemplate===value.pathTemplate && row.sourceType===value.sourceType && row.maskingScope===value.maskingScope && JSON.stringify(row.aliases||[])===JSON.stringify(value.aliases||[])))) throw Error('모듈 등록 응답을 확인하지 못했어요. 최신 목록을 다시 조회해 주세요.')
      this.clearDates()
      this.patch({ saved: structuredClone(result), draft: structuredClone(result.data), saving: false, notice: '모듈을 등록했어요.' })
      return true
    } catch (error) {
      if (generation === this.generation) this.patch({ saving: false, conflict: Boolean(error && typeof error === 'object' && 'conflict' in error && error.conflict), error: error instanceof Error ? error.message : '모듈을 등록하지 못했어요. 입력을 확인하고 다시 시도해 주세요.' })
      return false
    }
  }
  removeModule(id: string) {
    if (this.busy() || this.state.draft.modules.length <= 1) return
    this.invalidate(id)
    this.patch({draft:{...this.state.draft,modules:this.state.draft.modules.filter(row=>row.id!==id),alarmRoots:Object.fromEntries(Object.entries(this.state.draft.alarmRoots??{}).filter(([equipment])=>this.state.draft.modules.some(row=>row.id!==id&&row.equipmentId===equipment))),defaultModule:this.state.draft.defaultModule===id?'':this.state.draft.defaultModule},notice:''})
  }
  async pick(id: string, choose: () => Promise<FolderSelection>, browserMock = false, onTemplate?: (value: string) => void) {
    if (this.busy() || (!onTemplate && !this.state.draft.modules.some(row=>row.id===id))) return
    const generation=this.generation;this.patch({picking:id,error:'',notice:''})
    try {
      const selected=await choose()
      if(generation!==this.generation)return
      if(selected.status==='cancelled'){this.patch({notice:'폴더 선택을 취소했어요. 기존 경로는 유지돼요.'});return}
      if(selected.status==='error')throw Error(selected.message)
      const path=browserMock?'C:\\SHERLOG_DEMO\\20261014\\Module1':selected.path
      const template=inferTemplate(path)
      this.patch({picking:''});if(onTemplate)onTemplate(template);else this.editModule(id,{pathTemplate:template})
      this.patch({notice:browserMock?'브라우저 목업 경로를 넣었어요. 실제 폴더가 아니에요.':'선택 경로의 날짜 자리만 바꿨어요. 실제 접근 권한·파일 존재는 확인하지 않았어요.'})
    } catch(error){if(generation===this.generation)this.patch({error:error instanceof Error?error.message:'폴더를 선택하지 못했어요.'})}
    finally{if(generation===this.generation)this.patch({picking:''})}
  }
  async pickAlarm(choose: () => Promise<FolderSelection>, browserMock = false, equipmentId?: string) {
    if(this.busy()||(equipmentId&&!this.state.draft.modules.some(row=>row.equipmentId===equipmentId)))return
    const generation=this.generation;this.patch({picking:'alarm-file',notice:'',error:''})
    try{
      const selected=await choose()
      if(generation!==this.generation)return
      if(selected.status==='cancelled'){this.patch({notice:'알람 파일 선택을 취소했어요. 기존 파일 경로는 유지돼요.'});return}
      if(selected.status==='error')throw Error(selected.message)
      const value=inferAlarmTemplate(browserMock?'D:\\SCAMS\\Alarm\\20261014.log':selected.path)
      this.patch({picking:''});if(equipmentId){const old=this.state.draft.alarmRoots?.[equipmentId];this.edit('alarmRoots',{...this.state.draft.alarmRoots,[equipmentId]:{path_template:value,source_type:old?.source_type ?? 'REAL',masking_scope:old?.masking_scope ?? ''}})}else this.edit('alarmFileTemplate',value)
      this.patch({notice:browserMock?'브라우저 목업 알람 파일 경로예요. 실제 파일을 선택하지 않았어요.':'알람 파일 경로만 선택했어요. 파일 내용·접근 권한은 확인하지 않았어요.'})
    }catch(error){if(generation===this.generation)this.patch({error:error instanceof Error?error.message:'알람 파일을 선택하지 못했어요.'})}
    finally{if(generation===this.generation)this.patch({picking:''})}
  }
  // -234: 알람 로그는 PM(모듈)마다. 폴더를 고르면 그 안의 날짜 파일 `YYYYMMDD.log`, 파일을 고르면 그 이름의 날짜 자리를 쓴다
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
      this.patch({notice:folder?'알람 폴더 지정 · 파일 이름은 날짜(YYYYMMDD).log로 가정 · 저장 후 확인':'알람 파일 이름 규칙 지정'})
    }catch(error){if(generation===this.generation)this.patch({error:error instanceof Error?error.message:'알람 경로를 지정하지 못했어요.'})}
    finally{if(generation===this.generation)this.patch({picking:''})}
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
    }catch(error){if(generation===this.generation&&serial===this.checkSerial.get(id))this.patch({checking:{...this.state.checking,[id]:false},checkErrors:{...this.state.checkErrors,[id]:this.source==='backend'&&error instanceof Error?error.message:'목업 연결 확인에 실패했어요. 다시 확인해 주세요.'}})}
  }
  async save() {
    if(this.busy()||this.state.conflict||!this.dirty()||this.problems().length)return
    this.clearDates();const data=structuredClone(this.state.draft),revision=this.state.saved.revision,generation=this.generation
    const signal=(this.saveAbort=new AbortController()).signal;this.patch({saving:true,error:'',notice:''})
    try {
      const result=await this.adapter.save(structuredClone(data),revision,signal)
      if(generation!==this.generation)return
      if(result.source!==this.source||result.version!==1||result.revision!==revision+1||(this.source==='mock'&&JSON.stringify(result.data)!==JSON.stringify(data))||this.problems(result.data).length)throw Error('Mismatched save')
      this.patch({saved:structuredClone(result),draft:structuredClone(result.data),saving:false,notice:this.source==='backend'?'서버에 설정을 저장했어요. 앱 재실행 후 다시 불러와요. 새 분석은 저장된 설정을 사용해요.':'이번 세션에 목업 설정을 저장했어요. 새 분석부터 요청 스냅샷에 포함하며 실제 API·디스크에는 저장하지 않아요.'})
    }catch(error){if(generation===this.generation)this.patch({saving:false,conflict:Boolean(error && typeof error==='object' && 'conflict' in error && error.conflict),error:this.source==='backend'&&error instanceof Error?error.message:'목업 설정을 저장하지 못했어요. 편집 내용과 이전 저장값을 유지했으니 다시 저장해 주세요.'})}
  }
  discard() {
    if(this.busy())return
    this.clearDates();this.generation++;this.checkAbort.forEach(abort=>abort.abort());this.patch({draft:structuredClone(this.state.saved.data),checks:{},checking:{},checkErrors:{},notice:this.source==='backend'?'마지막 서버 조회/저장값으로 되돌렸어요.':'마지막 세션 저장값으로 되돌렸어요.',error:'',leaveRequested:false})
  }
  requestLeave(target: SettingsDestination = 'home') { if(!this.state.loaded&&!this.state.loading)return true;if(this.busy())return false;if(this.dirty()){this.patch({leaveRequested:true,leaveTarget:target});return false}return true }
  cancelLeave() { this.patch({leaveRequested:false}) }
  dispose = () => {this.generation++;this.dateAbort.forEach(abort=>abort.abort());this.loadAbort?.abort();this.saveAbort?.abort();this.checkAbort.forEach(abort=>abort.abort())}
}
