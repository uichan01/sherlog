import type { BaselineAdapter } from '../baseline-selection/types.ts'
import type { CreatedBaseline } from './types.ts'

export function createSessionBaselineStore(base: BaselineAdapter) {
  const saved = new Map<string, CreatedBaseline>()
  const adapter: BaselineAdapter = { ...base, async load(...args) {
    const result = await base.load(...args)
    return { ...result, baselines: [...result.baselines, ...structuredClone([...saved.values()].map(item => item.baseline))] }
  } }
  return { adapter, add(result: CreatedBaseline) { saved.set(result.baseline.id, structuredClone(result)) } }
}
