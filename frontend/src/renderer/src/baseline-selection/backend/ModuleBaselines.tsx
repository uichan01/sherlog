import { useEffect, useSyncExternalStore } from 'react'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { ApiBaselineChoice } from '../../../../shared/api-types.ts'
import type { ModuleTarget } from '../../log-selection/types.ts'
import { Card } from '../../components/ui/card'
import { Button } from '../../components/ui/button'

// -322: each other checked module uses its own saved default baselines or none (no per-module picker yet)
type Api = Pick<BackendApi, 'getSettings' | 'listBaselines'>
export interface TargetBaseline { moduleId: string; name: string; defaults: ApiBaselineChoice[]; missing: number; use: 'default' | 'none' }
interface State { loading: boolean; error: string; rows: TargetBaseline[] }
export class ModuleBaselinesModel {
  private state: State = { loading: false, error: '', rows: [] }
  private listeners = new Set<() => void>(); private serial = 0
  private api: Api; private targets: ModuleTarget[]; private profile: string
  constructor(api: Api, targets: ModuleTarget[], profile: string) { this.api = api; this.targets = structuredClone(targets); this.profile = profile }
  snapshot = () => this.state
  subscribe = (fn: () => void) => { this.listeners.add(fn); return () => { this.listeners.delete(fn) } }
  private patch(change: Partial<State>) { this.state = { ...this.state, ...change }; this.listeners.forEach(fn => fn()) }
  async load() {
    const serial = ++this.serial; this.patch({ loading: true, error: '' })
    try {
      const settings = await this.api.getSettings({}); if (!settings.ok) throw Error(`설정 조회 실패 (${settings.error.code})`)
      const rows: TargetBaseline[] = []
      for (const target of this.targets) {
        const module = settings.data.modules.find(row => row.module_id === target.moduleId)
        // defaults belong to the module's default profile; another profile cannot use them
        const ids = module && module.default_profile_version === this.profile ? module.default_baselines : []
        const found: ApiBaselineChoice[] = []
        let cursor: string | undefined
        while (ids.length) {
          const page = await this.api.listBaselines({ query: { module_id: target.moduleId, profile_version: this.profile, limit: 100, ...(cursor ? { cursor } : {}) } })
          if (!page.ok) throw Error(`${target.name}: 정상 기준 조회 실패 (${page.error.code})`)
          for (const item of page.data.items) if (ids.includes(item.baseline_id)) found.push({ recipe: item.recipe, process_type: item.process_type, baseline_id: item.baseline_id })
          cursor = page.data.page.next_cursor || undefined
          if (!cursor) break
        }
        rows.push({ moduleId: target.moduleId, name: target.name, defaults: found, missing: ids.length - found.length, use: found.length ? 'default' : 'none' })
      }
      if (serial === this.serial) this.patch({ rows, loading: false })
    } catch (error) { if (serial === this.serial) this.patch({ loading: false, error: error instanceof Error ? error.message : '정상 기준 조회 실패' }) }
  }
  choose(moduleId: string, use: 'default' | 'none') { this.patch({ rows: this.state.rows.map(row => row.moduleId === moduleId && (use === 'none' || row.defaults.length) ? { ...row, use } : row) }) }
  reason() { return this.state.loading ? '다른 모듈의 기본 정상 기준 조회 중' : this.state.error ? '다른 모듈의 정상 기준 다시 조회 필요' : '' }
  choices(): Record<string, ApiBaselineChoice[]> { return Object.fromEntries(this.state.rows.map(row => [row.moduleId, row.use === 'default' ? structuredClone(row.defaults) : []])) }
  dispose = () => { this.serial++ }
}

export function ModuleBaselines({ model }: { model: ModuleBaselinesModel }) {
  const state = useSyncExternalStore(model.subscribe, model.snapshot)
  useEffect(() => { void model.load(); return model.dispose }, [model])
  return <Card className="selection-panel module-baselines" role="region" aria-labelledby="module-baselines-title">
    <h3 id="module-baselines-title" className="label-1">다른 모듈의 정상 기준</h3>
    <p className="caption">위 선택은 첫 모듈에만 적용 · 다른 모듈은 분석 설정에 저장한 모듈 기본 기준 또는 비교 안 함</p>
    {state.loading && <p role="status">기본 정상 기준 조회 중…</p>}
    {state.error && <p role="alert">{state.error} <Button size="sm" variant="outline" onClick={() => void model.load()}>다시 조회</Button></p>}
    {!state.loading && !state.error && <table className="sl-table"><thead><tr><th scope="col">모듈</th><th scope="col">비교 기준</th></tr></thead>
      <tbody>{state.rows.map(row => <tr key={row.moduleId}><th scope="row">{row.name}</th><td>
        <div role="radiogroup" aria-label={`${row.name} 정상 기준`} className="module-baseline-choice">
          <label><input type="radio" name={`baseline-${row.moduleId}`} checked={row.use === 'default'} disabled={!row.defaults.length} onChange={() => model.choose(row.moduleId, 'default')} />{row.defaults.length ? `모듈 기본 기준 ${row.defaults.length}개` : '모듈 기본 기준 없음'}</label>
          <label><input type="radio" name={`baseline-${row.moduleId}`} checked={row.use === 'none'} onChange={() => model.choose(row.moduleId, 'none')} />비교 안 함</label>
        </div>
        {row.missing > 0 && <span className="caption">저장된 기본 기준 {row.missing}개를 이 프로파일에서 찾지 못함</span>}
      </td></tr>)}</tbody></table>}
  </Card>
}
