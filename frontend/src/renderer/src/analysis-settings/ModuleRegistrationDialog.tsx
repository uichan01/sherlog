import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { FolderOpenIcon } from 'lucide-react'
import { Button } from '../components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../components/ui/dialog'
import { selectFolder } from '../platform'
import { PathTemplateModel } from './pathTemplate.ts'
import { PmCandidatesModel } from './pmCandidates.ts'
import { dateValue } from './pathTemplate.ts'
import { folderSuggestions } from './moduleSuggestions.ts'
import { pathProblem, type SettingsModel } from './model.ts'
import type { SourceType } from './types.ts'
import './module-registration.css'

const sources: [SourceType, string][] = [['REAL_MASKED','설비 로그'], ['MENTOR_DUMMY','멘토 더미'], ['SYNTHETIC','합성 로그']]
export function ModuleRegistrationDialog({ settings, onClose, returnFocus }: { settings: SettingsModel; onClose: () => void; returnFocus: HTMLButtonElement | null }) {
  const saved = useSyncExternalStore(settings.subscribe, settings.snapshot)
  const [paths] = useState(() => new PathTemplateModel(settings.inferPathTemplate, 'registration', ''))
  const state = useSyncExternalStore(paths.subscribe, paths.snapshot)
  const [source, setSource] = useState<SourceType | undefined>(), [scope, setScope] = useState('')
  const [manual, setManual] = useState<string | null>(null), [picking, setPicking] = useState(false), [notice, setNotice] = useState(''), [pickError, setPickError] = useState('')
  const [equipment,setEquipment]=useState(''),[pm,setPm]=useState(''),[aliases,setAliases]=useState('')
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
      if (result.status === 'cancelled') { setNotice('폴더 선택을 취소했어요. 기존 입력은 유지돼요.'); return }
      if (result.status === 'error') throw Error(result.message)
      const suggestion = folderSuggestions(result.path)
      setManual(null);paths.edit('path', result.path); paths.edit('date', suggestion.date)
      if (!nameEdited.current) setPm(suggestion.name)
      setNotice(suggestion.name && !nameEdited.current ? '폴더에서 찾은 이름을 입력했어요. 아래에서 이름의 근거를 확인할 수 있어요.' : '폴더를 선택했어요.')
    } catch (error) { if (alive.current) setPickError(error instanceof Error ? error.message : '폴더를 선택하지 못했어요.') }
    finally { if (alive.current) setPicking(false) }
  }
  const locked = saved.saving || saved.loading || picking
  const template = manual ?? paths.selected('registration') ?? ''
  const masking = source === 'SYNTHETIC' ? '합성 데이터' : source === 'MENTOR_DUMMY' ? '멘토 제공 더미 데이터' : scope.trim()
  const folderName = folderSuggestions(state.path).name
  useEffect(()=>{candidates.reset()},[candidates,template,state.date])
  const aliasList=aliases?aliases.split(',').map(value=>value.trim()):[]
  const used=[pm,...aliasList]
  const duplicate = saved.saved.data.modules.find(row => row.equipmentId===equipment && used.some(name=>name&&[row.name,...(row.aliases??[])].includes(name)))
  const reason = locked ? '요청을 처리하고 있어요.' : saved.conflict ? '설정이 변경됐어요. 최신 모듈 목록을 다시 불러와 주세요.' : settings.dirty() ? '편집 중인 설정을 먼저 저장하거나 되돌려 주세요.' : !equipment.trim()||equipment.trim()!==equipment ? '설비 식별번호를 앞뒤 공백 없이 입력해 주세요.' : !pm.trim() || pm !== pm.trim() || pm.toLowerCase() === 'alarm' ? '모듈 이름을 확인해 주세요.' : duplicate||new Set(used).size!==used.length||aliasList.some(name=>!name) ? '같은 설비 안에서 PM 이름·별칭이 중복되었어요.' : paths.busy() ? '날짜별 경로를 확인하고 있어요.' : !template ? '로그 폴더를 선택하고 날짜별 경로를 확인해 주세요.' : pathProblem(template) || (!source ? '데이터 종류를 선택해 주세요.' : !masking ? '설비 로그의 마스킹 범위를 입력해 주세요.' : '')
  const needsDate = Boolean(state.path && (!folderSuggestions(state.path).date || state.result?.state === 'not_found' || state.error))
  const dateField = <label className="settings-field"><span>폴더에 들어 있는 로그 날짜</span><input type="date" value={state.date} disabled={locked} onChange={event => paths.edit('date', event.target.value)}/></label>
  async function register() {
    if (reason) return
    const result = await settings.registerModule({ name: pm, equipmentId:equipment, aliases:aliasList, pathTemplate: template, sourceType: source, maskingScope: masking })
    if (result && alive.current) onClose()
  }
  return <Dialog open onOpenChange={open => { if (!open && !locked) onClose() }}><DialogContent className="settings-dialog module-registration" showCloseButton={!locked} onCloseAutoFocus={event => { event.preventDefault(); returnFocus?.focus() }}>
    <DialogHeader><DialogTitle>모듈 추가</DialogTitle><DialogDescription>설비 식별번호와 로그에 적힌 PM 이름을 확인해 주세요. 등록하면 바로 저장돼요.</DialogDescription></DialogHeader>
    <div className="module-registration-folder"><Button variant="outline" disabled={locked} onClick={() => void pick()}><FolderOpenIcon aria-hidden="true"/>{picking ? '폴더 선택 중…' : '로그 폴더 선택'}</Button><span className="mono-2">{state.path || '날짜별 로그가 있는 폴더를 골라 주세요.'}</span></div>
    {notice && <p className="caption" role="status">{notice}</p>}{pickError && <p role="alert">{pickError}</p>}
    <label className="settings-field"><span>설비 식별번호</span><input aria-label="설비 식별번호" value={equipment} disabled={locked} placeholder="예: ETCH-01 · 장비 명판의 식별번호" onChange={event=>setEquipment(event.target.value)}/><span className="caption">같은 설비의 PM은 같은 번호로 등록해요. 다른 설비에는 같은 PM 이름을 사용할 수 있어요.</span></label>
    <section className="module-name-evidence module-pm-candidates" aria-label="로그에서 찾은 PM 이름"><div><strong>로그에서 PM 이름 찾기</strong><Button variant="outline" disabled={locked||names.loading||!template||Boolean(pathProblem(template))||!dateValue(state.date)} onClick={()=>void candidates.load(template,dateValue(state.date))}>{names.loading?'확인 중…':'PM 이름 후보 조회'}</Button></div>{names.error&&<p role="alert">{names.error}</p>}{names.result&&<><p className="caption">표본 파일 {names.result.sampled_files}개 · {names.result.sampled_lines}줄에서 확인했어요. 전체 로그 검사가 아니에요.</p>{names.result.state==='none'?<p>표본에서 PM 이름을 찾지 못했어요. 날짜·경로를 확인하거나 이름을 직접 입력해 주세요.</p>:<><p>사용할 이름을 골라 주세요. 자동 등록하지 않아요.</p>{names.result.candidates.map(candidate=><div key={candidate.pm}><Button variant="outline" disabled={locked} onClick={()=>{nameEdited.current=true;setPm(candidate.pm)}}>{candidate.pm} 사용</Button><span className="caption"> {candidate.line_count}줄</span><ul>{candidate.evidence.map((ref,index)=><li key={index}>{ref.source_file} · {ref.line_no}행</li>)}</ul></div>)}</>}</>}</section>
    <label className="settings-field"><span>PM 이름 · 로그에 적힌 그대로</span><input aria-label="모듈 이름" aria-invalid={Boolean(duplicate)} aria-describedby={`module-name-hint${duplicate ? ' module-name-duplicate' : ''}`} value={pm} disabled={locked} placeholder="예: PM1 또는 Module1" onChange={event => { nameEdited.current = true; setPm(event.target.value) }}/></label>
    {duplicate && <div className="module-name-duplicate" id="module-name-duplicate" role="alert"><strong>설비 {equipment}에 같은 PM 이름 또는 별칭이 등록되어 있어요.</strong><p className="mono-2">기존 경로: {duplicate.pathTemplate}</p><p>기존 모듈을 사용하려면 이 창을 닫아 주세요. 경로를 바꾸려면 목록에서 해당 모듈을 수정할 수 있어요.</p></div>}
    <div className="module-name-evidence" id="module-name-hint" role="region" aria-label="모듈 이름 확인 근거">
      <div><span className="caption">폴더에서 찾은 이름</span><strong className="mono-2">{folderName || (state.path ? '이름을 특정할 수 없어요' : '폴더 선택 전')}</strong></div>
      <div><span className="caption">입력한 이름</span><strong className="mono-2">{pm || '미입력'}</strong></div>
      {folderName && pm && <p className={`caption module-name-match${pm !== folderName ? ' is-different' : ''}`}>{pm === folderName ? '입력한 이름이 폴더명과 같아요.' : '입력한 이름이 폴더명과 달라요.'}{pm !== folderName && <Button variant="outline" size="sm" disabled={locked} onClick={() => { nameEdited.current = true; setPm(folderName) }}>폴더 이름 사용</Button>}</p>}
      <p className="caption">폴더명은 참고용이에요. 위 표본 후보의 근거를 확인하거나 PM 이름을 직접 입력해 주세요.</p>
    </div>
    {needsDate && dateField}
    {state.path && !pm && <p className="caption">폴더명에서 이름을 찾지 못했어요. 모듈 이름을 직접 입력해 주세요.</p>}
    {state.loading && <p className="caption" role="status">날짜별 로그 경로를 확인하고 있어요…</p>}
    {manual === null && state.result?.state === 'matched' && <p className="caption" role="status">날짜별 폴더로 자동 설정했어요.</p>}
    {manual === null && state.result?.state === 'ambiguous' && <fieldset disabled={locked}><legend>날짜가 여러 위치에 있어요. 사용할 경로를 골라 주세요.</legend>{state.result.candidates.map(candidate => <label className="sl-check module-registration-candidate" key={candidate}><input type="radio" name="module-registration-path" checked={state.candidate === candidate} onChange={() => paths.choose(candidate)}/><span className="mono-2">{candidate}</span></label>)}</fieldset>}
    {state.error && <p role="alert">{state.error}</p>}
    {state.path && !paths.busy() && (state.error || state.result?.state === 'not_found') && <div><p className="caption">로그 날짜를 확인하거나 상세 설정에서 경로를 직접 입력해 주세요.</p><Button variant="outline" disabled={locked || Boolean(paths.reason())} onClick={() => void lookup()}>경로 다시 확인</Button></div>}
    <label className="settings-field"><span>별칭 · 선택</span><input value={aliases} disabled={locked} placeholder="예: PM6, CH1" onChange={event=>setAliases(event.target.value)}/><span className="caption">같은 설비의 알람 등에서 다른 이름으로 적힐 때만 쉼표로 구분해요.</span></label>
    <fieldset className="module-registration-sources" disabled={locked}><legend>데이터 종류</legend>{sources.map(([value,label]) => <label key={value} className={source === value ? 'is-selected' : ''}><input type="radio" name="module-registration-source" value={value} checked={source === value} onChange={() => setSource(value)}/>{label}</label>)}</fieldset>
    {source === 'REAL_MASKED' && <label className="settings-field"><span>마스킹 범위</span><input aria-label="마스킹 범위" aria-describedby="registration-masking-hint" value={scope} disabled={locked} placeholder="예: 설비명·모듈명을 가명으로 변경" onChange={event => setScope(event.target.value)}/><span className="caption" id="registration-masking-hint">마스킹된 설비 로그의 변경 범위를 입력해 주세요.</span></label>}
    <details className="module-registration-details"><summary>상세 설정 · 경로 직접 입력</summary>{!needsDate && dateField}<label className="settings-field"><span>로그 경로 틀</span><input className="mono-2" value={template} disabled={locked} placeholder="D:\EQLog\{날짜}\PM1" onChange={event => setManual(event.target.value)}/></label><p className="caption">날짜가 바뀌는 위치에 {'{날짜}'}를 한 번 넣어요. 직접 입력한 경로는 폴더 접근이나 로그 내용을 확인한 결과가 아니에요.</p></details>
    {saved.error && <p role="alert">{saved.error}</p>}
    {saved.conflict && <Button variant="outline" disabled={locked} onClick={() => void settings.load()}>최신 모듈 목록 불러오기</Button>}
    <p className="caption" id="module-registration-reason" role="status">{reason || '등록한 경로는 다음 분석에도 사용해요.'}</p>
    <DialogFooter><Button variant="outline" disabled={locked} onClick={onClose}>취소</Button><Button disabled={Boolean(reason)||names.loading} aria-describedby="module-registration-reason" onClick={() => void register()}>{saved.saving ? '등록 중…' : '등록'}</Button></DialogFooter>
  </DialogContent></Dialog>
}
