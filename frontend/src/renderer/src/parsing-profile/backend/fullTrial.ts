import type { ApiProfileValidation } from '../../../../shared/api-types.ts'
import { pairingLabel } from '../../results/backend/model.ts'

// -477: the DATA full-trial keys (backend/parsing/full_trial.py) shown with the names other screens use
type FullTrial = NonNullable<ApiProfileValidation['full_trial']>
const pairNames: Record<string, string> = { ...pairingLabel, leading_orphan_end: '시작 기록 없음(전날 시작한 공정)' }
const fieldNames: Record<string, string> = { recipe: '레시피', lot: 'LOT', wafer: '웨이퍼', slot: '슬롯', unparsed: '미파싱', partial: '부분 파싱', ...pairNames }
const failNames: Record<string, string> = { unknown_log_type: '프로파일에 없는 로그 종류', trial_failed: '시험 파싱 실패' }
const named = (names: Record<string, string>, key: string) => names[key] ?? key  // a new key stays visible rather than hidden
const count = (n: number) => n.toLocaleString('ko-KR')

export const pairSummary = (trial: FullTrial) =>
  Object.entries(trial.pair_statuses).sort(([a], [b]) => Number(b === 'paired') - Number(a === 'paired'))
    .map(([key, n]) => `${named(pairNames, key)} ${count(n)}`).join(' · ') || '기록 없음'

export const missingSummary = (trial: FullTrial) =>
  Object.entries(trial.missing_metadata).map(([key, n]) => `${named(fieldNames, key)} ${count(n)}건`).join(' · ') || '없음'

export function captureSummary(trial: FullTrial) {
  const part = (label: string, key: string) => {
    const found = trial.file_captures[`${key}_present`] ?? 0, total = found + (trial.file_captures[`${key}_absent`] ?? 0)
    return total ? `${label} ${count(found)} / ${count(total)}개 파일` : null
  }
  return [part('시간', 'hour'), part('Submodule 이름', 'submodule')].filter(Boolean).join(' · ') || '없음'
}

export const exampleRows = (trial: FullTrial) =>
  Object.entries(trial.examples).map(([key, ids]) => ({ key, label: named(fieldNames, key), ids }))

export const failedRows = (trial: FullTrial) =>
  Object.entries(trial.failed_files).map(([file, reason]) => ({ file, reason: named(failNames, reason) }))
