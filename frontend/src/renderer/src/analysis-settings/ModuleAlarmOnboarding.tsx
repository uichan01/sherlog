import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { BellPlusIcon, CheckIcon, FolderOpenIcon } from 'lucide-react'
import { Button } from '../components/ui/button'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '../components/ui/dialog'
import { selectFolder } from '../platform'
import type { SettingsModel } from './model.ts'
import { ErrorNotice } from '../components/ErrorNotice'
import './module-alarm-onboarding.css'

export function ModuleAlarmOnboarding({ settings, moduleIds, onClose, returnFocus }: { settings: SettingsModel; moduleIds: string[]; onClose: () => void; returnFocus: HTMLButtonElement | null }) {
  const state = useSyncExternalStore(settings.subscribe, settings.snapshot)
  const [index, setIndex] = useState(0), [path, setPath] = useState(''), [picking, setPicking] = useState(false), [error, setError] = useState('')
  const alive = useRef(true), heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => { alive.current = true; return () => { alive.current = false } }, [])
  useEffect(() => { heading.current?.focus() }, [index])
  const id = moduleIds[index], row = state.saved.data.modules.find(item => item.id === id)
  const registered = Boolean(row?.alarmRoot?.path_template || (row?.equipmentId && state.saved.data.alarmRoots?.[row.equipmentId]?.path_template))
  const busy = picking || settings.busy()
  // A failed immediate PUT leaves an editable draft. Skipping must not accidentally save it with the next PM.
  function clearFailedDraft() {
    const saved = settings.snapshot().saved.data.modules.find(item => item.id === id)
    if (saved) settings.editModule(id, { alarmRoot: saved.alarmRoot ? structuredClone(saved.alarmRoot) : null })
  }
  function close() { if (busy) return; clearFailedDraft(); onClose() }
  function next() {
    if (busy) return
    clearFailedDraft()
    if (index === moduleIds.length - 1) onClose()
    else { setIndex(index + 1); setPath(''); setError('') }
  }
  async function pick() {
    setPicking(true); setError('')
    try {
      const result = await selectFolder()
      if (!alive.current || result.status === 'cancelled') return
      if (result.status === 'error') throw Error(result.message)
      setPath(result.path)
    } catch (cause) { if (alive.current) setError(cause instanceof Error ? cause.message : '폴더 선택 실패') }
    finally { if (alive.current) setPicking(false) }
  }
  async function save() {
    if (busy || !path || !row) return
    const ok = await settings.pickModuleAlarm(id, async () => ({ status: 'selected', path }))
    if (!alive.current) return
    if (ok) {
      if (index === moduleIds.length - 1) onClose()
      else { setIndex(index + 1); setPath(''); setError('') }
    } else setError(settings.snapshot().error || '저장하지 못했어요. 다시 시도해 주세요.')
  }
  return <Dialog open onOpenChange={open => { if (!open) close() }}><DialogContent className="settings-dialog module-alarm-onboarding" aria-describedby="alarm-onboarding-description" showCloseButton={!busy} onCloseAutoFocus={event => { event.preventDefault(); returnFocus?.focus() }}>
    <DialogHeader><DialogTitle ref={heading} tabIndex={-1}>알람 경로 연결 <span className="alarm-onboarding-count">{index + 1} / {moduleIds.length}</span></DialogTitle></DialogHeader>
    <p id="alarm-onboarding-description" className="caption">등록한 모듈의 알람 경로를 연결해 주세요. 나중에 연결할 수도 있어요.</p>
    <ol className="alarm-onboarding-steps" aria-label="알람 연결 순서">{moduleIds.map((moduleId, position) => {
      const item = state.saved.data.modules.find(module => module.id === moduleId)
      const done = Boolean(item?.alarmRoot?.path_template || (item?.equipmentId && state.saved.data.alarmRoots?.[item.equipmentId]?.path_template))
      return <li key={moduleId} aria-current={position === index ? 'step' : undefined} className={done ? 'is-registered' : 'is-missing'}>{done && <CheckIcon aria-hidden="true"/>}{item?.name || '삭제된 모듈'}</li>
    })}</ol>
    <div className="alarm-onboarding-module"><BellPlusIcon aria-hidden="true"/><div><span>{row?.equipmentId}</span><strong>{row?.name || '모듈이 삭제되었어요.'}</strong></div><span className={`alarm-onboarding-status ${registered ? 'is-registered' : 'is-missing'}`}>{registered ? '등록됨' : '미등록'}</span></div>
    {!registered && row && <div className="alarm-onboarding-folder"><Button variant="outline" disabled={busy} onClick={() => void pick()}><FolderOpenIcon aria-hidden="true"/>{picking ? '선택 중…' : path ? '폴더 변경' : '알람 폴더 선택'}</Button>{path && <p>{path}</p>}</div>}
    {error && <ErrorNotice className="settings-field-error" text={error}/>}
    {state.conflict && <Button variant="outline" disabled={busy} onClick={() => void settings.load().then(() => setError(''))}>최신 설정 불러오기</Button>}
    <DialogFooter><Button variant="outline" disabled={busy} onClick={next}>{registered || !row ? (index === moduleIds.length - 1 ? '완료' : '다음') : '건너뛰기'}</Button>{!registered && row && <Button disabled={busy || !path || state.conflict} onClick={() => void save()}>{state.saving ? '저장 중…' : index === moduleIds.length - 1 ? '등록 후 완료' : '등록 후 다음'}</Button>}</DialogFooter>
  </DialogContent></Dialog>
}
