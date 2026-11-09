import { Fragment, useEffect, useRef, useState } from 'react'
import type { ApiTobyExplanation } from '../../../../shared/api-types.ts'
import { Badge } from '../../components/ui/badge'
import { Button } from '../../components/ui/button'
import { deviationExplanationGroups, deviationReviewLabel, evidenceOrder, investigationLocations, metricNumber, unfinishedIncident } from './tobyPresentation'

const relationLabels = {
  direct_log_link: '로그에 직접 연결 근거 있음', plausible: '관련 가능성 있음',
  linked_candidate: '연결 근거가 있는 후보', not_established: '연결 근거 부족',
  unrelated: '관련 없음으로 판단', separate_or_recovered: '별도 관측 또는 복구된 징후',
}
const recoveryLabels = { recovered: '복구 관측됨', not_observed: '검사 구간에서 복구 미관측', unknown: '복구 여부 미확인' }
const roleLabels = { direct_failure: '직접 오류', preceding_signal: '선행 신호', other_observation: '기타 관측' }
const strengthLabels = { high: '높음', medium: '중간', low: '낮음' }
const causeLabels = { direct_log_evidence: '로그상 직접 근거 있음', plausible: '관련 가능성 있음', unknown: '원인 확인 불가' }
const shown = (value: unknown) => value === null || value === undefined ? '미제공' : String(value)

type Props = { toby: ApiTobyExplanation; onEvidence: (id: string) => void; onLocateEvidence?: (id: string) => void }

function SourceLink({ toby, id, onEvidence, onLocateEvidence, compact = true }: Props & { id: string; compact?: boolean }) {
  const source = toby.sources.find(item => item.event_id === id)
  const number = evidenceOrder(toby).indexOf(id) + 1
  const activate = () => compact && onLocateEvidence ? onLocateEvidence(id) : onEvidence(id)
  // Never turn a snapshot ID or an unknown reference into a public event link.
  if (!source) return id === toby.anchor_event_id
    ? <Button className="actual-ai-source" variant="link" size="sm" onClick={activate} title={compact ? `근거 ${number} 목록으로 이동` : id}>{compact ? `근거 ${number}` : id}</Button>
    : <span className="actual-ai-empty">원문 위치 미확인</span>
  return <Button className="actual-ai-source" variant="link" size="sm" onClick={activate}
    title={`${compact ? `근거 ${number} 목록으로 이동` : '아래 원문 로그로 이동'}\n${source.source_file}:${source.line_no}\n${source.source_root}\n${id}\n${source.ts ?? '시각 미상'} · ${source.source_module}`}>
    {compact ? `근거 ${number}` : <>{source.source_file}:{source.line_no}<span className="actual-ai-source-meta">{source.source_module} · {source.ts ?? '시각 미상'}</span></>}
  </Button>
}

function Sources({ ids, emptyLabel = '제시된 근거 없음', ...props }: Props & { ids: string[]; emptyLabel?: string }) {
  return <div className="actual-ai-links">{[...new Set(ids)].map(id => <SourceLink key={id} {...props} id={id}/>)}{!ids.length && <span className="actual-ai-empty">{emptyLabel}</span>}</div>
}

function EvidenceDetails({ supporting, counter, ...props }: Props & { supporting: string[]; counter: string[] }) {
  return <div className="actual-ai-evidence-details">
    <strong>지지 근거</strong><Sources {...props} ids={supporting}/>
    <strong>반증·복구 근거</strong><Sources {...props} ids={counter}/>
  </div>
}

export function TobyAnalysisDetails({ toby: t, onEvidence }: Props) {
  const evidenceRows = useRef(new Map<string, HTMLLIElement>())
  const [highlighted, setHighlighted] = useState<string | null>(null)
  const [metricPage, setMetricPage] = useState(0)
  useEffect(() => { setHighlighted(null); setMetricPage(0) }, [t])
  const locateEvidence = (id: string) => {
    const row = evidenceRows.current.get(id)
    if (!row) return
    setHighlighted(id)
    row.focus({ preventScroll: true })
    row.scrollIntoView({ block: 'center', behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
  }
  const props = { toby: t, onEvidence, onLocateEvidence: locateEvidence }
  const assessments = t.parallel_assessments ?? []
  const selected = t.selected_observation
  const pageMetrics = selected?.metrics.slice(metricPage * 20, (metricPage + 1) * 20) ?? []
  const pageIds = new Set(pageMetrics.map(m => m.item_id))
  const locations = investigationLocations(t)
  const sourceIds = evidenceOrder(t)
  return <>
    {selected && <section className="actual-ai-deviations" aria-label="선택한 편차 분석">
      <h4>확인된 편차</h4>
      {selected.batch_summary && <p className="actual-ai-empty" role="status">전체 {selected.batch_summary.total_items}개 · AI 설명 검증 {selected.batch_summary.reviewed_items}개 · 응답 확인 실패 {selected.batch_summary.failed_items}개 · AI 미검토 {selected.batch_summary.not_reviewed_items}개<br/>미검토는 정상 판정이 아닙니다. 추가 묶음은 편차별 설명이며 대표 조사 위치는 최초 탐색 결과를 유지합니다.</p>}
      {selected.metrics.length > 20 && <div className="actual-ai-links"><Button variant="outline" size="sm" disabled={metricPage === 0} onClick={() => setMetricPage(p => p - 1)}>이전 편차</Button><span>{metricPage + 1} / {Math.ceil(selected.metrics.length / 20)} 페이지 · 설명도 현재 20개씩 표시</span><Button variant="outline" size="sm" disabled={(metricPage + 1) * 20 >= selected.metrics.length} onClick={() => setMetricPage(p => p + 1)}>다음 편차</Button></div>}
      <div className="actual-ai-metrics-scroll" tabIndex={0} role="region" aria-label="편차 수치 비교표">
        <table className="actual-ai-metrics"><thead><tr><th>대상 · 비교 방식</th><th>현재 값</th><th>정상 평균</th><th>편차</th><th>설명 상태 · 계산 근거</th></tr></thead>
          <tbody>{pageMetrics.map((metric, index) => {
            const explanation = selected.explanations.find(item => item.item_id === metric.item_id)
            return <tr key={metric.item_id}>
              <th scope="row">편차 {metricPage * 20 + index + 1} · {metric.target} #{metric.occurrence}
                <small>{metric.comparison_scope === 'function_execution_mean' ? 'Function 실행 평균' : '기록된 시작–종료 시간'}</small>
                {metric.readings !== null && <small>측정 {metric.readings}개</small>}
              </th>
              <td>{metricNumber(metric.observed, metric.unit)}</td>
              <td>{metricNumber(metric.baseline_mean, metric.unit)}
                {(metric.baseline_lower !== null || metric.baseline_upper !== null) && <small>범위 {metricNumber(metric.baseline_lower)} ~ {metricNumber(metric.baseline_upper, metric.unit)}</small>}
              </td>
              <td>{metricNumber(metric.change_percent, '%')}</td>
              <td><span>{explanation ? deviationReviewLabel(explanation) : '설명 미제공'}</span><Sources {...props} ids={metric.evidence_event_ids}/>
                {metric.evidence_truncated && <small>계산 근거 일부만 제공</small>}
              </td>
            </tr>
          })}</tbody>
        </table>
      </div>
      <details className="actual-ai-deviation-details"><summary>편차별 설명</summary>
        {deviationExplanationGroups(selected.explanations.filter(item => pageIds.has(item.item_id))).map(({ itemIds, explanation }) => <article className="actual-ai-observation" key={itemIds.join('|')}>
          <strong>{itemIds.map(id => `편차 ${selected.metrics.findIndex(metric => metric.item_id === id) + 1}`).join(' · ')} · {deviationReviewLabel(explanation)}</strong>
          <p>{explanation.explanation}</p>
          <p className="actual-ai-empty">AI가 판단한 편차의 역할 · {{
            possible_consequence: '다른 사건의 결과로 생겼을 가능성',
            possible_cause: '다른 사건에 영향을 주었을 가능성',
            undetermined: '원인·결과 방향 미확인',
          }[explanation.deviation_role]}</p>
          <EvidenceDetails {...props} supporting={explanation.supporting_event_ids} counter={explanation.counter_event_ids}/>
        </article>)}
        {!selected.explanations.length && <p className="actual-ai-empty">항목별 원인 설명 미제공</p>}
        <p className="actual-ai-contract-note">원인·결과 방향은 AI의 판단입니다. 위 설명 및 원문과 함께 확인해 주세요.</p>
        <details><summary>계산 요약 · 적용 정상 기준</summary>
          {pageMetrics.map(metric => <p key={metric.item_id}>{metric.summary}</p>)}
          <p>기준 {selected.baseline_id} · 버전 {shown(selected.baseline_version)}</p>
          <Sources {...props} ids={selected.evidence_event_ids}/>
        </details>
      </details>
      {selected.items_truncated && <p className="actual-ai-empty">선택 사건의 편차 항목 중 일부만 표시됨{selected.batch_summary ? ` · ${selected.batch_summary.displayed_items}/${selected.batch_summary.total_items}개` : ''} · 전체 계산 결과는 사건 기록에 보존됩니다.</p>}
      {selected.evidence_truncated && <p className="actual-ai-empty">선택 사건의 근거 원문 중 일부만 제공됨</p>}
    </section>}
    <p className="actual-ai-conclusion"><Badge variant="outline">{causeLabels[t.cause_status]}</Badge>
      <span>{t.physical_cause_confirmed ? '물리적 원인 확인으로 반환됨 · 원문 검토 필요' : '물리적 원인 미확인'}</span>
    </p>
    <dl className="actual-ai-roles">
      {locations.map(({ labels, id, empty }) => <Fragment key={labels.join('|')}><dt>{labels.map(label => <span className="actual-ai-role-label" key={label}>{label}</span>)}</dt><dd>{id ? <SourceLink {...props} id={id}/> : empty}</dd></Fragment>)}
      <dt>관측된 중단 기록</dt><dd><Sources {...props} ids={t.abort_observation_event_ids}/></dd>
      <dt>AI가 인용한 주변 로그</dt><dd><Sources {...props} ids={t.parallel_context_event_ids} emptyLabel="인용한 주변 로그 없음"/></dd>
      <dt>다른 실행과 사건의 관계</dt><dd>{assessments.length ? <div className="actual-ai-related-executions">
        {assessments.map((assessment, index) => <article className="actual-ai-observation" key={`${assessment.execution_id}-${index}`}>
          <div className="actual-ai-status-tags"><strong>{relationLabels[assessment.relation]}</strong><span>{recoveryLabels[assessment.recovery_status]}</span></div>
          <p><strong>관련성 판단 이유</strong> · {assessment.reason}</p>
          <Sources {...props} ids={assessment.signal_event_ids}/>
          <EvidenceDetails {...props} supporting={assessment.supporting_event_ids} counter={assessment.counter_event_ids}/>
          <small>실행 ID: {assessment.execution_id}</small>
        </article>)}
      </div> : <span className="actual-ai-empty">관계를 따로 판단한 실행 없음</span>}</dd>
    </dl>
    {unfinishedIncident(t) && <p className="actual-ai-contract-note">마지막 관측 위치는 End가 확인되지 않은 실행의 마지막 기록 · 오류 발생 지점이나 PC 종료 원인 아님</p>}

    <div className="actual-ai-candidates">
      <h4>원인 후보 {t.cause_candidates.length}개</h4>
      {t.cause_candidates.map((candidate, index) => {
        const finding = t.findings.find(item => item.event_id === candidate.lead_event_id)
        const related = assessments.filter(item => item.signal_event_ids.includes(candidate.lead_event_id))
        const reasons = [...new Set([finding?.relation_reason, ...related.map(item => item.reason)].filter((reason): reason is string => Boolean(reason)))]
        return <article className="actual-ai-candidate" key={`${candidate.lead_event_id}-${index}`}>
          <div className="actual-ai-candidate-heading"><strong>후보 {index + 1}</strong>
            <Badge variant="secondary">{roleLabels[candidate.role]}</Badge>
            <Badge variant="outline">근거 강도 {strengthLabels[candidate.evidence_strength]}</Badge>
          </div>
          <p>{candidate.description}</p>
          <div className="actual-ai-status-tags"><span>{relationLabels[candidate.incident_relation]}</span>
            {finding && <span>{recoveryLabels[finding.recovery_status]}</span>}
            <span>{candidate.physical_cause_status === 'not_confirmed' ? '물리적 원인 미확인' : ''}</span>
          </div>
          <SourceLink {...props} id={candidate.lead_event_id}/>
          {reasons.length ? <div className="actual-ai-relation-reason"><strong>관련성 판단 이유</strong>
            {reasons.map(reason => <p key={reason}>{reason}</p>)}</div>
            : <p className="actual-ai-empty">관련성 판단 이유 · 별도 설명 미제공</p>}
          <EvidenceDetails {...props} supporting={candidate.supporting_event_ids} counter={candidate.counter_event_ids}/>
        </article>
      })}
      {!t.cause_candidates.length && <p className="actual-ai-empty">제시된 원인 후보 없음 · 관측 사실과 조사 위치 확인</p>}
    </div>

    <section className="actual-ai-evidence-index" aria-label="근거 로그 목록">
      <h4>근거 로그 · {sourceIds.length}개</h4>
      <p className="actual-ai-contract-note">근거 번호를 누르면 이 목록으로 이동합니다. 파일·줄을 누르면 아래 원문 로그로 이동합니다.</p>
      <ol>{sourceIds.map((id, index) => <li key={id} tabIndex={-1} data-evidence-id={id}
        className={highlighted === id ? 'is-highlighted' : undefined}
        ref={node => { if (node) evidenceRows.current.set(id, node); else evidenceRows.current.delete(id) }}>
        <strong>근거 {index + 1}</strong><SourceLink {...props} id={id} compact={false}/>
      </li>)}</ol>
    </section>

    <details className="actual-ai-context"><summary>분석 대상 · 정상 기준</summary>
      <dl className="actual-ai-roles">
        <dt>사건 유형</dt><dd>{t.incident_kind}</dd>
        <dt>규칙 지정 위치</dt><dd><SourceLink {...props} id={t.anchor_event_id}/></dd>
        <dt>공정 실행 ID</dt><dd>{shown(t.process_execution_id)}</dd>
        <dt>사건 실행 ID</dt><dd>{shown(t.incident_execution_id)}</dd>
        <dt>정상 기준 ID</dt><dd>{t.baseline_id ?? '선택된 정상 기준 없음'}</dd>
      </dl>
      <p className="actual-ai-contract-note">정상 기준 ID는 선택한 기준 · 정상 비교 도구 사용 여부는 아래 조회 기록에서 확인</p>
    </details>
  </>
}
