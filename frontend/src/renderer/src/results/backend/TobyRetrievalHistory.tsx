import type { ApiTobyRetrievalHistory } from '../../../../shared/api-types.ts'

const shown = (value: number | null | undefined) => value == null ? '미기록' : value.toLocaleString('ko-KR')
const toolLabels = {
  get_process_inventory: '공정 전체 개요', get_execution_context: '실행 및 상하위 관계',
  get_events_around: '사건 전후 다른 모듈', get_normal_comparison: '정상 실행 비교',
  get_parameter_history: '파라미터 변화·복구 이력', open_events: '지정 원문 열기', unsupported_tool: '지원하지 않는 도구',
}
const statusLabels = { succeeded: '조회 완료', failed: '조회 실패', skipped: '실행 생략' }
const errorLabels = { tool_error: '도구 오류', duplicate_request: '중복 요청', invalid_request: '잘못된 요청' }

export function TobyRetrievalHistory({ history }: { history: ApiTobyRetrievalHistory | null | undefined }) {
  if (!history) return <p className="actual-ai-contract-note">이 응답에는 조회 기록이 저장되어 있지 않습니다. 조회 횟수와 원문 전달량은 확인할 수 없습니다.</p>
  return <div className="actual-ai-retrieval">
    <p>LLM 호출 {shown(history.model_calls)}회 · 도구 실행 {shown(history.tool_calls)}회</p>
    <p>모델에 전달한 원문 {shown(history.model_visible_raw_count)}개 · 최종 판단 입력 원문 {shown(history.final_input_raw_count)}개</p>
    <p className="actual-ai-contract-note">원문 수는 이벤트 ID 중복을 제거한 값입니다. 조회·반환 누계는 같은 로그의 재조회도 포함합니다.</p>
    <details><summary>실제 도구 조회 기록 · {history.calls.length}건</summary>
      <p>조회 누계 {shown(history.rows_scanned_total)}행 · 반환 원문 누계 {shown(history.raw_returned_total)}행</p>
      <p>{history.stopped_by_model ? '모델의 탐색 종료 요청이 수락됨' : '모델의 탐색 종료 수락 기록 없음'} · 다음 페이지 미조회 쿼리 {shown(history.pending_queries)}개</p>
      <ol className="actual-ai-tool-calls">{history.calls.map((call, index) => <li key={index}>
        <div className="actual-ai-tool-heading"><strong>{call.round}라운드 · {toolLabels[call.tool]}</strong><span>{statusLabels[call.status]}</span></div>
        <code>{call.tool}</code>
        <p>조회 {shown(call.rows_scanned)}행 · 후보 {shown(call.candidate_count)}개 · 원문 반환 {shown(call.raw_returned)}행</p>
        {call.scope && <p>검색 범위: {call.scope}</p>}
        {(call.start_ts || call.end_ts) && <p>{call.start_ts ?? '시작 미기록'} ~ {call.end_ts ?? '끝 미기록'}</p>}
        <p>다른 공정 포함: {call.includes_other_processes == null ? '미기록' : call.includes_other_processes ? '포함' : '포함하지 않음'}</p>
        <p>실제 페이지 {shown(call.effective_cursor)} · 다음 페이지 {call.next_cursor == null ? '없음' : shown(call.next_cursor)}{call.unread_next_page && ' · 다음 페이지 미조회'}</p>
        {call.error_code && <p>{errorLabels[call.error_code]}</p>}
        <details><summary>호출 인자 보기</summary>
          <p className="actual-ai-contract-note">숫자 ID는 이 분석의 임시 조회용 ID입니다. 원문 이동은 위의 파일·행 링크를 사용하세요.</p>
          <pre>{JSON.stringify(Object.fromEntries(Object.entries(call.arguments).filter(([, value]) => value != null)), null, 2)}</pre>
          {call.arguments_omitted && <p>공개 허용 목록 밖의 인자는 생략되었습니다.</p>}
        </details>
      </li>)}</ol>
    </details>
  </div>
}
