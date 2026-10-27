import { useEffect, useState } from 'react'
import type { ConnectionStatus } from '../../../shared/backend'

export function BackendConnectionNotice() {
  const api = window.sherlog?.backend
  const [status, setStatus] = useState<ConnectionStatus>({ state: 'starting', code: null })
  useEffect(() => {
    if (!api) return
    let active = true
    const refresh = () => { void api.getConnectionStatus().then(value => { if (active) setStatus(value) }).catch(() => { if (active) setStatus({ state: 'failed', code: 'BACKEND_UNAVAILABLE' }) }) }
    refresh()
    const timer = setInterval(refresh, 1000)
    return () => { active = false; clearInterval(timer) }
  }, [api])
  if (!api || status.state === 'ready') return null
  const failed = status.state === 'failed' || status.state === 'stopped'
  return <div role={failed ? 'alert' : 'status'} style={{ position: 'fixed', bottom: 12, right: 16, zIndex: 1000,
    padding: '10px 14px', border: '1px solid var(--border, #bbb)', borderRadius: 8,
    background: 'var(--surface, #fff)', color: 'var(--text-primary, #222)', maxWidth: 440 }}>
    {failed ? '백엔드 연결에 실패했어요. Python 실행 환경과 결과 폴더를 확인해 주세요.' : '백엔드를 연결하고 있어요.'}
    {failed && <button type="button" onClick={() => { setStatus({ state: 'starting', code: null }); void api.restart().then(setStatus).catch(() => setStatus({ state: 'failed', code: 'BACKEND_UNAVAILABLE' })) }} style={{ marginLeft: 8 }}>연결 다시 시도</button>}
  </div>
}
