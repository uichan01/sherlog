import type { AnalysisPreviewReceipt } from '../analysis-confirmation/types.ts'
import type { ProgressSnapshot } from '../analysis-progress/types.ts'

export interface ProgressUpdate { snapshot: ProgressSnapshot | null; starting: boolean; cancelling: boolean; error: string }
export interface HistoryEntry { id: string; startedAt: number; receipt: AnalysisPreviewReceipt; update: ProgressUpdate }
export interface HistoryFilter { start: string; end: string; module: string; status: string; date: string }
export const emptyFilter = (): HistoryFilter => ({ start: '', end: '', module: '', status: '', date: '' })
export const activeEntry = (entry: HistoryEntry) => entry.update.starting || entry.update.cancelling || entry.update.snapshot?.status === 'running' || (!entry.update.snapshot && !entry.update.error)
export const entryStatus = (entry: HistoryEntry) => entry.update.snapshot?.status || (entry.update.error ? 'failed' : 'running')
export const statusName: Record<string, string> = { running: '진행 중', completed: '완료', partial: '일부 실패', failed: '실패', cancelled: '취소' }
export function updateHistory(entries: HistoryEntry[], id: string, update: ProgressUpdate): HistoryEntry[] {
  const entry = entries.find(row => row.id === id)
  if (!entry || (update.snapshot && update.snapshot.requestKey !== entry.receipt.requestKey)) return entries
  return entries.map(row => row.id === id ? { ...row, update: structuredClone(update) } : row)
}
export function addHistory(entries: HistoryEntry[], entry: HistoryEntry): HistoryEntry[] {
  return [structuredClone(entry), ...entries.filter(row => row.id !== entry.id)].slice(0, 50)
}
export function filteredHistory(entries: HistoryEntry[], filter: HistoryFilter): HistoryEntry[] {
  if (filter.start && filter.end && filter.start > filter.end) return []
  const key = (value: string) => value.replaceAll('-', '')
  return entries.filter(row => {
    const logs = row.receipt.request.selection.reading.logs
    return (!filter.start || logs.date >= key(filter.start)) && (!filter.end || logs.date <= key(filter.end)) && (!filter.date || logs.date === filter.date) && (!filter.module || logs.moduleId === filter.module) && (!filter.status || entryStatus(row) === filter.status)
  }).sort((a, b) => b.startedAt - a.startedAt)
}
export function pageHistory(entries: HistoryEntry[], page: number, size = 10) {
  const count = Math.max(1, Math.ceil(entries.length / size)), current = Math.max(1, Math.min(page, count))
  return { page: current, count, items: entries.slice((current - 1) * size, current * size) }
}
