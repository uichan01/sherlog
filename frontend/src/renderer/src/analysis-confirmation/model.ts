import { scopeKey, type ComparisonSelection } from '../baseline-selection/types.ts'
import { validatePreview } from '../parsing-profile/model.ts'
import { logKey } from '../parsing-profile/types.ts'
import { requestKey, type AnalysisPreviewReceipt, type AnalysisPreviewRequest, type ConfirmationAdapter } from './types.ts'

export function selectionProblem(selection: ComparisonSelection): string {
  try {
    const reading = selection.reading, logs = reading.logs
    if (selection.version !== 1 || selection.dataSource !== 'mock' || reading.version !== 1 || reading.dataSource !== 'mock' || logs.version !== 1 || logs.dataSource !== 'mock') return '선택 데이터의 출처와 버전을 확인해 주세요.'
    if (!logs.moduleId.trim() || !logs.resolvedPath.trim() || logs.date !== logs.summary.date || !/^\d{8}$/.test(logs.date) || !Number.isSafeInteger(logs.summary.file_count) || logs.summary.file_count <= 0) return '날짜·모듈·로그 선택을 다시 확인해 주세요.'
    if (new Date(Date.UTC(Number(logs.date.slice(0, 4)), Number(logs.date.slice(4, 6)) - 1, Number(logs.date.slice(6)))).toISOString().slice(0, 10).replaceAll('-', '') !== logs.date) return '유효한 로그 날짜를 다시 선택해 주세요.'
    if (!reading.profile.id.trim() || !reading.profile.name.trim() || !Number.isSafeInteger(reading.profile.version) || reading.profile.version < 1 || !validatePreview(reading.preview, logKey(logs), reading.profile.id, reading.alarm.folder)) return '현재 프로파일과 일치하는 읽기 검사가 필요해요.'
    if (reading.preview.rows.some(row => row.kind !== 'Alarm' && row.readLines === 0) || (reading.alarm.include && (!reading.alarm.folder.trim() || reading.preview.rows.find(row => row.kind === 'Alarm')?.readLines === 0))) return '필수 로그 검사와 Alarm 포함 여부를 다시 확인해 주세요.'
    if (typeof reading.alarm.include !== 'boolean') return 'Alarm 포함 여부를 확인해 주세요.'
    if (new Set(selection.choices.map(scopeKey)).size !== selection.choices.length || selection.choices.some(row => !logs.summary.recipes.includes(row.recipe) || !['PROC', 'POST'].includes(row.processType) || (row.baseline !== null && (!row.baseline.id.trim() || !row.baseline.name.trim() || !Number.isSafeInteger(row.baseline.version) || row.baseline.version < 1)))) return '레시피·공정별 정상 기준 선택을 다시 확인해 주세요.'
    if (new Set(logs.summary.recipes).size !== new Set(selection.choices.map(row => row.recipe)).size || selection.explicitErrorsOnly !== selection.choices.every(row => row.baseline === null)) return '비교 여부와 레시피 선택이 일치하지 않아요.'
    return ''
  } catch { return '분석 설정 형식을 확인하지 못했어요. 이전 단계에서 다시 선택해 주세요.' }
}
interface State { remember: boolean; submitting: boolean; error: string; receipt: AnalysisPreviewReceipt | null }
export class ConfirmationModel {
  private state: State = { remember: false, submitting: false, error: '', receipt: null }
  private listeners = new Set<() => void>()
  private serial = 0
  private abort?: AbortController
  private adapter: ConfirmationAdapter
  private selection: ComparisonSelection
  constructor(adapter: ConfirmationAdapter, selection: ComparisonSelection) { this.adapter = adapter; this.selection = structuredClone(selection) }
  snapshot = () => this.state
  subscribe = (callback: () => void) => { this.listeners.add(callback); return () => { this.listeners.delete(callback) } }
  private patch(change: Partial<State>) { this.state = { ...this.state, ...change }; this.listeners.forEach(callback => callback()) }
  setRemember(remember: boolean) { if (!this.state.submitting) this.patch({ remember, receipt: null, error: '' }) }
  blockedReason(): string {
    if (this.state.submitting) return '목업 요청 예시를 준비하고 있어요.'
    if (selectionProblem(this.selection)) return selectionProblem(this.selection)
    if (this.state.receipt) return '요청 예시를 확인했어요. 다시 만들려면 확인을 초기화해 주세요.'
    return ''
  }
  async start() {
    if (this.blockedReason()) return
    this.abort?.abort(); const signal = (this.abort = new AbortController()).signal; const serial = ++this.serial
    const request: AnalysisPreviewRequest = structuredClone({ version: 1, selection: this.selection, rememberDefaults: this.state.remember, aiRequested: false, source: 'mock' })
    this.patch({ submitting: true, error: '' })
    try {
      const receipt = await this.adapter.previewStart(structuredClone(request), signal)
      if (serial !== this.serial) return
      if (receipt.kind !== 'mock-request-preview' || receipt.source !== 'mock' || receipt.requestKey !== requestKey(request) || requestKey(receipt.request) !== requestKey(request)) throw new Error('Mismatched mock preview')
      this.patch({ submitting: false, receipt: structuredClone(receipt) })
    } catch { if (serial === this.serial) this.patch({ submitting: false, error: '목업 요청 예시를 준비하지 못했어요. 선택은 유지되니 다시 시도해 주세요.' }) }
  }
  resetReceipt() { if (!this.state.submitting) this.patch({ receipt: null, error: '' }) }
  dispose = () => { this.abort?.abort(); this.serial++ }
}
