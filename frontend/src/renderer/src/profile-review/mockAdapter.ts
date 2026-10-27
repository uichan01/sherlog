import { LOG_TYPES } from '../parsing-profile/types.ts'
import { MOCK_REVIEW_RULES } from './fixtures.ts'
import { candidateKey, launchKey, type ReviewAdapter } from './types.ts'

async function wait(signal: AbortSignal) {
  await new Promise<void>((resolve, reject) => {
    const abort = () => { clearTimeout(timer); reject(new DOMException('Aborted', 'AbortError')) }
    const timer = setTimeout(() => { signal.removeEventListener('abort', abort); resolve() }, 250)
    if (signal.aborted) abort(); else signal.addEventListener('abort', abort, { once: true })
  })
}
export function createMockReviewAdapter(): ReviewAdapter {
  return {
    source: 'mock',
    async propose(launch, version, _feedback, signal) {
      await wait(signal)
      return { id: `${launch.id}-v${version}`, name: launch.name.trim(), version, launchKey: launchKey(launch), source: 'mock', rules: structuredClone(MOCK_REVIEW_RULES) }
    },
    async validate(candidate, signal) {
      await wait(signal)
      // 사용자 패턴을 실행하거나 파일 내용을 읽지 않는다. 고정 합성 결과만 반환한다.
      const canProceed = candidate.rules.filter(rule => rule.required).every(rule => rule.mode === 'extract' && Boolean(rule.pattern.trim()))
      return { candidateKey: candidateKey(candidate), source: 'mock', canProceed,
        counts: { Sequence: { sampled: 200, parsed: canProceed ? 200 : 0 }, Submodule: { sampled: 200, parsed: canProceed ? 199 : 0 }, Alarm: { sampled: 200, parsed: canProceed ? 196 : 0 } },
        rules: candidate.rules.map(rule => ({ id: rule.id, matched: rule.mode === 'ignore' ? 0 : rule.id === 'Alarm-response' ? 196 : rule.id === 'Alarm-severity' ? 198 : 200, sampled: 200, status: rule.mode === 'ignore' ? 'ignored' : ['Alarm-response', 'Alarm-severity'].includes(rule.id) ? 'review' : 'pass' })),
        warnings: ['성공률·규칙별 일치 수와 실패 예시는 고정 목업이며 수정한 패턴의 실제 정확도를 보장하지 않아요.', ...(candidate.rules.some(rule => rule.mode === 'ignore') ? ['무시로 지정한 규칙이 있어요. 실제 적용 전 DATA 검증이 필요해요.'] : [])],
        occurrenceCount: 120, responseCount: 116,
      }
    },
    async approve(candidate, report, accepted, signal) {
      await wait(signal)
      if (report.candidateKey !== candidateKey(candidate) || !report.canProceed || !accepted) throw new Error('Unvalidated mock approval')
      return { source: 'mock', launchKey: candidate.launchKey, candidateKey: candidateKey(candidate), profile: { id: `MOCK-APPROVED-${candidate.id}`, name: candidate.name, version: candidate.version, status: 'approved', recommended: false, description: '목업 검토에서 승인 · 앱 세션만 보관 · 실제 DB/AI 미연결', sampleReadCounts: Object.fromEntries(LOG_TYPES.map(kind => [kind, report.counts[kind].parsed])) as Record<typeof LOG_TYPES[number], number>, moduleAliases: { PM6: 'Module1', PM7: 'Module2' } } }
    },
  }
}
