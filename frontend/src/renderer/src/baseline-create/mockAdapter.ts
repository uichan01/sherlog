import { creationKey, draftKey, type CreationAdapter } from './types.ts'
import { makeTrainingData } from './fixtures.ts'
import { draftProblem, previews } from './ranges.ts'

async function wait(signal: AbortSignal) { await new Promise<void>((resolve, reject) => {
  const abort = () => { clearTimeout(timer); reject(new DOMException('Aborted', 'AbortError')) }
  const timer = setTimeout(() => { signal.removeEventListener('abort', abort); resolve() }, 250)
  if (signal.aborted) abort(); else signal.addEventListener('abort', abort, { once: true })
}) }
export function createMockCreationAdapter(): CreationAdapter {
  return { source: 'mock', async load(scope, signal) { await wait(signal); return makeTrainingData(scope) },
    async save(scope, data, draft, signal) {
      await wait(signal)
      if (data.scopeKey !== creationKey(scope) || draftProblem(data, scope, draft)) throw new Error('Invalid training selection')
      return { source: 'mock', scopeKey: creationKey(scope), draftKey: draftKey(draft), draft: structuredClone(draft), preview: previews(data, scope, draft),
        baseline: { id: `MOCK-BASELINE-${scope.id}`, name: draft.name, version: 1, moduleId: scope.reading.logs.moduleId, profileId: scope.reading.profile.id, recipe: scope.recipe, processType: scope.processType, trainingCount: draft.runIds.length, excludedCount: data.runs.length - draft.runIds.length },
      }
    },
  }
}
