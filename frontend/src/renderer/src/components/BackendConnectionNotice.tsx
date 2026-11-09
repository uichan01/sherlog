import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { AlertCircle, LoaderCircle } from 'lucide-react'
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
  if (!api || status.state === 'ready') return null
  const failed = status.state === 'failed' || status.state === 'stopped'
  const message = startupFailure(status.code)
  const content = <aside ref={notice} className="backend-connection-notice" aria-label="분석 엔진 연결" role={failed ? 'alert' : 'status'}>
    {failed ? <AlertCircle className="backend-notice-icon" aria-hidden="true"/> : <LoaderCircle className="backend-notice-icon" aria-hidden="true"/>}
    <div className="backend-notice-message">
    <strong>{failed ? message.title : status.state === 'stopping' ? '분석 엔진 종료 중' : '분석 엔진 연결 중'}</strong>
    {failed && <><p>{message.action}</p><details><summary>해결 방법과 진단 코드</summary><p>반복되는 경우 진단 코드와 발생 시점을 담당자에게 전달 필요 · 기존 결과는 보존하고, 결과 폴더를 임의로 삭제하거나 덮어쓰기 금지</p><span className="caption">진단 코드: {message.code}</span><p>설치본에는 Python이 포함됨 · 별도로 Python을 설치할 필요는 없음</p></details></>}
    </div>
    {(failed || retrying) && <Button variant="outline" size="sm" disabled={retrying} onClick={() => void retry()}>{retrying ? '다시 연결하는 중…' : '다시 연결'}</Button>}
  </aside>
  return target === undefined ? content : target ? createPortal(content, target) : null
}
