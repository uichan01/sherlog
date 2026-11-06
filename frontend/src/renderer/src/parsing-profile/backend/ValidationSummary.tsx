import type { ApiProfileValidation } from '../../../../shared/api-types.ts'

const kinds = [['sequence','Sequence'], ['submodule','Submodule'], ['alarm','Alarm']] as const
const warningLabels: Record<string,string> = {
  ALARM_UNAVAILABLE_ACCEPTED: '알람 로그 없이 검사한 결과',
  ALARM_UNAVAILABLE_NOT_ACCEPTED: '알람 로그 읽기 실패 · 경로 확인 또는 알람 제외',
  UNKNOWN_FILES: '프로파일에 맞는 종류가 없는 파일 있음',
  REQUIRED_LOG_TYPE_MISSING: '필수 로그(Sequence·Submodule) 검사 결과 없음 · 파일과 프로파일 규칙 확인',
  PARTIAL_PARSE_COVERAGE: '표본 중 일부 줄을 현재 프로파일로 읽지 못함',
}
export const profileWarningLabel = (code:string) => warningLabels[code] || '추가 확인이 필요한 검증 항목 있음'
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
      const result = !value ? '검사 전' : !row ? '검사 정보 없음' : alarmExcluded ? '제외 동의 · 표본 없음' : !row.total ? '검사한 행 없음' : `${row.passed.toLocaleString('ko-KR')} / ${row.total.toLocaleString('ko-KR')}줄 읽음`
      return <tr key={kind}><th scope="row">{label}</th><td>{row ? <>{firstName || (row.files ? `${row.files}개 파일` : '찾은 파일 없음')}{firstName && row.files > 1 ? ` 외 ${row.files - 1}개` : ''}</> : '—'}</td><td><span title={row?.total ? sample : undefined} className={`profile-read-result ${!fresh ? 'is-pending' : alarmExcluded ? 'is-warning' : row?.verdict === 'all' ? 'is-success' : row?.verdict === 'none' ? 'is-failed' : 'is-warning'}`}>{result}</span></td></tr>
    })}</tbody></table></div>
  </section>
}
