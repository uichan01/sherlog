import { seedKey, type ComparisonAdapter, type ComparisonCatalog, type ComparisonSeed } from './types.ts'

export function comparisonFixture(seed: ComparisonSeed): ComparisonCatalog {
  const times = seed.process === 'PROC' ? [3.2, 12.6, 8.1, 22.4, 33.8, 18.6, 9.7, 41.0] : [120.5, 32.9]
  const functions = seed.process === 'PROC' ? ['FUNCTION101','FUNCTION115','FUNCTION122','FUNCTION137','FUNCTION052','FUNCTION061','FUNCTION070','FUNCTION088'] : ['ISO_PLASMA','ISO_CHECK']
  const stepNumbers = seed.process === 'PROC' ? [1,2,3,4,5,6,7,8] : [2,5]
  const groups = Array.from({ length: 6 }, (_, index) => ({ id: `${seed.runId}:comparison-group-${index + 1}`, jobKey: `${seed.runId}:mock-job-${index + 1}`,
    module: index === 0 ? seed.module : `Module${index + 1} · 합성`, date: seed.date, recipe: seed.recipe, process: seed.process, profileId: seed.profileId, profileVersion: seed.profileVersion, access: 'available' as const,
    runs: Array.from({ length: 4 }, (_, runIndex) => ({ id: `mock-run-${index + 1}-${runIndex + 1}`, pairing: 'paired' as const, endStatus: runIndex === 3 ? 'aborted' as const : 'normal' as const,
      steps: times.map((base, stepIndex) => ({ key: `Step${String(stepNumbers[stepIndex]).padStart(2,'0')}:${functions[stepIndex]}`, occurrence: 1, label: `${seed.process} · Step ${stepNumbers[stepIndex]} ${functions[stepIndex]}`, unit: 's',
        value: runIndex === 3 ? 999 : Number(((index === 1 && ((seed.process === 'PROC' && stepIndex === 4) || (seed.process === 'POST' && stepIndex === 0)) ? seed.process === 'PROC' ? 39.2 : 127.1 : base + [0,0,-.05,.05,-.1,.1][index]) + (runIndex - 1) * .02).toFixed(3)) })) })) }))
  return { source: 'mock', seedKey: seedKey(seed), groups: [...groups,
    { ...structuredClone(groups[0]), id:'mock-incompatible-recipe', jobKey:'mock-other-recipe', recipe:`${seed.recipe}_OTHER` },
    { ...structuredClone(groups[0]), id:'mock-incompatible-profile', jobKey:'mock-other-profile', profileVersion:seed.profileVersion + 1 },
    { ...structuredClone(groups[0]), id:'mock-denied', jobKey:'mock-denied', module:'권한 없음 예시', access:'denied' },
    { ...structuredClone(groups[0]), id:'mock-no-runs', jobKey:'mock-no-runs', module:'완료 실행 없음 예시', runs:[] },
  ] }
}
export const createMockComparisonAdapter = (): ComparisonAdapter => ({ async load(seed, signal) {
  await new Promise<void>((resolve, reject) => { const timer = setTimeout(resolve, 100); signal.addEventListener('abort', () => { clearTimeout(timer); reject(new DOMException('Aborted','AbortError')) }, { once:true }) })
  if (signal.aborted) throw new DOMException('Aborted','AbortError')
  return comparisonFixture(seed)
} })
