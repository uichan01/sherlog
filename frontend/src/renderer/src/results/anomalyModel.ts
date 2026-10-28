import type { Candidate, ExecutionResult, ResultDataset, ResultEvent } from './types.ts'

export interface AlarmBin { start: number; end: number; label: string; count: number }
export interface AnomalyGroup {
  id: string; execution: ExecutionResult; title: string; kind: 'interruption' | 'parameter' | 'alarm' | 'other'
  candidates: Candidate[]; evidence: ResultEvent[]; representative: ResultEvent; classification: null
}
// Naive log-local timestamps are compared without converting the displayed source strings.
export function logMinute(time: string): number | null {
  const match = /^(\d{4})[/-](\d{2})[/-](\d{2}) (\d{2}):(\d{2}):(\d{2})(?:\.\d+)?$/.exec(time)
  if (!match) return null
  const [year, month, day, hour, minute, second] = match.slice(1).map(Number)
  const value = Date.UTC(year, month - 1, day, hour, minute, second), date = new Date(value)
  if (date.getUTCFullYear() !== year || date.getUTCMonth() !== month - 1 || date.getUTCDate() !== day || hour > 23 || minute > 59 || second > 59) return null
  return Math.floor(value / 60000)
}
export function alarmHistogram(events: ResultEvent[]): AlarmBin[] {
  const unique = [...new Map(events.map(event => [event.id, event])).values()]
  const minutes = unique.map(event => logMinute(event.time)).filter((value): value is number => value !== null)
  if (!minutes.length) return []
  const start = Math.min(...minutes), last = Math.max(...minutes)
  if (last - start > 1440) throw Error('합성 분포 범위는 최대 24시간이에요.')
  const counts = new Map<number, number>()
  for (const event of unique) {
    const minute = logMinute(event.time)
    if (minute !== null && event.kind === 'Alarm' && event.type === 'alarm' && /^\[ACT\]/.test(event.message)) counts.set(minute, (counts.get(minute) || 0) + 1)
  }
  return Array.from({ length: last - start + 1 }, (_, index) => {
    const minute = start + index, date = new Date(minute * 60000)
    return { start: minute, end: minute + 1, label: `${String(date.getUTCHours()).padStart(2, '0')}:${String(date.getUTCMinutes()).padStart(2, '0')}`, count: counts.get(minute) || 0 }
  })
}
export function anomalyGroups(data: ResultDataset): AnomalyGroup[] {
  const groups: AnomalyGroup[] = []
  for (const execution of data.executions) {
    const buckets = new Map<string, Candidate[]>()
    for (const candidate of execution.candidates) {
      const kind = execution.endStatus === 'aborted' ? 'interruption' : candidate.kind.includes('값') ? 'parameter' : candidate.kind.includes('알람') ? 'alarm' : 'other'
      buckets.set(kind, [...(buckets.get(kind) || []), candidate])
    }
    for (const [kind, candidates] of buckets) {
      const ids = new Set(candidates.flatMap(candidate => candidate.evidence))
      const evidence = execution.events.filter(event => ids.has(event.id)).sort((a,b) => a.time.localeCompare(b.time) || a.line - b.line)
      if (!evidence.length) continue
      const representative = evidence.find(event => event.message.includes('ABORTED')) || evidence.find(event => event.level === 'ERROR') || evidence[0]
      groups.push({ id: `${execution.id}:group:${kind}`, execution, candidates, evidence, representative, kind: kind as AnomalyGroup['kind'], classification: null,
        title: kind === 'interruption' ? `${execution.waferId} ${execution.process} 중단 관련 후보` : candidates[0].title })
    }
  }
  const priority = { interruption: 0, parameter: 1, alarm: 2, other: 3 }
  return groups.sort((a,b) => priority[a.kind] - priority[b.kind] || a.representative.time.localeCompare(b.representative.time) || a.id.localeCompare(b.id))
}
export function visibleGroups(groups: AnomalyGroup[], kind: string, query: string, minute: number | null): AnomalyGroup[] {
  const value = query.trim().toLocaleLowerCase()
  return groups.filter(group => (!kind || group.kind === kind) && (!value || `${group.title} ${group.execution.waferId} ${group.execution.recipe} ${group.execution.process} ${group.evidence.map(event => `${event.file}:${event.line} ${event.message}`).join(' ')}`.toLocaleLowerCase().includes(value))
    && (minute === null || group.evidence.some(event => logMinute(event.time) === minute)))
}
