import { LOG_TYPES, logKey, type ProfileAdapter } from './types.ts'
import { MOCK_ALARM_FOLDER, MOCK_PROFILES, MOCK_TOTAL_LINES } from './fixtures.ts'
function wait(signal: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    const abort = () => { clearTimeout(timer); reject(new DOMException('Aborted', 'AbortError')) }
    const timer = setTimeout(() => { signal.removeEventListener('abort', abort); resolve() }, 250)
    if (signal.aborted) abort(); else signal.addEventListener('abort', abort, { once: true })
  })
}
export function createMockProfileAdapter(): ProfileAdapter {
  return {
    source: 'mock',
    async listProfiles(_logs, signal) {
      await wait(signal)
      return { profiles: MOCK_PROFILES.map(profile => ({ ...profile, sampleReadCounts: { ...profile.sampleReadCounts }, moduleAliases: { ...profile.moduleAliases } })), alarmFolder: MOCK_ALARM_FOLDER }
    },
    async preview(logs, profile, alarmFolder, signal) {
      await wait(signal)
      const separator = alarmFolder.includes('\\') ? '\\' : '/'
      return { logKey: logKey(logs), profileId: profile.id, alarmFolder, source: 'mock', rows: LOG_TYPES.map(kind => ({
        kind, fileName: kind === 'Alarm' ? `${alarmFolder.replace(/[\\/]$/, '')}${separator}${logs.date}.log` : `${kind === 'Submodule' ? 'Submodule1–13' : kind}_${logs.date}.log`,
        totalLines: MOCK_TOTAL_LINES[kind], sampledLines: 200, readLines: profile.sampleReadCounts[kind], failedLines: 200 - profile.sampleReadCounts[kind]
      })) }
    }
  }
}
