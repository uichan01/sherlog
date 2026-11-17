import type { ApiProfileValidation } from '../../../../shared/api-types.ts'
import { warningDetails } from './validationNotes.ts'

const kinds = [['sequence','Sequence'], ['submodule','Submodule'], ['alarm','Alarm']] as const
const warningLabels: Record<string,string> = {
  ALARM_UNAVAILABLE_ACCEPTED: '알람 로그 없이 검사한 결과',
  ALARM_UNAVAILABLE_NOT_ACCEPTED: '알람 로그를 쓸 수 없음(파일 없음·해석 실패·읽기 실패)',
  UNKNOWN_FILES: '분류 안 된 파일 있음',
  REQUIRED_LOG_TYPE_MISSING: '필수 로그 검사 결과 없음',
  PARTIAL_PARSE_COVERAGE: '일부 줄 읽지 못함',
  PARTIAL_PROFILE_ACCEPTED: '90% 이상 읽음 · 미파싱 원문은 보존되며 분석 범위가 제한될 수 있음',
  FULL_PARSE_FAILURE: '전체 기간 파싱 실패 있음',
  FULL_METADATA_MISSING: '메타데이터 누락 있음',
  FULL_EXECUTION_PAIR_REVIEW: 'Run–End 짝 확인 필요',
  ALARM_ROOT_UNAVAILABLE: '알람 경로 접근 불가',
  ALARM_ROOT_OTHER_TYPES: '알람 경로에 다른 종류 파일',
}
export const profileWarningLabel = (code:string) => warningLabels[code] || '추가 확인 필요'
// -579: the notice and, under it, which log types and how many lines it is about
export function ProfileWarningNote({ code, value, strong = false }: { code: string; value: ApiProfileValidation | null; strong?: boolean }) {
  const details = warningDetails(code, value)
  return <>{strong ? <strong>{profileWarningLabel(code)}</strong> : profileWarningLabel(code)}{details.length > 0 && <ul className="profile-warning-details">{details.map(line => <li key={line}>{line}</li>)}</ul>}</>
}
export function ValidationSummary({ value, fresh }: { value: ApiProfileValidation | null; fresh: boolean }) {
  // -331: a quick check of the first lines of each file, not the full analysis; '100%' read as a perfect profile
  const sample = `파일별 앞 ${value?.report.max_lines ?? 200}줄 표본`
  const trial = value?.full_trial
  const incomplete = Boolean(trial && (trial.unparsed_lines || trial.partial_lines))
  const rate = trial?.lines ? 100 * (trial.lines-trial.unparsed_lines-trial.partial_lines) / trial.lines : 0
  return <section className="profile-validation-summary" aria-label={value ? '실제 표본 검증 리포트' : undefined}>
    {value && !fresh && <p className="caption profile-stale-result">다시 검사 필요</p>}
    {/* -562: once the full check ran, the sample line counts only compete with it, so the column goes */}
    <div className="backend-profile-scroll"><table className="sl-table" aria-label="로그 종류별 표본 검증 요약"><thead><tr><th scope="col">종류</th><th scope="col">파일</th>{!trial&&<th scope="col" title={sample}>표본 검사 <span className="profile-sample-mark" aria-hidden="true">ⓘ</span></th>}</tr></thead><tbody>{kinds.map(([kind,label]) => {
      const row = value?.report.log_types.find(item => item.log_type === kind)
      const files = value?.files.filter(file => file.log_type === kind) || []
      const firstName = files[0]?.source_file.split(/[\\/]/).at(-1)
      const alarmExcluded = kind === 'alarm' && value?.allow_alarm_unavailable && row?.total === 0
      const unreadable = Object.keys(row?.failed_files || {}).length  // -395: a locked or denied file is not a rule problem
      const result = !value ? '검사 전' : !row ? '검사 정보 없음' : alarmExcluded ? '제외 동의 · 표본 없음' : !row.total ? unreadable ? `읽기 실패 · 파일 ${unreadable}개` : '검사한 행 없음' : `${row.passed.toLocaleString('ko-KR')} / ${row.total.toLocaleString('ko-KR')}줄 읽음`
      return <tr key={kind}><th scope="row">{label}</th><td>{row ? <>{firstName || (row.files ? `${row.files}개 파일` : '찾은 파일 없음')}{firstName && row.files > 1 ? ` 외 ${row.files - 1}개` : ''}</> : '—'}</td>{!trial&&<td><span title={row?.total ? sample : undefined} className={`profile-read-result ${!fresh ? 'is-pending' : alarmExcluded ? 'is-warning' : row?.verdict === 'all' ? 'is-success' : row?.verdict === 'none' ? 'is-failed' : 'is-warning'}`}>{result}</span></td>}</tr>
    })}</tbody></table></div>
    {value?.full_trial&&<div className={`profile-full-trial ${value.full_trial.can_approve&&!incomplete?'is-success':'is-warning'}`} role="region" aria-label="전체 기간 시험 파싱 결과">
      <h3>전체 검사</h3>
      <p>{value.full_trial.checked_files.toLocaleString('ko-KR')}개 파일 · {value.full_trial.lines.toLocaleString('ko-KR')}줄</p>
      {value.full_trial.can_approve&&<strong>{incomplete?`부분 허용 · ${rate.toFixed(1)}% 읽음`:'통과'}</strong>}
      {(incomplete||!value.full_trial.can_approve)&&<p>미파싱 {value.full_trial.unparsed_lines.toLocaleString('ko-KR')} · 부분 파싱 {value.full_trial.partial_lines.toLocaleString('ko-KR')} · 읽기 실패 {Object.keys(value.full_trial.failed_files).length}</p>}
    </div>}
  </section>
}
