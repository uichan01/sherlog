import { Fragment, useEffect, useState, type ReactNode } from 'react'
import type { ApiTobyCauseCandidate, ApiTobyExplanation } from '../../../../shared/api-types.ts'
import { Badge } from '../../components/ui/badge'
import { Button } from '../../components/ui/button'
import { causeHeadline, deviationExplanationGroups, deviationReviewLabel, evidenceOrder, investigationLocations, leadCandidate, logTime, metricNumber } from './tobyPresentation'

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

type Props = { toby: ApiTobyExplanation; onEvidence: (id: string) => void; messages?: Record<string, string> }

// -562: a cited line reads as its time and file:line (plus the message when the incident's collected logs hold it), not "근거 N".
function SourceLink({ toby, id, onEvidence, messages, withMessage = false }: Props & { id: string; withMessage?: boolean }) {
  const source = toby.sources.find(item => item.event_id === id)
  // Never turn a snapshot ID or an unknown reference into a public event link.
  if (!source) return id === toby.anchor_event_id
    ? <Button className="actual-ai-source" variant="link" size="sm" onClick={() => onEvidence(id)} title={id}>선택 사건 원문</Button>
    : <span className="actual-ai-empty">원문 위치 미확인</span>
  const message = withMessage ? messages?.[id] : undefined
  return <Button className="actual-ai-source" variant="link" size="sm" onClick={() => onEvidence(id)}
    title={`${source.source_file}:${source.line_no}\n${source.source_root}\n${id}\n${source.ts ?? '시각 미상'} · ${source.source_module}`}>
    <span className="actual-ai-source-time">{logTime(source.ts)}</span>{source.source_file}:{source.line_no}
    {message && <span className="actual-ai-source-message">{message}</span>}
  </Button>
}

function Sources({ ids, emptyLabel = '제시된 근거 없음', withMessage = false, ...props }: Props & { ids: string[]; emptyLabel?: string; withMessage?: boolean }) {
  const unique = [...new Set(ids)]
  return <div className={withMessage ? 'actual-ai-lines' : 'actual-ai-links'}>
    {unique.map(id => <SourceLink key={id} {...props} id={id} withMessage={withMessage}/>)}
    {!unique.length && <span className="actual-ai-empty">{emptyLabel}</span>}
  </div>
}

// One numbered step of the report: the key point stays visible, the cited log lines fold away.
function Step({ no, title, keyPoint, log = false, count, children }: { no: string; title: string; keyPoint?: string | string[]; log?: boolean; count: number; children: ReactNode }) {
  const points = (Array.isArray(keyPoint) ? keyPoint : [keyPoint]).filter((point): point is string => Boolean(point))
  return <article className="actual-ai-step">
    <h5><span className="actual-ai-step-no">{no}</span>{title}</h5>
    {points.map(point => <p key={point} className={`actual-ai-step-key${log ? ' is-log' : ''}`}>{log ? <mark>{point}</mark> : point}</p>)}
    <details className="actual-ai-evidence-toggle"><summary>근거 로그 보기 · {count}건</summary>{children}</details>
  </article>
}

function EvidenceDetails({ supporting, counter, ...props }: Props & { supporting: string[]; counter: string[] }) {
  return <div className="actual-ai-evidence-details">
    <strong>지지 근거</strong><Sources {...props} ids={supporting}/>
    <strong>반증·복구 근거</strong><Sources {...props} ids={counter}/>
  </div>
}

export function TobyAnalysisDetails({ toby: t, onEvidence, messages, nextChecks = [] }: Props & { nextChecks?: string[] }) {
  const [metricPage, setMetricPage] = useState(0)
  useEffect(() => { setMetricPage(0) }, [t])
  const props = { toby: t, onEvidence, messages }
  const assessments = t.parallel_assessments ?? []
  const selected = t.selected_observation
  const pageMetrics = selected?.metrics.slice(metricPage * 20, (metricPage + 1) * 20) ?? []
  const pageIds = new Set(pageMetrics.map(m => m.item_id))
  const known = (id: string | null | undefined): id is string => Boolean(id && t.sources.some(source => source.event_id === id))
  const explain = (candidate: ApiTobyCauseCandidate) => {
    const finding = t.findings.find(item => item.event_id === candidate.lead_event_id)
    const related = assessments.filter(item => item.signal_event_ids.includes(candidate.lead_event_id))
    return { finding, reasons: [...new Set([finding?.relation_reason, ...related.map(item => item.reason)].filter((reason): reason is string => Boolean(reason)))] }
  }
  const lead = leadCandidate(t), leading = lead && explain(lead)
  const outcome = t.findings.find(finding => finding.event_id === t.anchor_event_id && !t.cause_candidates.some(candidate => candidate.lead_event_id === finding.event_id))
  const firstLook = [t.primary_event_id, t.first_observed_signal_id, lead?.lead_event_id].find(known)
  const firstSource = t.sources.find(source => source.event_id === firstLook)
  const aborts = t.abort_observation_event_ids
  const sourceIds = evidenceOrder(t)
  const locations = investigationLocations(t)
  const located = locations.flatMap(item => item.id ? [item.id] : [])
  const said = (id: string | undefined) => id ? messages?.[id] : undefined
  let no = 0
  const section = () => ++no
  return <>
    <section className="actual-ai-report-section" aria-label="AI 원인 요약">
      <h4 className="actual-ai-section-title">{section()}. 원인 요약</h4>
      <div className="actual-ai-headline">
        <p className="actual-ai-headline-text">{causeHeadline(t)}</p>
        <div className="actual-ai-conclusion"><Badge variant="outline">{causeLabels[t.cause_status]}</Badge>
          <span className="actual-ai-status-tags">
            {lead && <span>근거 강도 {strengthLabels[lead.evidence_strength]}</span>}
            {leading?.finding && <span>{recoveryLabels[leading.finding.recovery_status]}</span>}
            {!t.physical_cause_confirmed && <span className="actual-ai-caution">물리적 원인 미확인</span>}
          </span>
        </div>
        {firstSource && <Button variant="outline" size="sm" className="actual-ai-first-look" onClick={() => onEvidence(firstSource.event_id)}>먼저 볼 로그 열기 · {firstSource.source_file}:{firstSource.line_no}</Button>}
      </div>
    </section>

    <section className="actual-ai-report-section" aria-label="판단 근거">
      <h4 className="actual-ai-section-title">{section()}. 판단 근거</h4>
      <Step no={`${no}.1`} title={aborts.length ? `공정 중단 기록 ${aborts.length}건` : '선택한 사건 기록'}
        keyPoint={outcome && lead ? `${outcome.description} · ${recoveryLabels[outcome.recovery_status]}` : said(aborts[0] ?? t.anchor_event_id)}
        log={!(outcome && lead)} count={aborts.length || 1}>
        <Sources {...props} ids={aborts.length ? aborts : [t.anchor_event_id]} withMessage/>
      </Step>
      <Step no={`${no}.2`} title="처음 나타난 이상 신호" keyPoint={said(located[0])} log count={located.length}>
        <dl className="actual-ai-roles">
          {locations.map(({ labels, id, empty }) => <Fragment key={labels.join('|')}><dt>{labels.map(label => <span className="actual-ai-role-label" key={label}>{label}</span>)}</dt><dd>{id ? <SourceLink {...props} id={id} withMessage/> : <span className="actual-ai-empty">{empty}</span>}</dd></Fragment>)}
        </dl>
      </Step>
      {lead && leading && <Step no={`${no}.3`} title={`둘을 잇는 근거 · ${relationLabels[lead.incident_relation]}`}
        keyPoint={[...leading.reasons, `지지 근거 ${lead.supporting_event_ids.length}건 · ${lead.counter_event_ids.length ? `반대·복구 근거 ${lead.counter_event_ids.length}건` : '반대·복구 근거 없음'}`]}
        count={lead.supporting_event_ids.length + lead.counter_event_ids.length}>
        <span className="actual-ai-step-label">지지 근거</span>
        <Sources {...props} ids={lead.supporting_event_ids} emptyLabel="지지 근거 없음" withMessage/>
        {lead.counter_event_ids.length > 0 && <><span className="actual-ai-step-label">반대·복구 근거</span><Sources {...props} ids={lead.counter_event_ids} withMessage/></>}
      </Step>}
      {(assessments.length > 0 || t.parallel_context_event_ids.length > 0) && <Step no={`${no}.${lead ? 4 : 3}`} title="다른 실행과의 관계"
        keyPoint={assessments.map(assessment => `${relationLabels[assessment.relation]} · ${assessment.reason}`)}
        count={new Set([...assessments.flatMap(item => [...item.signal_event_ids, ...item.supporting_event_ids, ...item.counter_event_ids]), ...t.parallel_context_event_ids]).size}>
        {assessments.map((assessment, index) => <article className="actual-ai-observation" key={`${assessment.execution_id}-${index}`}>
          <div className="actual-ai-status-tags"><strong>{relationLabels[assessment.relation]}</strong><span>{recoveryLabels[assessment.recovery_status]}</span></div>
          <Sources {...props} ids={assessment.signal_event_ids}/>
          <EvidenceDetails {...props} supporting={assessment.supporting_event_ids} counter={assessment.counter_event_ids}/>
          <small>실행 ID: {assessment.execution_id}</small>
        </article>)}
        {t.parallel_context_event_ids.length > 0 && <><span className="actual-ai-step-label">AI가 인용한 주변 로그</span><Sources {...props} ids={t.parallel_context_event_ids} withMessage/></>}
      </Step>}
    </section>

    {nextChecks.length > 0 && <section className="actual-ai-report-section" aria-label="추가로 확인할 것">
      <h4 className="actual-ai-section-title">{section()}. 추가로 확인할 것</h4>
      <ol className="actual-ai-next-list">{nextChecks.map((item, index) => <li key={`${item}-${index}`}><span className="actual-ai-step-no">{no}.{index + 1}</span>{item}</li>)}</ol>
    </section>}

    {selected && <section className="actual-ai-report-section actual-ai-deviations" aria-label="선택한 편차 분석">
      <h4 className="actual-ai-section-title">{section()}. 확인된 편차</h4>
      {selected.batch_summary && <p className="actual-ai-empty" role="status">전체 {selected.batch_summary.total_items}개 · AI 설명 검증 {selected.batch_summary.reviewed_items}개 · 응답 확인 실패 {selected.batch_summary.failed_items}개 · AI 미검토 {selected.batch_summary.not_reviewed_items}개</p>}
      {selected.metrics.length > 20 && <div className="actual-ai-links"><Button variant="outline" size="sm" disabled={metricPage === 0} onClick={() => setMetricPage(p => p - 1)}>이전 편차</Button><span>{metricPage + 1} / {Math.ceil(selected.metrics.length / 20)} 페이지</span><Button variant="outline" size="sm" disabled={(metricPage + 1) * 20 >= selected.metrics.length} onClick={() => setMetricPage(p => p + 1)}>다음 편차</Button></div>}
      <div className="actual-ai-metrics-scroll" tabIndex={0} role="region" aria-label="편차 수치 비교표">
        <table className="actual-ai-metrics"><thead><tr><th>대상 · 비교 방식</th><th>현재 값</th><th>정상 평균</th><th>편차</th><th>설명 상태 · 계산 근거</th></tr></thead>
          <tbody>{pageMetrics.map((metric, index) => {
            const explanation = selected.explanations.find(item => item.item_id === metric.item_id)
            return <tr key={metric.item_id}>
              <th scope="row">편차 {metricPage * 20 + index + 1} · {metric.target} #{metric.occurrence}
                {metric.comparison_scope === 'function_execution_mean' && <small>Function 실행 평균</small>}
                {metric.readings !== null && <small>측정 {metric.readings}개</small>}
              </th>
              <td>{metricNumber(metric.observed, metric.unit)}</td>
              <td>{metricNumber(metric.baseline_mean, metric.unit)}
                {(metric.baseline_lower !== null || metric.baseline_upper !== null) && <small>범위 {metricNumber(metric.baseline_lower)} ~ {metricNumber(metric.baseline_upper, metric.unit)}</small>}
              </td>
              <td>{metricNumber(metric.change_percent, '%')}</td>
              <td><span>{explanation ? deviationReviewLabel(explanation) : '설명 미제공'}</span><Sources {...props} ids={metric.evidence_event_ids}/>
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
        <details><summary>계산 요약 · 적용 정상 기준</summary>
          {pageMetrics.map(metric => <p key={metric.item_id}>{metric.summary}</p>)}
          <p>기준 {selected.baseline_id} · 버전 {shown(selected.baseline_version)}</p>
          <Sources {...props} ids={selected.evidence_event_ids}/>
        </details>
      </details>
      {selected.items_truncated && <p className="actual-ai-empty">일부 편차 항목만 표시{selected.batch_summary ? ` · ${selected.batch_summary.displayed_items}/${selected.batch_summary.total_items}개` : ''}</p>}
      {selected.evidence_truncated && <p className="actual-ai-empty">일부 근거만 제공</p>}
    </section>}

    <h4 className="actual-ai-section-title">{section()}. 참고 자료</h4>
    {t.cause_candidates.length > 1 && <details className="actual-ai-candidates-all"><summary>원인 후보 {t.cause_candidates.length}개 모두 보기</summary>
      <div className="actual-ai-candidates">{t.cause_candidates.map((candidate, index) => {
        const { finding, reasons } = explain(candidate)
        return <article className="actual-ai-candidate" key={`${candidate.lead_event_id}-${index}`}>
          <div className="actual-ai-candidate-heading"><strong>후보 {index + 1}</strong>
            <Badge variant="secondary">{roleLabels[candidate.role]}</Badge>
            <Badge variant="outline">근거 강도 {strengthLabels[candidate.evidence_strength]}</Badge>
          </div>
          <p>{candidate.description}</p>
          <div className="actual-ai-status-tags"><span>{relationLabels[candidate.incident_relation]}</span>
            {finding && <span>{recoveryLabels[finding.recovery_status]}</span>}
            <span>물리적 원인 미확인</span>
          </div>
          <SourceLink {...props} id={candidate.lead_event_id} withMessage/>
          {reasons.length > 0 && <div className="actual-ai-relation-reason"><strong>관련성 판단 이유</strong>
            {reasons.map(reason => <p key={reason}>{reason}</p>)}</div>}
          <EvidenceDetails {...props} supporting={candidate.supporting_event_ids} counter={candidate.counter_event_ids}/>
        </article>
      })}</div>
    </details>}

    <details className="actual-ai-evidence-all"><summary>근거 로그 전체 · {sourceIds.length}개</summary>
      <ol className="actual-ai-evidence-index" aria-label="근거 로그 목록">{sourceIds.map(id => <li key={id}><SourceLink {...props} id={id} withMessage/></li>)}</ol>
    </details>

    <details className="actual-ai-context"><summary>분석 대상 · 정상 기준</summary>
      <dl className="actual-ai-roles">
        <dt>사건 유형</dt><dd>{t.incident_kind}</dd>
        <dt>규칙 지정 위치</dt><dd><SourceLink {...props} id={t.anchor_event_id}/></dd>
        <dt>공정 실행 ID</dt><dd>{shown(t.process_execution_id)}</dd>
        <dt>사건 실행 ID</dt><dd>{shown(t.incident_execution_id)}</dd>
        <dt>정상 기준 ID</dt><dd>{t.baseline_id ?? '선택된 정상 기준 없음'}</dd>
      </dl>
    </details>
  </>
}
