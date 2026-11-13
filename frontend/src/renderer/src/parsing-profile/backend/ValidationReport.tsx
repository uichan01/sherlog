import type { ApiProfileValidation } from '../../../../shared/api-types.ts'
import { ProfileWarningNote } from './ValidationSummary'
export function ValidationReport({value,fresh}:{value:ApiProfileValidation;fresh:boolean}) {
  return <section aria-label="표본 검증 상세 리포트" className="backend-profile-report"><h3 className="title-3">{fresh?'현재 파일 표본 검증':'이전 검사 결과'}</h3><p className="caption">{Object.keys(value.roots).find(key=>key!=='alarm')??value.selection.module_id} · {value.selection.target_date} · {value.checked_at} · 파일별 앞 {value.report.max_lines??200}줄 표본</p>
    <div className="backend-profile-scroll"><table className="sl-table"><thead><tr><th>종류</th><th>파일</th><th>검사한 줄</th><th>읽은 줄</th><th>참고 기록</th><th>표본 비율</th><th>판정</th></tr></thead><tbody>{value.report.log_types.map(row=><tr key={row.log_type}><th scope="row">{row.log_type}</th><td>{row.files}</td><td>{row.total}</td><td>{row.passed}</td><td>{row.info}</td><td>{row.total?`${(row.rate*100).toFixed(1)}%`:'표본 없음'}</td><td>{{all:'통과',partial:'일부 실패',none:'읽기 실패'}[row.verdict]??row.verdict}</td></tr>)}</tbody></table></div>
    <h4>검사 결과</h4>{value.warnings.length?<ul>{value.warnings.map(code=><li key={code}><ProfileWarningNote code={code} value={value}/></li>)}</ul>:<p>경고 없음</p>}
    <details><summary>검사한 파일·경로</summary><ul>{value.files.map(file=><li key={JSON.stringify([file.source_root,file.source_file])}>{file.source_root} · {file.source_file} · {file.size} byte</li>)}</ul><pre>{JSON.stringify(value.roots,null,2)}</pre></details>
    <details><summary>미분류 파일 {value.report.unknown_files?.length||0}개</summary><ul>{value.report.unknown_files?.map((file,index)=><li key={`${index}:${file}`}>{file}</li>)}</ul></details>
    {value.report.log_types.map(row=><details key={row.log_type}><summary>{row.log_type} 규칙·실패·미매칭 상세</summary><pre>{JSON.stringify({failed_files:row.failed_files||{},unmatched:row.unmatched||{},unmatched_examples:row.unmatched_examples||{},ts_examples:row.ts_examples||[],rules:row.rules},null,2)}</pre></details>)}
  </section>
}
