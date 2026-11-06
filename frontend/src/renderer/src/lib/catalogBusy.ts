import type { BackendResult } from '../../../shared/backend.ts'

// -341: the BE runs at most 2 path scans at once (CatalogRunner). Closing 모듈·경로 관리 after a save overlaps the dialog's
// last check (IPC is not cancelled), the App settings reload's -315 check and the log selection reload, so one gets BUSY.
// Busy is not a path problem: wait once and ask again, and if it is still busy say so instead of 확인 실패.
export const BUSY_RETRY_MS = 800
export const BUSY_CHECK = '경로 조회가 바쁨 · 잠시 뒤 다시 확인'

export async function retryBusy<T>(request: () => Promise<BackendResult<T>>, signal: AbortSignal, delay = BUSY_RETRY_MS): Promise<BackendResult<T>> {
  const first = await request()
  if (first.ok || first.error.code !== 'BUSY') return first
  await new Promise<void>((resolve, reject) => {
    const stop = () => { clearTimeout(timer); reject(new DOMException('Aborted', 'AbortError')) }
    const timer = setTimeout(() => { signal.removeEventListener('abort', stop); resolve() }, delay)
    if (signal.aborted) stop(); else signal.addEventListener('abort', stop, { once: true })
  })
  return request()
}
