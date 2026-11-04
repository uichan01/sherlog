import type { ApiAnalysis, ApiAnalysisResponse, ApiCitation, ApiEvidenceRef } from '../../../../shared/api-types.ts'
import { Badge } from '../../components/ui/badge'
import { Button } from '../../components/ui/button'
import { classifications, purposes } from './followupModel.ts'
import { TobyAnalysisDetails } from './TobyAnalysisDetails'
import { TobyRetrievalHistory } from './TobyRetrievalHistory'

const shown = (value: unknown) => value === null || value === undefined ? '미제공' : String(value)

function citationFor(response: ApiAnalysisResponse, reference: ApiEvidenceRef) {
  return response.evidence.find(citation => citation.job_id === reference.job_id && citation.event_id === reference.event_id)
}

function citationLabel(citation: ApiCitation | undefined, reference: ApiEvidenceRef) {
  return citation ? `${citation.source_file}:${citation.line_no}` : reference.event_id
}

function EvidenceLink({ response, reference, prefix, onEvidence }: {
  response: ApiAnalysisResponse
  reference: ApiEvidenceRef
  prefix?: string
  onEvidence: (id: string) => void
}) {
  const citation = citationFor(response, reference)
  return <Button variant="link" size="sm" onClick={() => onEvidence(reference.event_id)}>
    {prefix && <span>{prefix} · </span>}{citationLabel(citation, reference)}
  </Button>
}

export function AiAnalysisResult({ analysis, response, onEvidence, onRefresh, refreshing }: {
  analysis: ApiAnalysis
  response: ApiAnalysisResponse
  onEvidence: (id: string) => void
  onRefresh: () => void
  refreshing: boolean
}) {
  const toby = response.engine === 'toby' ? response.toby : null
  const candidateCount = toby ? toby.cause_candidates.length : response.suspected_points.length
  const firstCandidateReference = response.suspected_points.flatMap(item => item.evidence_refs)[0]
  const firstSelectionReference = response.selection_evidence_refs[0]
  const firstCheck = firstCandidateReference || firstSelectionReference || (response.evidence[0] && {
    job_id: response.evidence[0].job_id,
    event_id: response.evidence[0].event_id,
  })
  const earliestCitation = [...response.evidence]
    .filter(citation => citation.ts)
    .sort((left, right) => String(left.ts).localeCompare(String(right.ts)))[0]
  const earliestReference = earliestCitation && { job_id: earliestCitation.job_id, event_id: earliestCitation.event_id }

  return <section className="actual-ai-response" aria-label="AI 원인 분석 결과">
    <header className="actual-ai-heading">
      <div><Badge className="actual-ai-badge">AI 추정</Badge><h3>선택 사건 원인 분석</h3></div>
      <Button className="actual-ai-refresh" variant="ghost" size="sm" disabled={refreshing} onClick={onRefresh}>상태 다시 조회</Button>
    </header>
    <p className="actual-ai-summary">원인 후보 {candidateCount}개 · 근거 강도와 근거 수는 원인일 확률이 아닙니다.</p>

    {toby ? <TobyAnalysisDetails toby={toby} onEvidence={onEvidence}/> : <>
    {response.selection_reason && <section className="actual-ai-selection" aria-label="AI 선별 설명">
      <strong>선별 설명</strong><p>{response.selection_reason}</p>
      {response.classification && <Badge variant="outline">{classifications[response.classification]}</Badge>}
    </section>}

    <section className="actual-ai-observations" aria-label="관측 사실">
      <h4>관측 사실</h4>
      {response.observed_facts.length ? response.observed_facts.map((fact, index) => <article key={`${fact.text}-${index}`}>
        <p>{fact.text}</p><div className="actual-ai-links">{fact.evidence_refs.map((reference, referenceIndex) => <EvidenceLink key={`${reference.event_id}-${referenceIndex}`} response={response} reference={reference} prefix="근거" onEvidence={onEvidence}/>)}</div>
      </article>) : <p className="actual-ai-empty">별도로 정리된 관측 사실이 없습니다.</p>}
    </section>

    <div className="actual-ai-candidates">
      {response.suspected_points.map((candidate, index) => <article className="actual-ai-candidate" key={`${candidate.text}-${index}`}>
        <div className="actual-ai-candidate-heading"><strong>후보 {index + 1}</strong><Badge variant="secondary">근거 {candidate.evidence_refs.length}건</Badge></div>
        <p>{candidate.text}</p>
        <p className="actual-ai-relation">AI가 제시한 예상 확인 지점 · 물리적 원인 확정 아님</p>
        {candidate.evidence_refs[0] && <EvidenceLink response={response} reference={candidate.evidence_refs[0]} prefix="후보 원문" onEvidence={onEvidence}/>}<details><summary>연결된 근거 보기</summary><div className="actual-ai-links">{candidate.evidence_refs.map((reference, referenceIndex) => <EvidenceLink key={`${reference.event_id}-${referenceIndex}`} response={response} reference={reference} prefix="지지" onEvidence={onEvidence}/>)}</div></details>
      </article>)}
      {!candidateCount && <p className="actual-ai-empty">현재 응답에서 제시된 원인 후보가 없습니다. 관측 사실과 원문 근거를 먼저 확인해 주세요.</p>}
    </div>

    {(firstCheck || earliestReference) && <dl className="actual-ai-roles">
      {firstCheck && <><dt>먼저 확인할 로그</dt><dd><EvidenceLink response={response} reference={firstCheck} onEvidence={onEvidence}/></dd></>}
      {earliestReference && <><dt>가장 이른 인용</dt><dd><EvidenceLink response={response} reference={earliestReference} onEvidence={onEvidence}/></dd></>}
    </dl>}
    </>}

    {response.next_checks.length > 0 && <section className="actual-ai-next-checks"><h4>추가 확인 사항</h4><ul>{response.next_checks.map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}</ul></section>}

    <section className="actual-ai-trace" aria-label="분석 기록">
      <div className="actual-ai-trace-heading"><strong>분석 기록</strong><span>인용 {response.evidence.length}개</span></div>
      <p>입력 {shown(response.usage.input_tokens)} 토큰 · 출력 {shown(response.usage.output_tokens)} 토큰</p>
      {toby ? <TobyRetrievalHistory history={toby.retrieval_history}/> : <p className="actual-ai-contract-note">실제 도구 조회 횟수와 모델에 전달된 원문 행 수는 현재 공개 API에서 제공하지 않습니다.</p>}
    </section>

    <details className="actual-ai-limitations"><summary>분석 한계 · {response.limitations.length}개</summary>{response.limitations.length ? <ul>{response.limitations.map((item, index) => <li key={`${item}-${index}`}>{item}</li>)}</ul> : <p>저장된 분석 한계가 없습니다.</p>}</details>
    <p className="actual-ai-meta">{shown(analysis.model)} · {purposes[analysis.purpose]} · 프롬프트 {shown(analysis.prompt_version)} · 인용 위치 검증 완료{toby && ' · 인과관계 정확성은 별도 검토 필요'}</p>
    <details className="actual-ai-validation"><summary>분석 정보 · 저장된 검증 보고서</summary>
      <dl className="actual-ai-roles"><dt>분석 ID</dt><dd>{analysis.analysis_id}</dd>
        <dt>작업 / 사건 ID</dt><dd>{analysis.job_id}<br/>{analysis.incident_id}</dd>
        <dt>요청 시각 (UTC)</dt><dd>{shown(analysis.requested_at)}</dd><dt>완료 시각 (UTC)</dt><dd>{shown(analysis.finished_at)}</dd>
      </dl><pre>{JSON.stringify(analysis.validation, null, 2)}</pre>
    </details>
  </section>
}
