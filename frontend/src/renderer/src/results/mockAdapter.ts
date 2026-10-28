import type { ResultHandoff } from '../analysis-progress/types.ts'
import type { ExecutionResult, ResultAdapter, ResultDataset, ResultEvent } from './types.ts'

const time = (seconds: number) => `10:${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}.000`
export function makeResultDataset(handoff: ResultHandoff): ResultDataset {
  const selection = handoff.request.selection.reading.logs
  const executions: ExecutionResult[] = []
  const recipes = handoff.request.selection.choices.map(row => row.recipe)
  for (let slot = 1; slot <= 12; slot++) for (const process of ['PROC', 'POST'] as const) {
    const stopped = [4, 7, 10].includes(slot), unknown = slot === 12, warning = [6, 8, 11].includes(slot)
    const absent = process === 'POST' && (stopped || unknown)
    const id = `${handoff.runId}:wafer-${slot}:${process}`
    const events: ResultEvent[] = absent ? [] : Array.from({ length: 54 }, (_, index) => {
      const error = stopped && index >= 48 && index <= 50
      const alarm = index === 43 || index === 46
      const kind = alarm ? 'Alarm' : index === 45 ? 'Submodule' : index % 3 === 0 ? 'Sequence' : 'Submodule'
      const level = error ? 'ERROR' : (stopped || warning) && (index === 45 || alarm) ? 'WARN' : index % 4 === 0 ? 'DEBUG' : 'INFO'
      const message = error ? index === 48 ? 'WaitSeconds Timeout 30000ms exceeded' : index === 49 ? 'End FUNCTION1 mode [ABORTED]' : 'End Step4 mode [ABORTED]'
        : alarm ? (stopped || warning ? '[ACT][0160697] RF interlock observed' : '[ACT][0000001] Synthetic informational alarm; no interruption observed') : index === 45 && (stopped || warning) ? 'Sensor Volt read 0.00 (sample range 23.8–24.2)' : `Step${Math.min(process === 'PROC' ? 9 : 5, Math.floor(index / 6) + 1)} ${index % 6 === 0 ? 'Run' : 'sample'} value ${24 + index / 100}`
      const stamp = `${selection.date.slice(0, 4)}/${selection.date.slice(4, 6)}/${selection.date.slice(6)} ${time(slot * 60 + index)}`
      const submodule = kind === 'Submodule' ? `Submodule${index % 5 + 1}` : '—'
      const file = `SYNTHETIC_${process}_${kind === 'Submodule' ? submodule : kind}.log`
      return { id: `${id}:event-${index}`, time: stamp, file, line: slot * 100 + index + 1, kind, submodule, level, type: alarm ? 'alarm' : error ? 'end' : index === 45 ? 'parameter' : index % 6 === 0 ? 'run' : 'message', message, raw: `[${stamp}][${selection.moduleId}][${level}] ${message}` }
    })
    const evidence = events.filter(event => event.level === 'ERROR' || event.kind === 'Alarm' || event.type === 'parameter').sort((a,b) => Number(b.level === 'ERROR') - Number(a.level === 'ERROR'))
    executions.push({ id, waferId: `WR-${selection.date.slice(4)}-${String(slot).padStart(2, '0')}`, slot, recipe: recipes[(slot > 5 ? 1 : 0)] || recipes[0] || 'SYNTHETIC_RCP', process,
      start: absent ? null : time(slot * 60), end: absent || unknown ? null : time(slot * 60 + 53), durationSeconds: absent || unknown ? null : 53,
      pairing: absent ? 'not_run' : unknown ? 'range_cut' : 'paired', endStatus: absent || unknown ? null : stopped ? 'aborted' : 'normal',
      status: stopped ? 'stopped' : unknown ? 'unknown' : warning ? 'warning' : 'normal', reason: absent ? '실행 안 됨 · 합성 예시' : stopped ? 'Process ABORTED 관측 · 목업' : unknown ? '관측 범위 잘림 · End 미확인' : warning ? '기준 이탈 후보 · 목업' : '명시적 오류 후보 없음 · 목업',
      completedSteps: absent ? 0 : stopped ? 4 : unknown ? 7 : process === 'PROC' ? 9 : 5, totalSteps: process === 'PROC' ? 9 : 5, events,
      candidates: absent || (!stopped && !warning) ? [] : evidence.slice(0, stopped ? 5 : 2).map((event, index) => ({ id: `${id}:candidate-${index}`, title: event.message, kind: event.level === 'ERROR' ? '중단 관련 후보' : event.type === 'parameter' ? '값 이상 후보' : '알람 관련 후보', classification: null,
        fact: `${event.file}:${event.line}에서 ${event.message}를 관측한 합성 예시예요.`, impact: stopped ? 'PROC에서 ABORTED가 관측되고 POST 실행은 없는 합성 사례예요.' : '명시적인 중단은 없으며 수치 비교가 필요한 합성 사례예요.', check: '관련 시점의 장치 상태와 원문을 확인해 주세요. 로그에 없는 HW 원인을 확정할 수 없어요.', evidence: [event.id] })) })
  }
  return { source: 'mock', runId: handoff.runId, requestKey: handoff.snapshot.requestKey, executions }
}
export const createMockResultAdapter = (): ResultAdapter => ({ async load(handoff, signal) {
  await new Promise<void>((resolve, reject) => { const timer = setTimeout(resolve, 100); signal.addEventListener('abort', () => { clearTimeout(timer); reject(new DOMException('Aborted', 'AbortError')) }, { once: true }) })
  if (signal.aborted) throw new DOMException('Aborted', 'AbortError')
  return makeResultDataset(handoff)
} })
