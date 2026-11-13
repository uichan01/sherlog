import { ModuleDiscoveryDialog } from './ModuleDiscoveryDialog'
import { ModuleAlarmOnboarding } from './ModuleAlarmOnboarding'
import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { FolderOpenIcon } from 'lucide-react'
import { Button } from '../components/ui/button'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '../components/ui/dialog'
import { selectFolder } from '../platform'
import { PathTemplateModel } from './pathTemplate.ts'
import { PmCandidatesModel } from './pmCandidates.ts'
import { dateValue } from './pathTemplate.ts'
import { folderSuggestions } from './moduleSuggestions.ts'
import { pathProblem, type SettingsModel } from './model.ts'
import { ErrorNotice } from '../components/ErrorNotice'
import './module-registration.css'

type RegistrationField = 'equipment' | 'pm' | 'aliases' | 'path'
function LegacyModuleRegistrationDialog({ settings, onClose, returnFocus }: { settings: SettingsModel; onClose: () => void; returnFocus: HTMLButtonElement | null }) {
  const saved = useSyncExternalStore(settings.subscribe, settings.snapshot)
  const [paths] = useState(() => new PathTemplateModel(settings.inferPathTemplate, 'registration', ''))
  const state = useSyncExternalStore(paths.subscribe, paths.snapshot)
  const [manual, setManual] = useState<string | null>(null), [picking, setPicking] = useState(false), [notice, setNotice] = useState(''), [pickError, setPickError] = useState('')
  const [equipment,setEquipment]=useState(''),[pm,setPm]=useState(''),[aliases,setAliases]=useState('')
  const [attempted, setAttempted] = useState(false)
  const fieldRefs = useRef<Partial<Record<RegistrationField, HTMLElement>>>({})
  const advancedRef = useRef<HTMLDetailsElement>(null)
  const manualRef = useRef<HTMLInputElement>(null)
  const [candidates]=useState(()=>new PmCandidatesModel(settings.pmCandidates))
  const names=useSyncExternalStore(candidates.subscribe,candidates.snapshot)
  const nameEdited = useRef(false), alive = useRef(true)
  useEffect(() => {alive.current=true;return () => { alive.current = false; paths.dispose();candidates.reset() }}, [paths,candidates])
  useEffect(() => {
    if (!state.path || paths.reason()) return
    const timer = setTimeout(() => void lookup(), 300)
    return () => clearTimeout(timer)
  }, [paths, state.pm, state.path, state.date])
  async function lookup() {
    await paths.lookup()
    if (!alive.current) return
    const current = paths.snapshot()
    if (current.result?.state === 'matched') paths.choose(current.result.candidates[0])
  }
  async function pick() {
    if (picking || settings.busy()) return
    setPicking(true); setNotice(''); setPickError('')
    try {
      const result = await selectFolder()
      if (!alive.current) return
      if (result.status === 'cancelled') return
      if (result.status === 'error') throw Error(result.message)
      const suggestion = folderSuggestions(result.path)
      setManual(null);paths.edit('path', result.path); paths.edit('date', suggestion.date)
      if (!nameEdited.current) setPm(suggestion.name)
      if (!suggestion.name || nameEdited.current) setNotice('폴더를 선택함')
    } catch (error) { if (alive.current) setPickError(error instanceof Error ? error.message : '폴더 선택 실패') }
    finally { if (alive.current) setPicking(false) }
  }
  const locked = saved.saving || saved.loading || picking
  const template = manual ?? paths.selected('registration') ?? ''
  const folderName = folderSuggestions(state.path).name
  useEffect(()=>{candidates.reset()},[candidates,template,state.date])
  const aliasList=aliases?aliases.split(',').map(value=>value.trim()):[]
  const used=[pm,...aliasList]
  const duplicate = saved.saved.data.modules.find(row => row.equipmentId===equipment && used.some(name=>name&&[row.name,...(row.aliases??[])].includes(name)))
  const errors: { field: RegistrationField; message: string }[] = []
  if (!equipment.trim() || equipment.trim() !== equipment) errors.push({field:'equipment', message:'설비 식별번호 입력 필요'})
  if (!pm.trim() || pm !== pm.trim() || pm.toLowerCase() === 'alarm') errors.push({field:'pm', message:'PM 이름 입력 필요'})
  if (duplicate && !errors.some(error=>error.field==='pm')) errors.push({field:'pm', message:'이미 등록된 PM 이름'})
  if (new Set(used).size !== used.length || aliasList.some(name=>!name)) errors.push({field:'aliases', message:'별칭 확인 필요'})
  if (!template) errors.push({field:'path', message:'로그 폴더 선택 필요'})
  else if (pathProblem(template)) errors.push({field:'path', message:pathProblem(template)})
  const invalid = (field: RegistrationField) => attempted && errors.some(error=>error.field===field)
  const fieldError = (field: RegistrationField) => invalid(field) ? <span className="module-field-error" id={`registration-${field}-error`}>{errors.find(error=>error.field===field)!.message}</span> : null
  const blocked = locked || names.loading || paths.busy() || saved.conflict || settings.dirty()
  const reason = locked || names.loading ? '요청 처리 중' : paths.busy() ? '날짜별 경로 확인 중' : saved.conflict ? '설정 변경됨' : settings.dirty() ? '먼저 저장 또는 되돌리기' : ''
  function focusField(field: RegistrationField) {
    if (field === 'aliases' || field === 'path' && manual !== null) {
      if (advancedRef.current) advancedRef.current.open = true
    }
    const target = field === 'path' && manual !== null ? manualRef.current : fieldRefs.current[field]
    target?.focus()
    target?.scrollIntoView({block:'center'})
  }
  const needsDate = Boolean(state.path && (!folderSuggestions(state.path).date || state.result?.state === 'not_found' || state.error))
  const dateField = <label className="settings-field"><span>폴더에 들어 있는 로그 날짜</span><input type="date" value={state.date} disabled={locked} onChange={event => paths.edit('date', event.target.value)}/></label>
  async function register() {
    if (blocked) return
    setAttempted(true)
    if (errors.length) { focusField(errors[0].field); return }
    const result = await settings.registerModule({ name: pm, equipmentId:equipment, aliases:aliasList, pathTemplate: template, sourceType: 'REAL', maskingScope: '' })
    if (result && alive.current) onClose()
  }
  return <Dialog open onOpenChange={open => { if (!open && !locked) onClose() }}><DialogContent className="settings-dialog module-registration" aria-describedby={undefined} showCloseButton={!locked} onCloseAutoFocus={event => { event.preventDefault(); returnFocus?.focus() }}>
    <DialogHeader><DialogTitle>모듈 추가</DialogTitle></DialogHeader>
    <div className="module-registration-folder"><span className="module-field-heading">로그 폴더 <span className="module-required">필수</span></span><Button ref={node=>{fieldRefs.current.path=node??undefined}} aria-invalid={invalid('path')} aria-describedby={invalid('path')?'registration-path-error':undefined} variant="outline" disabled={locked} onClick={() => void pick()}><FolderOpenIcon aria-hidden="true"/>{picking ? '폴더 선택 중…' : '로그 폴더 선택'}</Button><span className="mono-2">{state.path || '로그 폴더 선택'}</span>{fieldError('path')}</div>
    {notice && <p className="caption" role="status">{notice}</p>}{pickError && <p role="alert">{pickError}</p>}
    <label className="settings-field"><span className="module-field-heading">설비 식별번호 <span className="module-required">필수</span></span><input ref={node=>{fieldRefs.current.equipment=node??undefined}} aria-required="true" aria-invalid={invalid('equipment')} aria-describedby={invalid('equipment')?'registration-equipment-error':undefined} aria-label="설비 식별번호" value={equipment} disabled={locked} placeholder="예: ETCH-01" onChange={event=>setEquipment(event.target.value)}/>{fieldError('equipment')}</label>
    <section className="module-name-evidence module-pm-candidates" aria-label="로그에서 찾은 PM 이름"><div><strong>로그에서 PM 이름 찾기</strong><Button variant="outline" disabled={locked||names.loading||!template||Boolean(pathProblem(template))||!dateValue(state.date)} onClick={()=>void candidates.load(template,dateValue(state.date))}>{names.loading?'확인 중…':'PM 이름 후보 조회'}</Button></div>{names.error&&<ErrorNotice text={names.error}/>}{names.result&&<><p className="caption">표본 파일 {names.result.sampled_files}개 · {names.result.sampled_lines}줄</p>{names.result.state==='none'?<p>PM 이름 찾기 실패</p>:<>{names.result.candidates.map(candidate=><div key={candidate.pm}><Button variant="outline" disabled={locked} onClick={()=>{nameEdited.current=true;setPm(candidate.pm)}}>{candidate.pm} 사용</Button><span className="caption"> {candidate.line_count}줄</span><ul>{candidate.evidence.map((ref,index)=><li key={index}>{ref.source_file} · {ref.line_no}행</li>)}</ul></div>)}</>}</>}</section>
    <label className="settings-field"><span className="module-field-heading">PM 이름 <span className="module-required">필수</span></span><input ref={node=>{fieldRefs.current.pm=node??undefined}} aria-required="true" aria-label="모듈 이름" aria-invalid={Boolean(duplicate)||invalid('pm')} aria-describedby={`module-name-hint${invalid('pm') ? ' registration-pm-error' : ''}${duplicate ? ' module-name-duplicate' : ''}`} value={pm} disabled={locked} placeholder="예: PM1 또는 Module1" onChange={event => { nameEdited.current = true; setPm(event.target.value) }}/>{fieldError('pm')}</label>
    {duplicate && <div className="module-name-duplicate" id="module-name-duplicate" role="alert"><strong>설비 {equipment}에 같은 PM 이름 또는 별칭이 등록되어 있음</strong><p className="mono-2">기존 경로: {duplicate.pathTemplate}</p></div>}
    <div className="module-name-evidence" id="module-name-hint" role="region" aria-label="모듈 이름 확인 근거">
      <div><span className="caption">폴더에서 찾은 이름</span><strong className="mono-2">{folderName || (state.path ? '이름 특정 불가' : '폴더 선택 전')}</strong></div>
      <div><span className="caption">입력한 이름</span><strong className="mono-2">{pm || '미입력'}</strong></div>
      {folderName && pm && pm !== folderName && <p className="caption module-name-match is-different"><Button variant="outline" size="sm" disabled={locked} onClick={() => { nameEdited.current = true; setPm(folderName) }}>폴더 이름 사용</Button></p>}
    </div>
    {needsDate && dateField}
    {state.path && !pm && <p className="caption">이름 찾기 실패</p>}
    {state.loading && <p className="caption" role="status">경로 확인 중…</p>}
    {manual === null && state.result?.state === 'ambiguous' && <fieldset disabled={locked}><legend>경로 선택 필요</legend>{state.result.candidates.map(candidate => <label className="sl-check module-registration-candidate" key={candidate}><input type="radio" name="module-registration-path" checked={state.candidate === candidate} onChange={() => paths.choose(candidate)}/><span className="mono-2">{candidate}</span></label>)}</fieldset>}
    {state.error && <ErrorNotice text={state.error}/>}
    {state.path && !paths.busy() && (state.error || state.result?.state === 'not_found') && <div><p className="caption">로그 날짜 확인 필요</p><Button variant="outline" disabled={locked || Boolean(paths.reason())} onClick={() => void lookup()}>경로 다시 확인</Button></div>}
    <details ref={advancedRef} className="module-registration-details"><summary>고급 설정</summary>
      <div className="module-advanced-content">
        <section className="module-advanced-section"><label className="settings-field"><span className="module-field-heading">별칭 <span className="module-optional">선택 사항</span></span><input ref={node=>{fieldRefs.current.aliases=node??undefined}} aria-invalid={invalid('aliases')} aria-describedby={invalid('aliases')?'registration-aliases-error':undefined} aria-label="별칭" value={aliases} disabled={locked} placeholder="예: PM6, CH1" onChange={event=>setAliases(event.target.value)}/>{fieldError('aliases')}</label></section>
        <section className="module-advanced-section"><h3 className="label-1">로그 경로 직접 입력</h3>{!needsDate && dateField}<label className="settings-field"><span>로그 경로 틀</span><input ref={manualRef} aria-invalid={invalid('path')} aria-describedby={invalid('path')?'registration-path-error':undefined} className="mono-2" value={template} disabled={locked} placeholder="D:\EQLog\{날짜}\PM1" onChange={event => setManual(event.target.value)}/></label></section>
      </div>
    </details>
    {saved.error && <ErrorNotice text={saved.error}/>}
    {saved.conflict && <Button variant="outline" disabled={locked} onClick={() => void settings.load()}>최신 모듈 목록 불러오기</Button>}
    {attempted && errors.length > 0 && <div className="module-validation-summary" role="alert"><strong>입력 내용 확인 필요 ({errors.length}개)</strong><ul>{errors.map(error=><li key={error.field}><button type="button" onClick={()=>focusField(error.field)}>{error.message}</button></li>)}</ul></div>}
    {reason && <p className="caption" id="module-registration-reason" role="status">{reason}</p>}
    <DialogFooter><Button variant="outline" disabled={locked} onClick={onClose}>취소</Button><Button disabled={blocked} aria-describedby={reason?"module-registration-reason":undefined} onClick={() => void register()}>{saved.saving ? '등록 중…' : '등록'}</Button></DialogFooter>
  </DialogContent></Dialog>
}

export function ModuleRegistrationDialog(props: { settings: SettingsModel; onClose: () => void; returnFocus: HTMLButtonElement | null }) {
  const [originalIds] = useState(() => new Set(props.settings.snapshot().saved.data.modules.map(row => row.id)))
  const [alarmIds, setAlarmIds] = useState<string[]>([])
  function registeredOrCancelled() {
    const saved = props.settings.snapshot().saved.data
    const missing = saved.modules.filter(row => !originalIds.has(row.id) && !row.alarmRoot?.path_template && !(row.equipmentId && saved.alarmRoots?.[row.equipmentId]?.path_template))
    if (props.settings.source === 'backend' && missing.length) setAlarmIds(missing.map(row => row.id))
    else props.onClose()
  }
  if (alarmIds.length) return <ModuleAlarmOnboarding settings={props.settings} moduleIds={alarmIds} onClose={props.onClose} returnFocus={props.returnFocus}/>
  return props.settings.discoveryAvailable ? <ModuleDiscoveryDialog {...props} onClose={registeredOrCancelled}/> : <LegacyModuleRegistrationDialog {...props} onClose={registeredOrCancelled}/>
}
