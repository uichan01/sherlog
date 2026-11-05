import type { BackendResult } from '../../../../shared/backend.ts'
import type { ApiBaselineChoice, ApiProfileValidation } from '../../../../shared/api-types.ts'
import type { ModuleTarget } from '../../log-selection/types.ts'
import { reportAllows, type ProfileApi } from './model.ts'

// -322: one approved profile is checked on every other checked module, on that module's first date
export type TargetResult = 'waiting' | 'checking' | 'ok' | 'alarm' | 'warnings' | 'failed' | 'excluded'
export interface TargetCheck { target: ModuleTarget; result: TargetResult; allowAlarm: boolean; warningsAccepted: boolean; live: ApiProfileValidation | null; error: string }
export interface BackendTarget extends ModuleTarget { allow_alarm_unavailable: boolean; validation: ApiProfileValidation; baselines?: ApiBaselineChoice[] }
interface State { profile: string; running: boolean; checks: TargetCheck[] }
type Api = Pick<ProfileApi, 'getProfile' | 'validateProfile'>

function data<T>(response: BackendResult<T>): { value: T; etag: string } {
  if (!response.ok) throw Error(`표본 검증 요청 실패 (${response.error.code})`)
  if (!response.etag) throw Error('편집 토큰(ETag) 없음 · 다시 검증')
  return { value: response.data, etag: response.etag }
}
const alarmMissing = (live: ApiProfileValidation) => {
  const alarm = live.report.log_types.find(row => row.log_type === 'alarm')
  return !alarm || alarm.verdict === 'none' || Object.keys(alarm.failed_files || {}).length > 0
}
function verdict(check: TargetCheck): TargetResult {
  const live = check.live!
  if (reportAllows(live)) return live.warnings.length && !check.warningsAccepted ? 'warnings' : 'ok'
  return live.report.can_proceed && !check.allowAlarm && alarmMissing(live) ? 'alarm' : 'failed'
}
export class ModuleChecksModel {
  private state: State
  private api: Api; private serial = 0
  private listeners = new Set<() => void>()
  constructor(api: Api, targets: ModuleTarget[]) {
    this.api = api
    this.state = { profile: '', running: false, checks: targets.map(target => ({ target: structuredClone(target), result: 'waiting', allowAlarm: false, warningsAccepted: false, live: null, error: '' })) }
  }
  snapshot = () => this.state
  subscribe = (fn: () => void) => { this.listeners.add(fn); return () => { this.listeners.delete(fn) } }
  private patch(change: Partial<State>) { this.state = { ...this.state, ...change }; this.listeners.forEach(fn => fn()) }
  private update(id: string, change: Partial<TargetCheck>) { this.patch({ checks: this.state.checks.map(row => row.target.moduleId === id ? { ...row, ...change } : row) }) }
  // checks every module still waiting (all of them when the profile changed); returns when none is left to run
  async run(profile: string) {
    if (this.state.running) return
    const serial = ++this.serial
    if (profile !== this.state.profile) this.patch({ profile, checks: this.state.checks.map(row => ({ ...row, result: row.result === 'excluded' ? 'excluded' : 'waiting', live: null, error: '', warningsAccepted: false })) })
    this.patch({ running: true })
    for (const row of this.state.checks.filter(check => check.result === 'waiting')) {
      if (serial !== this.serial) return
      await this.check(row.target.moduleId, profile, serial)
    }
    if (serial === this.serial) this.patch({ running: false })
  }
  private async check(id: string, profile: string, serial: number) {
    const row = this.state.checks.find(check => check.target.moduleId === id)!, date = row.target.dates[0], allow = row.allowAlarm
    this.update(id, { result: 'checking', error: '', live: null })
    try {
      // the latest tag each time: checking another module re-saves the profile's last validation
      const detail = data(await this.api.getProfile({ query: { profile_version: profile } }))
      const { value: live } = data(await this.api.validateProfile({ query: { profile_version: profile }, if_match: detail.etag, body: { selection: { module_id: id, target_date: date }, allow_alarm_unavailable: allow } }))
      if (serial !== this.serial) return
      const root = Object.entries(live.roots).find(([key]) => key !== 'alarm')?.[1]
      if (live.selection.module_id !== id || live.selection.target_date !== date || live.report.profile_version !== profile || live.allow_alarm_unavailable !== allow || !root || root.path_template.replaceAll('{날짜}', date) !== row.target.resolvedPath)
        throw Error('모듈·날짜·경로와 검증 결과가 다름 · 로그 선택에서 다시 확인')
      const next = { ...this.state.checks.find(check => check.target.moduleId === id)!, live: structuredClone(live) }
      this.update(id, { live: next.live, result: verdict(next) })
    } catch (error) {
      if (serial === this.serial) this.update(id, { result: 'failed', error: error instanceof Error ? error.message : '표본 검증 실패' })
    }
  }
  async allowAlarm(id: string) {
    if (this.state.running || !this.state.profile) return
    this.update(id, { allowAlarm: true, result: 'waiting' }); await this.run(this.state.profile)
  }
  acceptWarnings(id: string) {
    const row = this.state.checks.find(check => check.target.moduleId === id)
    if (!row || row.result !== 'warnings' || this.state.running) return
    this.update(id, { warningsAccepted: true, result: 'ok' })
  }
  retry(id: string) { if (!this.state.running && this.state.checks.some(row => row.target.moduleId === id && row.result === 'failed')) this.update(id, { result: 'waiting', live: null, error: '' }) }
  exclude(id: string, value: boolean) {
    if (this.state.running) return
    this.update(id, value ? { result: 'excluded' } : { result: 'waiting', live: null, error: '' })
  }
  reason(profile: string) {
    if (this.state.running) return '다른 모듈 표본 검증 중'
    if (profile !== this.state.profile || this.state.checks.some(row => row.result === 'waiting')) return '다른 모듈 표본 검증 필요'
    const open = this.state.checks.find(row => !['ok', 'excluded'].includes(row.result))
    return open ? `${open.target.name}: 표본 검증 결과 확인 · 해결하거나 이번 분석에서 빼기` : ''
  }
  // only when reason() is empty: every module passed or was left out on purpose
  targets(): BackendTarget[] {
    return this.state.checks.filter(row => row.result === 'ok').map(row => ({ ...structuredClone(row.target), allow_alarm_unavailable: row.live!.allow_alarm_unavailable, validation: structuredClone(row.live!) }))
  }
  excluded() { return this.state.checks.filter(row => row.result === 'excluded').map(row => structuredClone(row.target)) }
  dispose = () => { this.serial++ }
}
