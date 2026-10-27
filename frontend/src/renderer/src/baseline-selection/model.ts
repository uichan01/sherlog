import type { ReadingSelection } from '../parsing-profile/types.ts'
import { readingKey, scopeKey, type BaselineAdapter, type BaselineCatalog, type BaselineOption, type ComparisonSelection, type RecipeScope } from './types.ts'

interface State { loading: boolean; error: string; catalog: BaselineCatalog | null; selected: Record<string, string | null> }
const count = (n: number) => Number.isSafeInteger(n) && n >= 0
export function validCatalog(catalog: BaselineCatalog, reading: ReadingSelection): boolean {
  return catalog.source === 'mock' && catalog.readingKey === readingKey(reading) &&
    new Set(catalog.recipes.map(scopeKey)).size === catalog.recipes.length &&
    catalog.recipes.every(row => Boolean(row.recipe.trim()) && ['PROC', 'POST'].includes(row.processType) && count(row.executionCount)) &&
    new Set(catalog.baselines.map(row => row.id)).size === catalog.baselines.length &&
    catalog.baselines.every(row => Boolean(row.id && row.name && row.moduleId && row.profileId && row.recipe) && ['PROC', 'POST'].includes(row.processType) && count(row.version) && row.version > 0 && count(row.trainingCount) && row.trainingCount > 0 && count(row.excludedCount))
}
export class BaselineModel {
  private state: State = { loading: false, error: '', catalog: null, selected: {} }
  private listeners = new Set<() => void>()
  private request = 0
  private abort?: AbortController
  private adapter: BaselineAdapter
  private reading: ReadingSelection
  constructor(adapter: BaselineAdapter, reading: ReadingSelection) { this.adapter = adapter; this.reading = structuredClone(reading) }
  snapshot = () => this.state
  subscribe = (callback: () => void) => { this.listeners.add(callback); return () => { this.listeners.delete(callback) } }
  private patch(change: Partial<State>) { this.state = { ...this.state, ...change }; this.listeners.forEach(callback => callback()) }
  async load() {
    this.abort?.abort(); const signal = (this.abort = new AbortController()).signal
    const request = ++this.request
    this.patch({ loading: true, error: '', catalog: null, selected: {} })
    try {
      const catalog = await this.adapter.load(structuredClone(this.reading), signal)
      if (request !== this.request) return
      if (!validCatalog(catalog, this.reading)) throw new Error('Mismatched catalog')
      // 저장된 기본값 계약이 없어 자동으로 기준을 선택하지 않는다.
      this.patch({ loading: false, catalog: structuredClone(catalog), selected: Object.fromEntries(catalog.recipes.map(row => [scopeKey(row), null])) })
    } catch { if (request === this.request) this.patch({ loading: false, error: '정상 기준 목록을 불러오지 못했어요. 다시 조회해 주세요.' }) }
  }
  options(row: RecipeScope): BaselineOption[] {
    return this.state.catalog?.baselines.filter(item => item.moduleId === this.reading.logs.moduleId && item.profileId === this.reading.profile.id && item.recipe === row.recipe && item.processType === row.processType) || []
  }
  choose(key: string, id: string | null) {
    if (this.blockedReason()) return
    const row = this.state.catalog?.recipes.find(item => scopeKey(item) === key)
    if (!row || (id !== null && !this.options(row).some(item => item.id === id))) return
    this.patch({ selected: { ...this.state.selected, [key]: id } })
  }
  useCreatedBaseline(item: BaselineOption) {
    const catalog = this.state.catalog
    if (!catalog || this.blockedReason() || !item.id.startsWith('MOCK-BASELINE-') || item.moduleId !== this.reading.logs.moduleId || item.profileId !== this.reading.profile.id) return
    const row = catalog.recipes.find(row => row.recipe === item.recipe && row.processType === item.processType)
    if (!row) return
    this.patch({ catalog: { ...catalog, baselines: [...catalog.baselines.filter(base => base.id !== item.id), structuredClone(item)] }, selected: { ...this.state.selected, [scopeKey(row)]: item.id } })
  }
  blockedReason(): string {
    if (this.state.loading) return '레시피와 정상 기준을 조회하고 있어요.'
    if (this.state.error) return '목록을 다시 조회해 주세요. 조회 실패를 기준 없음으로 처리하지 않아요.'
    if (!this.state.catalog) return '비교 기준 조회 전이에요.'
    return ''
  }
  selection(skipAll = false): ComparisonSelection | null {
    if (this.blockedReason()) return null
    const choices = this.state.catalog!.recipes.map(row => {
      const selected = !skipAll && this.options(row).find(item => item.id === this.state.selected[scopeKey(row)])
      return { recipe: row.recipe, processType: row.processType, baseline: selected ? { id: selected.id, name: selected.name, version: selected.version } : null }
    })
    if (skipAll) this.patch({ selected: Object.fromEntries(choices.map(row => [scopeKey(row), null])) })
    return structuredClone({ version: 1, reading: this.reading, choices, explicitErrorsOnly: choices.every(row => row.baseline === null), dataSource: 'mock' })
  }
  dispose = () => { this.request++; this.abort?.abort() }
}
