import type { ApiProfileValidation } from '../../../../shared/api-types.ts'
import { ValidationReport } from './ValidationReport'

const kinds = [['sequence','Sequence'], ['submodule','Submodule'], ['alarm','Alarm']] as const
const warningLabels: Record<string,string> = {
  ALARM_UNAVAILABLE_ACCEPTED: '알람 로그 없이 검사한 결과예요.',
  ALARM_UNAVAILABLE_NOT_ACCEPTED: '알람 로그를 읽지 못했어요. 경로를 확인하거나 제외에 동의해 주세요.',
  UNKNOWN_FILES: '프로파일에 맞는 종류를 찾지 못한 파일이 있어요.',
}
export function ValidationSummary({ value, fresh }: { value: ApiProfileValidation | null; fresh: boolean }) {
  return <section className="profile-validation-summary" aria-label={value ? '실제 표본 검증 리포트' : undefined}>
    {value && !fresh && <p className="caption profile-stale-result">이전 검사 결과예요. 현재 선택으로 다시 확인해 주세요.</p>}
    <div className="backend-profile-scroll"><table className="sl-table" aria-label="로그 종류별 표본 검증 요약"><thead><tr><th scope="col">종류</th><th scope="col">파일</th><th scope="col" title={`파일당 앞 최대 ${value?.report.max_lines ?? 200}줄의 표본이에요.`}>표본 줄 수</th><th scope="col">표본 읽기 결과</th></tr></thead><tbody>{kinds.map(([kind,label]) => {
      const row = value?.report.log_types.find(item => item.log_type === kind)
      const files = value?.files.filter(file => file.log_type === kind) || []
      const firstName = files[0]?.source_file.split(/[\\/]/).at(-1)
      const alarmExcluded = kind === 'alarm' && value?.allow_alarm_unavailable && row?.total === 0
      const result = !value ? '검사 전' : !row ? '검사 정보 없음' : alarmExcluded ? '제외 동의 · 표본 없음' : !row.total ? '검사한 행 없음' : row.verdict === 'none' ? `읽지 못함 · ${(row.rate * 100).toFixed(1)}%` : `${(row.rate * 100).toFixed(1)}% 읽음`
      return <tr key={kind}><th scope="row">{label}</th><td>{row ? <>{firstName || (row.files ? `${row.files}개 파일` : '찾은 파일 없음')}{firstName && row.files > 1 ? ` 외 ${row.files - 1}개` : ''}</> : '—'}</td><td>{row ? row.total.toLocaleString('ko-KR') : '—'}</td><td><span className={`profile-read-result ${!fresh ? 'is-pending' : alarmExcluded ? 'is-warning' : row?.verdict === 'all' ? 'is-success' : row?.verdict === 'none' ? 'is-failed' : 'is-warning'}`}>{result}</span></td></tr>
    })}</tbody></table></div>
    {value && value.warnings.length > 0 && <div className="profile-validation-warnings"><strong className="label-2">확인할 내용 {value.warnings.length}개</strong><ul>{value.warnings.map(code => <li key={code}>{warningLabels[code] || '추가 확인 항목이 있어요. 검증 상세에서 내용을 확인해 주세요.'}</li>)}</ul></div>}
    {value && <details className="profile-validation-details"><summary>검증 상세 보기</summary><ValidationReport value={value} fresh={fresh}/></details>}
  </section>
}
