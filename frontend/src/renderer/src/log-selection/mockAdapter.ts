import { MOCK_ANALYZED_DAYS, MOCK_LOG_DAYS, MOCK_MODULES, MOCK_MONTH } from './fixtures.ts'
import { dateKey } from './calendar.ts'
import type { LogSelectionAdapter } from './types.ts'

function pause(signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const abort = () => { clearTimeout(timer); reject(new DOMException('Aborted', 'AbortError')) }
    const timer = setTimeout(() => { signal.removeEventListener('abort', abort); resolve() }, 250)
    if (signal.aborted) abort()
    else signal.addEventListener('abort', abort, { once: true })
  })
}
export function createMockAdapter(): LogSelectionAdapter {
  return {
    source: 'mock',
    async registerPath(path, signal) {
      await pause(signal)
      const dates = path.split(/[\\/]/).filter(part => /^\d{8}$/.test(part)).filter(part => {
        const parsed = new Date(Number(part.slice(0, 4)), Number(part.slice(4, 6)) - 1, Number(part.slice(6)))
        return dateKey(parsed) === part
      })
      if (dates.length !== 1) throw new Error('YYYYMMDD 날짜 폴더가 하나 포함된 경로를 선택해 주세요. 실제 경로 자동 인식은 아직 연결되지 않았어요.')
      const template = path.split(dates[0]).join('{날짜}')
      return { initialMonth: MOCK_MONTH, modules: MOCK_MODULES.map(module => module.id === 'module1' ? { ...module, pathTemplate: template } : { ...module }) }
    },
    async getMonth(moduleId, month, signal) {
      await pause(signal)
      const prefix = month.replace('-', '')
      return (MOCK_LOG_DAYS[moduleId] || []).filter(date => date.startsWith(prefix)).map(date => ({ date, hasLogs: true, analyzed: MOCK_ANALYZED_DAYS.includes(date) }))
    },
    async getSummary(moduleId, date, signal) {
      await pause(signal)
      if (!(MOCK_LOG_DAYS[moduleId] || []).includes(date)) throw new Error('선택한 날짜에 목업 로그가 없어요.')
      const count = moduleId === 'module1' ? 15 : 8
      const day = `${date.slice(0, 4)}-${date.slice(4, 6)}-${date.slice(6)}`
      return { date, file_count: count, first_ts: `${day} 08:55:00.000`, last_ts: `${day} 12:41:00.000`, recipes: ['TEST_RCP_03', 'TEST_RCP_05'] }
    }
  }
}
