import type { ApiProfileValidation } from '../../../../shared/api-types.ts'
import { captureSummary, exampleRows, failedRows, missingSummary, pairSummary } from './fullTrial.ts'

const kinds = [['sequence','Sequence'], ['submodule','Submodule'], ['alarm','Alarm']] as const
const warningLabels: Record<string,string> = {
  ALARM_UNAVAILABLE_ACCEPTED: '알람 로그 없이 검사한 결과',
  ALARM_UNAVAILABLE_NOT_ACCEPTED: '알람 로그 읽기 실패 · 경로 확인 또는 알람 제외',
  UNKNOWN_FILES: '프로파일에 맞는 종류가 없는 파일 있음',
  REQUIRED_LOG_TYPE_MISSING: '필수 로그(Sequence·Submodule) 검사 결과 없음 · 파일과 프로파일 규칙 확인',
  PARTIAL_PARSE_COVERAGE: '표본 중 일부 줄을 현재 프로파일로 읽지 못함',
  FULL_PARSE_FAILURE: '선택 기간 전체에 미파싱·부분 파싱 또는 읽기 실패가 있음',
  FULL_METADATA_MISSING: '공정 시작 메타데이터에 누락된 항목이 있음',
  FULL_EXECUTION_PAIR_REVIEW: '실행 Run–End 짝에 확인할 항목이 있음',
  ALARM_ROOT_UNAVAILABLE: '알람 로그 경로에 접근할 수 없어요',
  ALARM_ROOT_OTHER_TYPES: '알람 경로에서 다른 종류의 파일이 발견됐어요',
}
export const profileWarningLabel = (code:string) => warningLabels[code] || '추가 확인이 필요한 검증 항목 있음'
const warningActions:Record<string,string> = {
  ALARM_UNAVAILABLE_NOT_ACCEPTED: '알람 경로를 확인하거나, 파싱 기준에서 알람을 제외하고 다시 검사해 주세요.',
  ALARM_ROOT_UNAVAILABLE: '알람 폴더의 경로와 접근 권한을 확인해 주세요.',
  ALARM_ROOT_OTHER_TYPES: '알람 경로에 등록한 폴더와 파일 종류를 확인해 주세요.',
  ALARM_UNAVAILABLE_ACCEPTED: '알람을 제외한 검사이므로 알람 기반 분석은 제한될 수 있어요.',
  PARTIAL_PARSE_COVERAGE: '읽지 못한 표본에 맞게 규칙을 수정하거나, 새 버전에 사용할 표본을 다시 확인해 주세요.',
  UNKNOWN_FILES: '분석에 필요한 로그라면 프로파일의 파일명 규칙을 확인해 주세요.',
  REQUIRED_LOG_TYPE_MISSING: 'Sequence와 Submodule 파일이 있는지 확인하고 다시 검사해 주세요.',
}
export const profileWarningAction = (code:string) => warningActions[code] || '현재 표본과 프로파일 규칙을 확인해 주세요.'
export function ValidationSummary({ value, fresh }: { value: ApiProfileValidation | null; fresh: boolean }) {
  // -331: a quick check of the first lines of each file, not the full analysis; '100%' read as a perfect profile
  const sample = `파일마다 앞 최대 ${value?.report.max_lines ?? 200}줄만 빠르게 검사한 표본 · 전체 분석 결과와 다를 수 있음`
  return <section className="profile-validation-summary" aria-label={value ? '실제 표본 검증 리포트' : undefined}>
    {value && !fresh && <p className="caption profile-stale-result">이전 선택의 검사 결과 · 현재 선택으로 다시 검사 필요</p>}
    <div className="backend-profile-scroll"><table className="sl-table" aria-label="로그 종류별 표본 검증 요약"><thead><tr><th scope="col">종류</th><th scope="col">파일</th><th scope="col" title={sample}>표본 검사 <span className="profile-sample-mark" aria-hidden="true">ⓘ</span></th></tr></thead><tbody>{kinds.map(([kind,label]) => {
      const row = value?.report.log_types.find(item => item.log_type === kind)
      const files = value?.files.filter(file => file.log_type === kind) || []
      const firstName = files[0]?.source_file.split(/[\\/]/).at(-1)
      const alarmExcluded = kind === 'alarm' && value?.allow_alarm_unavailable && row?.total === 0
      const unreadable = Object.keys(row?.failed_files || {}).length  // -395: a locked or denied file is not a rule problem
      const result = !value ? '검사 전' : !row ? '검사 정보 없음' : alarmExcluded ? '제외 동의 · 표본 없음' : !row.total ? unreadable ? `읽기 실패 · 파일 ${unreadable}개` : '검사한 행 없음' : `${row.passed.toLocaleString('ko-KR')} / ${row.total.toLocaleString('ko-KR')}줄 읽음`
      return <tr key={kind}><th scope="row">{label}</th><td>{row ? <>{firstName || (row.files ? `${row.files}개 파일` : '찾은 파일 없음')}{firstName && row.files > 1 ? ` 외 ${row.files - 1}개` : ''}</> : '—'}</td><td><span title={row?.total ? sample : undefined} className={`profile-read-result ${!fresh ? 'is-pending' : alarmExcluded ? 'is-warning' : row?.verdict === 'all' ? 'is-success' : row?.verdict === 'none' ? 'is-failed' : 'is-warning'}`}>{result}</span></td></tr>
    })}</tbody></table></div>
    {value?.full_trial&&<div className="profile-full-trial" role="region" aria-label="전체 기간 시험 파싱 결과">
      <h3>전체 기간 시험 파싱</h3>
      <p>{value.full_trial.checked_files.toLocaleString('ko-KR')} / {value.full_trial.files.toLocaleString('ko-KR')}개 파일 · {value.full_trial.lines.toLocaleString('ko-KR')}줄 검사</p>
      <p>미파싱 {value.full_trial.unparsed_lines.toLocaleString('ko-KR')}줄 · 부분 파싱 {value.full_trial.partial_lines.toLocaleString('ko-KR')}줄 · 읽기 실패 {Object.keys(value.full_trial.failed_files).length}개 파일</p>
      <p>실행 짝: {pairSummary(value.full_trial)}</p>
      <p>공정 시작 메타데이터 누락: {missingSummary(value.full_trial)}</p>
      <p>파일 이름에서 읽은 값: {captureSummary(value.full_trial)}</p>
      {!value.full_trial.can_approve&&<p role="alert">미파싱·부분 파싱·메타데이터 누락을 해결한 뒤 다시 검사하세요.</p>}
      <details><summary>검사 예시와 실패 파일</summary>{exampleRows(value.full_trial).length+failedRows(value.full_trial).length?<ul className="profile-full-trial-examples">
        {exampleRows(value.full_trial).map(row=><li key={row.key}><strong>{row.label}</strong> <span className="mono-2">{row.ids.join(' · ')}</span></li>)}
        {failedRows(value.full_trial).map(row=><li key={row.file}><strong>읽기 실패</strong> <span className="mono-2">{row.file}</span> · {row.reason}</li>)}
      </ul>:<p>없음</p>}</details>
    </div>}
  </section>
}
