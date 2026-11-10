import { requestKey, type ConfirmationAdapter } from './types.ts'

export function createMockConfirmationAdapter(): ConfirmationAdapter {
  return { source: 'mock', async previewStart(request, signal) {
    await new Promise<void>((resolve, reject) => {
      const abort = () => { clearTimeout(timer); reject(new DOMException('Aborted', 'AbortError')) }
      const timer = setTimeout(() => { signal.removeEventListener('abort', abort); resolve() }, 300)
      if (signal.aborted) abort(); else signal.addEventListener('abort', abort, { once: true })
    })
    return { kind: 'mock-request-preview', source: 'mock', requestKey: requestKey(request), request: structuredClone(request) }
  } }
}
