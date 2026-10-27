import { creationKey, defaultRange, draftKey, type BaselineDraft, type CreatedBaseline, type CreationAdapter, type CreationScope, type RangeInput, type TrainingData } from './types.ts'
import { draftProblem, eligible, previews } from './ranges.ts'

interface State { data: TrainingData | null; draft: BaselineDraft; loading: boolean; saving: boolean; error: string; bulkError: string }
export function validTrainingData(data: TrainingData, scope: CreationScope): boolean {
  return data.source === 'mock' && data.scopeKey === creationKey(scope) && new Set(data.items.map(item => item.id)).size === data.items.length && new Set(data.runs.map(run => run.id)).size === data.runs.length &&
    data.items.every(item => Boolean(item.id && item.label) && typeof item.unit === 'string' && ['duration', 'parameter'].includes(item.category)) &&
    data.runs.every(run => Boolean(run.id && run.moduleId && run.profileId && run.recipe) && ['PROC', 'POST'].includes(run.processType) && typeof run.start === 'string' && Number.isFinite(run.duration) && run.duration >= 0 && ['completed', 'aborted', 'error'].includes(run.status) && run.values && Object.values(run.values).every(value => value === null || (typeof value === 'number' && Number.isFinite(value))))
}
export class CreationModel {
  private state: State
  private listeners = new Set<() => void>()
  private request = 0
  private abort?: AbortController
  private adapter: CreationAdapter
  private scope: CreationScope
  constructor(adapter: CreationAdapter, scope: CreationScope) {
    this.adapter = adapter; this.scope = structuredClone(scope)
    this.state = { data: null, draft: { name: `${scope.recipe}_정상기준`.slice(0, 60), runIds: [], ranges: {} }, loading: false, saving: false, error: '', bulkError: '' }
  }
  snapshot = () => this.state
  subscribe = (callback: () => void) => { this.listeners.add(callback); return () => { this.listeners.delete(callback) } }
  private patch(change: Partial<State>) { this.state = { ...this.state, ...change }; this.listeners.forEach(callback => callback()) }
  async load() {
    if (this.state.saving) return
    this.abort?.abort(); const signal = (this.abort = new AbortController()).signal; const request = ++this.request
    this.patch({ data: null, loading: true, error: '', bulkError: '' })
    try {
      const data = await this.adapter.load(structuredClone(this.scope), signal)
      if (request !== this.request) return
      if (!validTrainingData(data, this.scope)) throw new Error('Invalid training scope')
      const copy = structuredClone(data)
      this.patch({ data: copy, loading: false, draft: { ...this.state.draft, runIds: copy.runs.filter(run => eligible(run, this.scope)).map(run => run.id), ranges: Object.fromEntries(copy.items.filter(item => item.id !== 'retry').map(item => [item.id, defaultRange()])) } })
    } catch { if (request === this.request) this.patch({ loading: false, error: '합성 실행 목록을 불러오지 못했어요. 다시 조회해 주세요.' }) }
  }
  private editable() { return Boolean(this.state.data) && !this.state.loading && !this.state.saving }
  setName(name: string) { if (this.editable()) this.patch({ draft: { ...this.state.draft, name: name.slice(0, 60) }, error: '' }) }
  chooseRun(id: string, included: boolean) {
    if (!this.editable() || !this.state.data!.runs.some(run => run.id === id && eligible(run, this.scope))) return
    this.patch({ draft: { ...this.state.draft, runIds: included ? [...new Set([...this.state.draft.runIds, id])] : this.state.draft.runIds.filter(value => value !== id) }, error: '' })
  }
  resetRuns() { if (this.editable()) this.patch({ draft: { ...this.state.draft, runIds: this.state.data!.runs.filter(run => eligible(run, this.scope)).map(run => run.id) }, error: '' }) }
  chooseItem(id: string, included: boolean) {
    if (!this.editable() || !this.state.data!.items.some(item => item.id === id)) return
    const ranges = { ...this.state.draft.ranges }; if (included) ranges[id] = defaultRange(); else delete ranges[id]
    this.patch({ draft: { ...this.state.draft, ranges }, error: '' })
  }
  setRange(id: string, change: Partial<RangeInput>) {
    const old = this.state.draft.ranges[id]
    if (!this.editable() || !old) return
    if (change.mode !== undefined && !['auto', 'percent', 'manual'].includes(change.mode)) return
    if (change.automatic !== undefined && !['minmax', 'sigma'].includes(change.automatic)) return
    const ranges = { ...this.state.draft.ranges, [id]: { ...old, ...change } }
    this.patch({ draft: { ...this.state.draft, ranges }, error: '', bulkError: '' })
  }
  allPercent(text: string) {
    if (!this.editable()) return
    const number = Number(text)
    if (!text.trim() || !Number.isFinite(number) || number <= 0 || number > 50) { this.patch({ bulkError: '모두 적용할 비율은 0 초과 50 이하로 입력해 주세요.' }); return }
    this.patch({ draft: { ...this.state.draft, ranges: Object.fromEntries(Object.entries(this.state.draft.ranges).map(([id, input]) => [id, { ...input, mode: 'percent', percent: text }])) }, error: '', bulkError: '' })
  }
  allAuto() { if (this.editable()) this.patch({ draft: { ...this.state.draft, ranges: Object.fromEntries(Object.entries(this.state.draft.ranges).map(([id, input]) => [id, { ...input, mode: 'auto' }])) }, error: '', bulkError: '' }) }
  preview() { return this.state.data ? previews(this.state.data, this.scope, this.state.draft) : [] }
  blockedReason(): string {
    if (this.state.loading) return '학습 실행을 조회하고 있어요.'
    if (this.state.saving) return '세션에 저장하고 있어요.'
    if (!this.state.data) return '학습 실행을 다시 조회해 주세요.'
    if (this.state.error) return '실패한 저장을 다시 확인하거나 입력을 바꿔 주세요.'
    if (this.state.bulkError) return this.state.bulkError
    return draftProblem(this.state.data, this.scope, this.state.draft)
  }
  clearSaveError() { if (this.editable()) this.patch({ error: '' }) }
  async save(): Promise<CreatedBaseline | null> {
    if (this.blockedReason()) return null
    this.abort?.abort(); const signal = (this.abort = new AbortController()).signal; const request = ++this.request
    const draft = structuredClone({ ...this.state.draft, name: this.state.draft.name.trim() }); const data = structuredClone(this.state.data!)
    this.patch({ saving: true, error: '' })
    try {
      const result = await this.adapter.save(structuredClone(this.scope), data, draft, signal)
      if (request !== this.request) return null
      const base = result.baseline
      if (result.source !== 'mock' || result.scopeKey !== creationKey(this.scope) || result.draftKey !== draftKey(draft) || draftKey(result.draft) !== draftKey(draft) || !base.id.startsWith('MOCK-BASELINE-') || base.name !== draft.name || !Number.isSafeInteger(base.version) || base.version < 1 || base.moduleId !== this.scope.reading.logs.moduleId || base.profileId !== this.scope.reading.profile.id || base.recipe !== this.scope.recipe || base.processType !== this.scope.processType || base.trainingCount !== draft.runIds.length || base.excludedCount !== data.runs.length - draft.runIds.length || JSON.stringify(result.preview) !== JSON.stringify(previews(data, this.scope, draft))) throw new Error('Invalid saved baseline')
      this.patch({ saving: false }); return structuredClone(result)
    } catch { if (request === this.request) this.patch({ saving: false, error: '세션 저장을 완료하지 못했어요. 입력을 보존했으니 다시 확인해 주세요.' }); return null }
  }
  dispose = () => { this.abort?.abort(); this.request++ }
}
