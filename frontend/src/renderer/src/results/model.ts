import type { ExecutionResult, ResultEvent, ResultStatus } from './types.ts'

export const statusLabels: Record<ResultStatus, string> = { stopped: '중단', unknown: '판단 불가', warning: '주의', normal: '특이사항 없음' }
const priority: ResultStatus[] = ['stopped', 'unknown', 'warning', 'normal']
export function waferStatus(rows: ExecutionResult[]): ResultStatus {
  return priority.find(status => rows.some(row => row.status === status)) || 'unknown'
}
export function waferCounts(rows: ExecutionResult[]) {
  const groups = new Map<string, ExecutionResult[]>()
  for (const row of rows) groups.set(row.waferId, [...(groups.get(row.waferId) || []), row])
  const counts = { total: groups.size, stopped: 0, unknown: 0, warning: 0, normal: 0 }
  for (const group of groups.values()) counts[waferStatus(group)]++
  return counts
}
export interface EventFilter { kinds: string[]; levels: string[]; types: string[]; submodule: string; query: string; context: boolean }
export const initialFilter = (): EventFilter => ({ kinds: ['Sequence', 'Submodule', 'Alarm'], levels: ['ERROR', 'WARN', 'INFO', 'DEBUG'], types: [], submodule: '', query: '', context: false })
export function filterEvents(events: ResultEvent[], filter: EventFilter): ResultEvent[] {
  const context = new Set<number>()
  if (filter.context) events.forEach((event, index) => {
    if (event.level === 'ERROR' || event.kind === 'Alarm') for (let i = Math.max(0, index - 15); i <= Math.min(events.length - 1, index + 15); i++) context.add(i)
  })
  const query = filter.query.toLocaleLowerCase()
  return events.filter((event, index) => filter.kinds.includes(event.kind) && filter.levels.includes(event.level)
    && (!filter.types.length || filter.types.includes(event.type)) && (!filter.submodule || event.submodule === filter.submodule)
    && (!filter.context || context.has(index)) && (!query || `${event.time} ${event.message} ${event.file}:${event.line}`.toLocaleLowerCase().includes(query)))
}
export function nextError(events: ResultEvent[], selected: string, direction: 1 | -1): string | null {
  const errors = events.filter(event => event.level === 'ERROR')
  if (!errors.length) return null
  const current = errors.findIndex(event => event.id === selected)
  return errors[(current < 0 ? (direction === 1 ? 0 : errors.length - 1) : (current + direction + errors.length) % errors.length)].id
}
export function csv(events: ResultEvent[]): string {
  const quote = (value: string) => `"${(/^[\s]*[=+\-@]/.test(value) ? `'${value}` : value).replaceAll('"', '""')}"`
  return '\uFEFF' + [['Timestamp', 'File', 'Line', 'Kind', 'Level', 'Message'], ...events.map(event => [event.time, event.file, String(event.line), event.kind, event.level, event.message])].map(row => row.map(quote).join(',')).join('\r\n')
}
