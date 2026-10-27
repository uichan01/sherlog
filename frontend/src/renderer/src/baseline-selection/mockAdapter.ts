import { MOCK_BASELINES } from './fixtures.ts'
import { readingKey, type BaselineAdapter } from './types.ts'

export function createMockBaselineAdapter(): BaselineAdapter {
  return { source: 'mock', async load(reading, signal) {
    await new Promise<void>((resolve, reject) => {
      if (signal.aborted) { reject(new DOMException('Aborted', 'AbortError')); return }
      const abort = () => { clearTimeout(timer); reject(new DOMException('Aborted', 'AbortError')) }
      const timer = setTimeout(() => { signal.removeEventListener('abort', abort); resolve() }, 250)
      signal.addEventListener('abort', abort, { once: true })
    })
    return {
      source: 'mock', readingKey: readingKey(reading),
      recipes: reading.logs.summary.recipes.map((recipe, index) => ({ recipe, processType: 'PROC', executionCount: index === 0 ? 8 : 4 })),
      baselines: structuredClone(MOCK_BASELINES),
    }
  } }
}
