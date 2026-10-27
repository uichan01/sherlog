import { LOG_TYPES } from '../parsing-profile/types.ts'
import type { ReviewRule, SampleLine } from './types.ts'

export const MOCK_REVIEW_RULES: ReviewRule[] = LOG_TYPES.flatMap(kind => [
  { id: `${kind}-timestamp`, kind, label: 'Timestamp', pattern: String.raw`\[(?<ts>[^\]]+)\]`, mode: 'extract', required: true, reason: '합성 예시의 첫 대괄호를 시각 필드로 표시한 목업 설명이에요. 실제 AI 판단이 아니에요.' },
  { id: `${kind}-event`, kind, label: kind === 'Alarm' ? '이벤트 구분 · 알람 ID' : '함수 · 상태', pattern: kind === 'Alarm' ? String.raw`\[(ACT|RCV)\]\[(?<alarm_id>\d+)\]` : String.raw`(?<status>Run|End)\s+(?<function>\w+)`, mode: 'extract', required: false, reason: '반복되는 상태와 식별자 위치를 보여 주는 고정 목업 규칙이에요.' },
  ...(kind === 'Alarm' ? [
    { id: 'Alarm-severity', kind, label: 'Severity', pattern: String.raw`\[Severity:(?<severity>\d+)\]`, mode: 'extract' as const, required: false, reason: '일부 합성 행에는 Severity 필드가 없어요. 누락을 무조건 정상으로 바꾸지 말고 검토해 주세요.' },
    { id: 'Alarm-response', kind, label: '사용자 응답', pattern: String.raw`\[By:(?<user>[^,]+), RID:(?<response>[^\]]+)\]`, mode: 'extract' as const, required: false, reason: '괄호 설명의 유무가 다른 응답 예시를 확인해 주세요. 제안과 성공 수는 목업이에요.' },
  ] : []),
].map(rule => ({ ...rule, kind, mode: rule.mode as 'extract' | 'ignore' })))

export const MOCK_REVIEW_LINES: SampleLine[] = [
  { kind: 'Sequence', file: 'SYNTHETIC_Sequence.log', line: 1, text: '[2026/10/14 10:58:12.031] Run FNC_PROC TEST_RCP_03 Slot 7', failed: false, ruleIds: ['Sequence-timestamp', 'Sequence-event'] },
  { kind: 'Sequence', file: 'SYNTHETIC_Sequence.log', line: 2, text: '[2026/10/14 10:58:13.044] End FNC_PROC TEST_RCP_03 Slot 7', failed: false, ruleIds: ['Sequence-timestamp', 'Sequence-event'] },
  { kind: 'Submodule', file: 'SYNTHETIC_Submodule.log', line: 1, text: '[2026/10/14 10:58:12.031] Run FNC_PUMP Pressure=0.12', failed: false, ruleIds: ['Submodule-timestamp', 'Submodule-event'] },
  { kind: 'Submodule', file: 'SYNTHETIC_Submodule.log', line: 2, text: '[2026/10/14 10:58:13.044] unknown record (SYNTHETIC)', failed: true, ruleIds: ['Submodule-timestamp'] },
  ...[
    '[2026/10/14 10:58:12.031][SCAMS] [ACT][0160697][PM6][V_ITK Hardware Interlock with RF Generator][Severity:2]',
    '[2026/10/14 10:58:12.044][SCAMS] [RCV][0160697][PM6][Severity:2][By:sample-user, RID:0061→Yes (Parameter Dechuck)]',
    '[2026/10/14 11:01:31.102][SCAMS] [ACT][0170012][PM6][Process Aborted by Interlock][Severity:3]',
    '[2026/10/14 11:01:31.240][SCAMS] [ACT][0170013][PM6][Wafer Transfer Timeout]',
    '[2026/10/14 11:02:05.611][SCAMS] [RCV][0170012][PM6][By:sample-user, RID:0062→Retry]',
  ].map((text, index) => {
    const start = text.indexOf('[By:')
    return { kind: 'Alarm' as const, file: 'SYNTHETIC_Alarm.log', line: index + 1, text, failed: index === 2 || index === 3, ruleIds: ['Alarm-timestamp', 'Alarm-event', ...(index !== 3 ? ['Alarm-severity'] : []), ...(start >= 0 ? ['Alarm-response'] : [])], ...(start >= 0 ? { highlight: { ruleId: 'Alarm-response', start, end: text.length } } : {}) }
  }),
]
