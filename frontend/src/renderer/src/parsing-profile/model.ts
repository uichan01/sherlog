import type { LogSelection, PathSource } from '../log-selection/types.ts'
import { LOG_TYPES, logKey, type ProfileAdapter, type ProfileOption, type ProfilePreview, type ReadingSelection } from './types.ts'
export interface ProfileState {
  profiles: ProfileOption[]; profileId: string; alarmFolder: string; alarmPathSource: PathSource
  listing: boolean; checking: boolean; listError: string; previewError: string
  preview: ProfilePreview | null; skipAlarmConfirmed: boolean
}
export function validatePreview(preview: ProfilePreview, key: string, profileId: string, folder: string): boolean {
  return preview.source === 'mock' && preview.logKey === key && preview.profileId === profileId && preview.alarmFolder === folder &&
    preview.rows.length === 3 && LOG_TYPES.every(kind => preview.rows.filter(row => row.kind === kind).length === 1) &&
    preview.rows.every(row => [row.totalLines, row.sampledLines, row.readLines, row.failedLines].every(n => Number.isInteger(n) && n >= 0) && row.sampledLines <= 200 && row.sampledLines <= row.totalLines && row.readLines + row.failedLines === row.sampledLines)
}
export class ProfileModel {
  private state: ProfileState = { profiles: [], profileId: '', alarmFolder: '', alarmPathSource: 'fixture', listing: false, checking: false, listError: '', previewError: '', preview: null, skipAlarmConfirmed: false }
  private listeners = new Set<() => void>()
  private listRequest = 0
  private previewRequest = 0
  private listAbort?: AbortController
  private previewAbort?: AbortController
  private adapter: ProfileAdapter
  private logs: LogSelection
  constructor(adapter: ProfileAdapter, logs: LogSelection) { this.adapter = adapter; this.logs = logs }
  snapshot = () => this.state
  subscribe = (callback: () => void) => { this.listeners.add(callback); return () => { this.listeners.delete(callback) } }
  private patch(change: Partial<ProfileState>) { this.state = { ...this.state, ...change }; this.listeners.forEach(callback => callback()) }
  private clearPreview() { this.previewRequest++; this.previewAbort?.abort(); this.patch({ preview: null, checking: false, previewError: '', skipAlarmConfirmed: false }) }
  async load() {
    const request = ++this.listRequest
    this.listAbort?.abort(); const abort = this.listAbort = new AbortController()
    this.clearPreview(); this.patch({ listing: true, listError: '' })
    try {
      const result = await this.adapter.listProfiles(this.logs, abort.signal)
      if (request !== this.listRequest) return
      const profile = result.profiles.find(p => p.id === this.state.profileId && p.status === 'approved') || result.profiles.find(p => p.recommended && p.status === 'approved') || result.profiles.find(p => p.status === 'approved')
      this.patch({ profiles: result.profiles, profileId: profile?.id || '', alarmFolder: this.state.alarmFolder || result.alarmFolder, listing: false })
      if (profile) await this.check()
    } catch { if (request === this.listRequest) this.patch({ listError: '프로파일 목록을 불러오지 못했어요. 다시 조회해 주세요.', listing: false }) }
  }
  async chooseProfile(id: string) {
    if (!this.state.profiles.some(p => p.id === id && p.status === 'approved')) return
    this.clearPreview(); this.patch({ profileId: id }); await this.check()
  }
  async useReviewedProfile(profile: ProfileOption) {
    if (profile.status !== 'approved' || !profile.id.startsWith('MOCK-APPROVED-')) return
    this.listAbort?.abort(); this.listRequest++; this.clearPreview()
    this.patch({ profiles: [...this.state.profiles.filter(item => item.id !== profile.id), structuredClone(profile)], profileId: profile.id, listing: false, listError: '' })
    await this.check()
  }
  async setAlarmFolder(folder: string, source: PathSource) {
    this.clearPreview(); this.patch({ alarmFolder: folder, alarmPathSource: source }); await this.check()
  }
  async check() {
    const { profileId, alarmFolder, listing } = this.state
    const profile = this.state.profiles.find(p => p.id === profileId && p.status === 'approved')
    if (!profile || listing) return
    this.clearPreview(); const request = ++this.previewRequest
    const abort = this.previewAbort = new AbortController()
    this.patch({ checking: true })
    try {
      const preview = await this.adapter.preview(this.logs, profile, alarmFolder, abort.signal)
      if (request !== this.previewRequest) return
      if (!validatePreview(preview, logKey(this.logs), profileId, alarmFolder)) throw new Error('Invalid preview response')
      this.patch({ preview, checking: false })
    } catch { if (request === this.previewRequest) this.patch({ checking: false, previewError: '읽기 결과를 확인하지 못했어요. 다시 검사해 주세요.' }) }
  }
  needsAlarmWarning(): boolean {
    const row = this.state.preview?.rows.find(row => row.kind === 'Alarm')
    return Boolean(row && row.readLines === 0)
  }
  confirmSkipAlarm(confirmed: boolean) { this.patch({ skipAlarmConfirmed: confirmed }) }
  blockedReason(): string {
    if (this.state.listing) return '프로파일 목록을 조회하고 있어요.'
    if (this.state.listError) return '프로파일 목록을 다시 조회해 주세요.'
    if (!this.state.profileId) return '승인된 프로파일을 선택해 주세요.'
    if (this.state.checking) return '앞 200줄의 목업 읽기 결과를 검사하고 있어요.'
    if (this.state.previewError || !this.state.preview) return '읽기 결과를 다시 검사해 주세요.'
    const required = this.state.preview.rows.filter(row => row.kind !== 'Alarm' && row.readLines === 0)
    if (required.length) return `${required.map(row => row.kind).join(' · ')} 로그를 읽지 못해요. 다른 프로파일을 선택해 주세요.`
    if (this.needsAlarmWarning() && !this.state.skipAlarmConfirmed) return 'Alarm 없이 분석할지 확인해 주세요.'
    return ''
  }
  selection(): ReadingSelection | null {
    if (this.blockedReason()) return null
    const profile = this.state.profiles.find(p => p.id === this.state.profileId)!
    return structuredClone({ version: 1, logs: this.logs, profile: { id: profile.id, name: profile.name, version: profile.version }, alarm: { folder: this.state.alarmFolder, pathSource: this.state.alarmPathSource, include: !this.needsAlarmWarning() }, preview: this.state.preview!, dataSource: 'mock' })
  }
  dispose = () => { this.listRequest++; this.previewRequest++; this.listAbort?.abort(); this.previewAbort?.abort() }
}
