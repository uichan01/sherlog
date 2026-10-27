import { LOG_TYPES } from '../parsing-profile/types.ts'
import { candidateKey, launchKey, type ReviewAdapter, type ReviewApproval, type ReviewCandidate, type ReviewLaunch, type ReviewReport, type ReviewRule } from './types.ts'

interface State { candidate: ReviewCandidate | null; report: ReviewReport | null; busy: 'idle' | 'proposing' | 'validating' | 'approving'; feedback: string; accepted: boolean; error: string; failedAction: 'propose' | 'validate' | 'approve' | null }
const integer = (n: number) => Number.isSafeInteger(n) && n >= 0
export function validLaunch(launch: ReviewLaunch): boolean {
  return Boolean(launch.id && launch.name.trim()) && launch.name.length <= 60 && LOG_TYPES.every(kind => Array.isArray(launch.samples[kind]) && launch.samples[kind].length > 0 && launch.samples[kind].every(name => typeof name === 'string' && name.trim()))
}
export function validCandidate(candidate: ReviewCandidate, launch: ReviewLaunch, version: number): boolean {
  return candidate.source === 'mock' && candidate.launchKey === launchKey(launch) && Boolean(candidate.id) && candidate.name === launch.name.trim() && candidate.version === version &&
    candidate.rules.length > 0 && candidate.rules.length <= 64 && new Set(candidate.rules.map(rule => rule.id)).size === candidate.rules.length &&
    LOG_TYPES.every(kind => candidate.rules.some(rule => rule.kind === kind && rule.required)) &&
    candidate.rules.every(rule => Boolean(rule.id && rule.label) && LOG_TYPES.includes(rule.kind) && typeof rule.pattern === 'string' && rule.pattern.length <= 2000 && ['extract', 'ignore'].includes(rule.mode) && typeof rule.required === 'boolean' && typeof rule.reason === 'string')
}
export function validReport(report: ReviewReport, candidate: ReviewCandidate): boolean {
  return report.source === 'mock' && report.candidateKey === candidateKey(candidate) && typeof report.canProceed === 'boolean' &&
    LOG_TYPES.every(kind => integer(report.counts[kind].sampled) && report.counts[kind].sampled > 0 && report.counts[kind].sampled <= 200 && integer(report.counts[kind].parsed) && report.counts[kind].parsed <= report.counts[kind].sampled) &&
    (!report.canProceed || (LOG_TYPES.every(kind => report.counts[kind].parsed > 0) && candidate.rules.filter(rule => rule.required).every(rule => rule.mode === 'extract' && Boolean(rule.pattern.trim())))) &&
    report.rules.length === candidate.rules.length && new Set(report.rules.map(rule => rule.id)).size === report.rules.length &&
    report.rules.every(rule => candidate.rules.some(item => item.id === rule.id) && integer(rule.sampled) && rule.sampled <= 200 && integer(rule.matched) && rule.matched <= rule.sampled && ['pass', 'review', 'ignored'].includes(rule.status)) &&
    Array.isArray(report.warnings) && report.warnings.every(value => typeof value === 'string') && integer(report.occurrenceCount) && integer(report.responseCount)
}
export class ReviewModel {
  private state: State = { candidate: null, report: null, busy: 'idle', feedback: '', accepted: false, error: '', failedAction: null }
  private listeners = new Set<() => void>()
  private request = 0
  private abort?: AbortController
  private adapter: ReviewAdapter
  private launch: ReviewLaunch
  constructor(adapter: ReviewAdapter, launch: ReviewLaunch) { this.adapter = adapter; this.launch = structuredClone(launch) }
  snapshot = () => this.state
  subscribe = (callback: () => void) => { this.listeners.add(callback); return () => { this.listeners.delete(callback) } }
  private patch(change: Partial<State>) { this.state = { ...this.state, ...change }; this.listeners.forEach(callback => callback()) }
  private start(busy: State['busy']) { this.abort?.abort(); this.abort = new AbortController(); const request = ++this.request; this.patch({ busy, accepted: false, error: '', failedAction: null }); return { request, signal: this.abort.signal } }
  setFeedback(feedback: string) { if (this.state.busy === 'idle') this.patch({ feedback: feedback.slice(0, 1000) }) }
  async propose() {
    if (this.state.busy === 'approving') return
    if (!validLaunch(this.launch)) { this.patch({ error: '이름과 세 종류 샘플 구성을 확인해 주세요.', failedAction: 'propose' }); return }
    const { request, signal } = this.start('proposing'); const version = (this.state.candidate?.version || 0) + 1
    this.patch({ report: null })
    try {
      const candidate = await this.adapter.propose(structuredClone(this.launch), version, this.state.feedback, signal)
      if (request !== this.request) return
      if (!validCandidate(candidate, this.launch, version)) throw new Error('Invalid candidate')
      this.patch({ candidate: structuredClone(candidate), busy: 'idle' })
    } catch { if (request === this.request) this.patch({ busy: 'idle', error: '목업 후보를 준비하지 못했어요. 다시 요청해 주세요.', failedAction: 'propose' }) }
  }
  editRule(id: string, change: Pick<Partial<ReviewRule>, 'pattern' | 'mode'>) {
    if (!this.state.candidate || ['proposing', 'approving'].includes(this.state.busy)) return
    if (change.pattern !== undefined && change.pattern.length > 2000) return
    if (change.mode !== undefined && !['extract', 'ignore'].includes(change.mode)) return
    if (!this.state.candidate.rules.some(rule => rule.id === id)) return
    this.abort?.abort(); this.request++
    const candidate = { ...this.state.candidate, rules: this.state.candidate.rules.map(rule => rule.id === id ? { ...rule, ...change } : rule) }
    this.patch({ candidate, report: null, busy: 'idle', accepted: false, error: '', failedAction: null })
  }
  draftProblem(): string {
    if (!this.state.candidate) return '먼저 목업 후보를 준비해 주세요.'
    if (this.state.candidate.rules.some(rule => rule.mode === 'extract' && !rule.pattern.trim())) return '추출할 규칙의 패턴을 입력해 주세요.'
    return ''
  }
  async validate() {
    if (!this.state.candidate || ['proposing', 'approving'].includes(this.state.busy) || this.draftProblem()) return
    const candidate = structuredClone(this.state.candidate); const { request, signal } = this.start('validating'); this.patch({ report: null })
    try {
      const report = await this.adapter.validate(candidate, signal)
      if (request !== this.request) return
      if (!validReport(report, candidate)) throw new Error('Invalid report')
      this.patch({ report: structuredClone(report), busy: 'idle' })
    } catch { if (request === this.request) this.patch({ busy: 'idle', error: '목업 검증을 완료하지 못했어요. 다시 검증해 주세요.', failedAction: 'validate' }) }
  }
  acceptWarnings(accepted: boolean) { if (this.state.report && this.state.busy === 'idle') this.patch({ accepted }) }
  blockedReason(): string {
    if (this.state.busy !== 'idle') return '진행 중인 요청이 끝날 때까지 기다려 주세요.'
    if (this.state.error) return '실패한 요청을 다시 확인해 주세요.'
    if (this.draftProblem()) return this.draftProblem()
    if (!this.state.report || this.state.report.candidateKey !== candidateKey(this.state.candidate!)) return '현재 규칙을 검증한 뒤 승인할 수 있어요.'
    if (!this.state.report.canProceed) return '필수 규칙을 추출 모드로 복구하고 다시 검증해 주세요.'
    if (!this.state.accepted) return '검증 경고와 목업 저장 범위를 확인해 주세요.'
    return ''
  }
  async approve(): Promise<ReviewApproval | null> {
    if (this.blockedReason()) return null
    const candidate = structuredClone(this.state.candidate!); const report = structuredClone(this.state.report!); const { request, signal } = this.start('approving')
    try {
      const approval = await this.adapter.approve(candidate, report, true, signal)
      if (request !== this.request) return null
      const profile = approval.profile
      if (approval.source !== 'mock' || approval.launchKey !== candidate.launchKey || approval.candidateKey !== candidateKey(candidate) || !profile.id.startsWith('MOCK-APPROVED-') || profile.status !== 'approved' || profile.name !== candidate.name || profile.version !== candidate.version || !LOG_TYPES.every(kind => profile.sampleReadCounts[kind] === report.counts[kind].parsed)) throw new Error('Invalid approval')
      this.patch({ busy: 'idle', accepted: true }); return structuredClone(approval)
    } catch { if (request === this.request) this.patch({ busy: 'idle', error: '목업 승인을 완료하지 못했어요. 확인 후 다시 승인해 주세요.', failedAction: 'approve', accepted: true }); return null }
  }
  retry() { if (this.state.failedAction === 'propose') return this.propose(); if (this.state.failedAction === 'validate') return this.validate(); this.patch({ error: '', failedAction: null }); return Promise.resolve() }
  cancelPending = () => { this.abort?.abort(); this.request++; this.patch({ busy: 'idle' }) }
  dispose = () => { this.abort?.abort(); this.request++ }
}
