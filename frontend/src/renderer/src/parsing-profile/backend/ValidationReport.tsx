import type { ApiProfileValidation } from '../../../../shared/api-types.ts'
export function ValidationReport({value,fresh}:{value:ApiProfileValidation;fresh:boolean}) {
  return <section aria-label="표본 검증 상세 리포트" className="backend-profile-report"><h3 className="title-3">{fresh?'현재 파일 표본 검증':'이전 검증 기록 · 현재 선택·동의로 재검증 전'}</h3><p className="caption">{Object.keys(value.roots).find(key=>key!=='alarm')??value.selection.module_id} · {value.selection.target_date} · {value.checked_at} · 상한 {value.report.max_lines??'미제공'}행/파일. 전체 파일 행 수·전체 파싱 성공률이 아니에요.</p>
    <div className="backend-profile-scroll"><table className="sl-table"><thead><tr><th>종류</th><th>파일</th><th>표본 total</th><th>passed</th><th>info</th><th>표본 비율</th><th>판정</th></tr></thead><tbody>{value.report.log_types.map(row=><tr key={row.log_type}><th scope="row">{row.log_type}</th><td>{row.files}</td><td>{row.total}</td><td>{row.passed}</td><td>{row.info}</td><td>{row.total?`${(row.rate*100).toFixed(1)}%`:'표본 없음'}</td><td>{row.verdict}</td></tr>)}</tbody></table></div>
    <p>DATA can_proceed: {value.report.can_proceed?'true':'false'} · Alarm 미관측 수락: {value.allow_alarm_unavailable?'예':'아니요'}</p>
    <h4>서버 경고</h4>{value.warnings.length?<ul>{value.warnings.map(code=><li key={code}>{code}</li>)}</ul>:<p>반환된 경고 없음</p>}
    <details><summary>검증에 사용한 실제 파일·루트</summary><ul>{value.files.map(file=><li key={JSON.stringify([file.source_root,file.source_file])}>{file.source_root} · {file.source_file} · {file.size} byte</li>)}</ul><pre>{JSON.stringify(value.roots,null,2)}</pre></details>
    <details><summary>미분류 파일 {value.report.unknown_files?.length||0}개</summary><ul>{value.report.unknown_files?.map((file,index)=><li key={`${index}:${file}`}>{file}</li>)}</ul><p className="caption">미분류 파일은 내용을 읽어 분류한 것이 아니에요.</p></details>
    <details><summary>DATA 리포트 전체 보기</summary><pre>{JSON.stringify(value.report,null,2)}</pre></details>
    {value.report.log_types.map(row=><details key={row.log_type}><summary>{row.log_type} 규칙·실패·미매칭 상세</summary><pre>{JSON.stringify({failed_files:row.failed_files||{},unmatched:row.unmatched||{},unmatched_examples:row.unmatched_examples||{},ts_examples:row.ts_examples||[],rules:row.rules},null,2)}</pre></details>)}
  </section>
}
