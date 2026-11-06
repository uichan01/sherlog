import { MOCK_MODULES, MOCK_LOG_DAYS } from '../log-selection/fixtures.ts'
import type { SettingsAdapter, SettingsData } from './types.ts'

export const initialSettings = (): SettingsData => ({
  modules: MOCK_MODULES.map(({ id, name, pathTemplate }) => ({ id, name, pathTemplate })),
  alarmFileTemplate: 'D:\\SCAMS\\Alarm\\{날짜}.log', defaultModule: 'module1', rememberLast: true,
  missingEndMinutes: 10, deviationPercent: 5, aiEnabled: false, maxEvidenceLines: 100, retentionCount: 20,
})
async function pause(signal: AbortSignal) {
  await new Promise<void>((resolve, reject) => {
    const abort = () => { clearTimeout(timer); reject(new DOMException('Aborted', 'AbortError')) }
    const timer = setTimeout(() => { signal.removeEventListener('abort', abort); resolve() }, 300)
    if (signal.aborted) abort(); else signal.addEventListener('abort', abort, { once: true })
  })
}
export function createMockSettingsAdapter(): SettingsAdapter {
  let current = 0
  return { source: 'mock', async save(data, revision, signal) {
    await pause(signal)
    if (revision !== current) throw Error('Mock settings conflict')
    current++
    return { version: 1, source: 'mock', revision: current, data: structuredClone(data) }
  }, async check(module, signal) {
    await pause(signal)
    const fixture = MOCK_MODULES.find(row => row.id === module.id)
    return { source: 'mock', moduleId: module.id, pathTemplate: module.pathTemplate, status: fixture && fixture.access !== 'busy' ? fixture.access : 'unknown', days: [...(MOCK_LOG_DAYS[module.id] || [])] }  // busy is a real BE reply only (-341)
  } }
}
