import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { AlertCircle } from 'lucide-react'
import type { ConnectionStatus } from '../../../shared/backend'
import { Button } from './ui/button'
import { startupFailure } from './startup-guidance.ts'
import './startup-guidance.css'

export function BackendConnectionNotice({ onRecovered, target }: { onRecovered?: () => void; target?: HTMLElement | null }) {
  const api = window.sherlog?.backend
  const [status, setStatus] = useState<ConnectionStatus>({ state: 'starting', code: null })
  const [retrying, setRetrying] = useState(false)
  const retryLock = useRef(false)
  const generation = useRef(0)
  const notice = useRef<HTMLElement>(null)
  const restoreRetryFocus = useRef(false)
  function applyStatus(value: ConnectionStatus) {
    if (value.state === 'ready' && notice.current && (notice.current.contains(document.activeElement) || restoreRetryFocus.current && document.activeElement === document.body)) {
      const wizard = notice.current.closest('.analysis-wizard')
      const destination = wizard?.querySelector<HTMLElement>('.wizard-steps [aria-current="step"]:not(:disabled)')
        || wizard?.querySelector<HTMLElement>('#wizard-title')
        || [...document.querySelectorAll<HTMLElement>('[data-analysis-page] h1')].find(node => node.getClientRects().length > 0)
        || document.querySelector<HTMLElement>('.home-link')
      requestAnimationFrame(() => { if (destination?.isConnected) { if (!destination.matches('button,a,input,select,textarea,[tabindex]')) destination.tabIndex = -1; destination.focus({ preventScroll: true }) } })
    }
    if (value.state !== 'starting' && value.state !== 'stopping') restoreRetryFocus.current = false
    setStatus(value)
  }
  useEffect(() => {
    if (!api) return
    let active = true, pending = false
    const refresh = async () => {
      if (pending || retryLock.current) return
      pending = true
      const current = generation.current
      try { const value = await api.getConnectionStatus(); if (active && current === generation.current) applyStatus(value) }
      catch { if (active && current === generation.current) setStatus({ state: 'failed', code: 'BACKEND_UNAVAILABLE' }) }
      finally { pending = false }
    }
    void refresh()
    const timer = setInterval(() => void refresh(), 1000)
    return () => { active = false; generation.current++; retryLock.current = false; clearInterval(timer) }
  }, [api])
  async function retry() {
    if (!api || retryLock.current) return
    retryLock.current = true
    restoreRetryFocus.current = Boolean(notice.current?.contains(document.activeElement))
    const current = ++generation.current
    setRetrying(true); setStatus({ state: 'starting', code: null })
    try { const value = await api.restart(); if (current === generation.current) { applyStatus(value); if (value.state === 'ready') onRecovered?.() } }
    catch { if (current === generation.current) setStatus({ state: 'failed', code: 'BACKEND_UNAVAILABLE' }) }
    finally { if (current === generation.current) { retryLock.current = false; setRetrying(false) } }
  }
  const failed = status.state === 'failed' || status.state === 'stopped'
  if (!api || status.state === 'ready' || (!failed && !retrying)) return null
  const message = startupFailure(status.code)
  const content = <aside ref={notice} className="backend-connection-notice" aria-label="분석 엔진 연결" role="alert" hidden={!failed}>
    <AlertCircle className="backend-notice-icon" aria-hidden="true"/>
    <div className="backend-notice-message">
    <strong>{message.title}</strong>
    {message.action && <p>{message.action}</p>}<details><summary>해결 방법과 진단 코드</summary><span className="caption">진단 코드: {message.code}</span></details>
    </div>
    <Button variant="outline" size="sm" disabled={retrying} onClick={() => void retry()}>{retrying ? '다시 연결하는 중…' : '다시 연결'}</Button>
  </aside>
  return target === undefined ? content : target ? createPortal(content, target) : null
}
