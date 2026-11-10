import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import type { BackendApi } from '../../../shared/backend.ts'
import { Button } from '../components/ui/button'
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from '../components/ui/dialog'
import { SettingsModel } from './model.ts'
import { createBackendSettingsAdapter, emptyBackendSettings } from './backendAdapter.ts'
import { SettingsScreen } from './SettingsScreen'
import type { SettingsSnapshot } from './types.ts'
import './module-paths-dialog.css'

// Separate editing state protects unsaved changes in the full settings screen.
export function ModulePathsDialog({ api, onClose, onSaved }: { api: BackendApi; onClose: () => void; onSaved: (saved: SettingsSnapshot) => void }) {
  const [model] = useState(() => new SettingsModel(createBackendSettingsAdapter(api), emptyBackendSettings()))
  const state = useSyncExternalStore(model.subscribe, model.snapshot)
  const initialRevision = useRef<number | null>(null)
  const opener = useRef(document.activeElement instanceof HTMLElement ? document.activeElement : null)
  useEffect(() => { void model.load(); return model.dispose }, [model])
  useEffect(() => { if (state.loaded && initialRevision.current === null) initialRevision.current = state.saved.revision }, [state.loaded, state.saved.revision])
  const busy = state.loading || state.saving || Boolean(state.picking)
  function finish() {
    if (initialRevision.current !== null && state.saved.revision !== initialRevision.current) onSaved(model.capture())
    onClose()
  }
  function close() { if (model.requestLeave('home')) finish() }
  // -351: no subtitle; aria-describedby={undefined} is Radix's documented way to omit the description without a warning
  return <Dialog open onOpenChange={open => { if (!open && !busy) close() }}><DialogContent className="module-paths-dialog" aria-describedby={undefined} showCloseButton={!busy} onCloseAutoFocus={event => { event.preventDefault(); if (opener.current?.isConnected && !opener.current.matches(':disabled')) opener.current.focus(); else document.querySelector<HTMLElement>('#wizard-title')?.focus() }}>
    <DialogHeader><DialogTitle>모듈·경로 관리</DialogTitle></DialogHeader>
    <div className="module-paths-body"><SettingsScreen pathsOnly model={model} onHome={finish} /></div>
    <DialogFooter><Button variant="outline" disabled={busy} onClick={close}>로그 선택으로 돌아가기</Button></DialogFooter>
  </DialogContent></Dialog>
}
