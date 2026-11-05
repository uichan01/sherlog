import type { DaySummary } from './types.ts'

export function CatalogFiles({summary}:{summary:DaySummary}) {
  return <section className="catalog-files" aria-label="실제 파일 메타데이터 목록"><div className="log-panel-heading"><h3 className="title-3">파일 목록 · 분류 미요청</h3><span className="caption">전체 {summary.file_count}개</span></div><p className="caption">프로파일을 아직 적용하지 않아 로그 종류·공정 파일 여부는 분류하지 않았어요. 수정 시각은 공정 시작·종료 시각이 아니에요.</p><div className="catalog-files-scroll"><table className="sl-table"><thead><tr><th>루트</th><th>파일명 · 루트 기준 상대 경로</th><th>크기 (byte)</th><th>파일 수정 시각 (UTC)</th><th>종류</th></tr></thead><tbody>{summary.files?.map(file=><tr key={JSON.stringify([file.source_root,file.source_file])}><td>{file.source_root}</td><td className="mono-2">{file.source_file}</td><td>{file.size.toLocaleString()}</td><td>{new Date(file.mtime*1000).toISOString()}</td><td>미분류</td></tr>)}</tbody></table></div></section>
}
