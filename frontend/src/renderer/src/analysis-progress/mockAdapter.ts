import { requestKey } from '../analysis-confirmation/types.ts'
import { STAGES, type ProgressAdapter, type ProgressSnapshot, type Scenario } from './types.ts'

export function createMockProgressAdapter({ delay = 250, stageMs = 1800 } = {}): ProgressAdapter {
  const runs = new Map<string, { snapshot: ProgressSnapshot; started: number; scenario: Scenario; skip: boolean; file: string }>()
  async function wait(signal: AbortSignal) {
    await new Promise<void>((resolve, reject) => {
      const abort = () => { clearTimeout(timer); reject(new DOMException('Aborted', 'AbortError')) }
      const timer = setTimeout(() => { signal.removeEventListener('abort', abort); resolve() }, delay)
      if (signal.aborted) abort(); else signal.addEventListener('abort', abort, { once: true })
    })
  }
  function current(runId: string) {
    const run = runs.get(runId)
    if (!run) throw new Error('Unknown mock run')
    const s = run.snapshot
    if (s.status !== 'running') return structuredClone(s)
    const elapsed = Date.now() - run.started
    const count = Math.min(5, Math.floor(elapsed / stageMs))
    const failed = run.scenario !== 'success' && count >= 2
    s.revision++; s.elapsedMs = elapsed
    s.percent = failed ? 40 : Math.min(100, Math.floor(elapsed / (stageMs * 5) * 100))
    s.status = failed ? run.scenario === 'partial' ? 'partial' : 'failed' : count === 5 ? 'completed' : 'running'
    s.resultAvailable = s.status === 'completed' || s.status === 'partial'
    s.failure = failed ? { stage: 'pair', file: run.file, message: '실행 짝 맞추기에 실패한 합성 상황이에요. 실제 로그 오류가 아니에요.' } : null
    s.stages = STAGES.map((id, index) => ({ id, status: failed && index === 2 ? 'failed' : failed && index > 2 ? 'pending' : index < count ? id === 'compare' && run.skip ? 'skipped' : 'completed' : index === count ? 'running' : 'pending', elapsedMs: Math.max(0, Math.min(stageMs, elapsed - index * stageMs)) }))
    return structuredClone(s)
  }
  return { source: 'mock', async start(request, scenario, signal) {
    await wait(signal)
    // Keep only the latest session fixture; no persistent job or backend resource.
    runs.clear()
    const runId = `mock-${crypto.randomUUID()}`
    const snapshot: ProgressSnapshot = { source: 'mock', runId, requestKey: requestKey(request), revision: 0, status: 'running', percent: 0, elapsedMs: 0, stages: STAGES.map((id, i) => ({ id, status: i ? 'pending' : 'running', elapsedMs: 0 })), resultAvailable: false, failure: null }
    runs.set(runId, { snapshot, started: Date.now(), scenario, skip: request.selection.explicitErrorsOnly, file: request.selection.reading.preview.rows[0].fileName })
    return structuredClone(snapshot)
  }, async read(runId, signal) { await wait(signal); return current(runId) }, async cancel(runId, signal) {
    await wait(signal)
    const latest = current(runId)
    if (latest.status === 'running') {
      latest.status = 'cancelled'; latest.revision++; latest.resultAvailable = false
      latest.stages = latest.stages.map(row => row.status === 'running' ? { ...row, status: 'pending' } : row)
      runs.get(runId)!.snapshot = structuredClone(latest)
    }
    return latest
  } }
}
