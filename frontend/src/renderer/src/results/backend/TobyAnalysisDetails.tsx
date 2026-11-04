import { Fragment } from 'react'
import type { ApiTobyExplanation } from '../../../../shared/api-types.ts'
import { Badge } from '../../components/ui/badge'
import { Button } from '../../components/ui/button'

const relationLabels = {
  direct_log_link: '로그에 직접 연결 근거 있음', plausible: '관련 가능성 있음',
  linked_candidate: '연결 근거가 있는 후보', not_established: '연결 근거 부족',
  unrelated: '관련 없음으로 판단', separate_or_recovered: '별도 관측 또는 복구된 징후',
}
const recoveryLabels = { recovered: '복구 관측됨', not_observed: '검사 구간에서 복구 미관측', unknown: '복구 여부 미확인' }
const observationLabels = { directly_observed: '직접 관측', inferred: '추정', unknown: '관측 상태 미확인' }
const roleLabels = { direct_failure: '직접 오류', preceding_signal: '선행 신호', other_observation: '기타 관측' }
const strengthLabels = { high: '높음', medium: '중간', low: '낮음' }
const causeLabels = { direct_log_evidence: '로그상 직접 근거 있음', plausible: '관련 가능성 있음', unknown: '원인 확인 불가' }
const unfinished = (t: ApiTobyExplanation) => ['OPEN_AT_CAPTURE_END', 'END_NOT_RECORDED'].includes(t.incident_kind)
const shown = (value: unknown) => value === null || value === undefined ? '미제공' : String(value)

type Props = { toby: ApiTobyExplanation; onEvidence: (id: string) => void }

function SourceLink({ toby, id, onEvidence }: Props & { id: string }) {
  const source = toby.sources.find(item => item.event_id === id)
  // Never turn a snapshot ID or an unknown reference into a public event link.
  if (!source) return id === toby.anchor_event_id
    ? <Button className="actual-ai-source" variant="link" size="sm" onClick={() => onEvidence(id)}>{id}</Button>
    : <span className="actual-ai-empty">원문 위치 미확인</span>
  return <Button className="actual-ai-source" variant="link" size="sm" onClick={() => onEvidence(id)}
    title={`${source.source_root}\n${id}\n${source.ts ?? '시각 미상'} · ${source.source_module}`}>
    {source.source_file}:{source.line_no}<span className="actual-ai-source-meta">{source.source_module} · {source.ts ?? '시각 미상'}</span>
  </Button>
}

function Sources({ ids, ...props }: Props & { ids: string[] }) {
  return <div className="actual-ai-links">{[...new Set(ids)].map(id => <SourceLink key={id} {...props} id={id}/>)}{!ids.length && <span className="actual-ai-empty">제시된 근거 없음</span>}</div>
}

function EvidenceDetails({ supporting, counter, ...props }: Props & { supporting: string[]; counter: string[] }) {
  return <details className="actual-ai-evidence-details"><summary>지지·반증 근거 보기</summary>
    <strong>지지 근거</strong><Sources {...props} ids={supporting}/>
    <strong>반증·복구 근거</strong><Sources {...props} ids={counter}/>
  </details>
}

export function TobyAnalysisDetails({ toby: t, onEvidence }: Props) {
  const props = { toby: t, onEvidence }
  const assessments = t.parallel_assessments ?? []
  const roles = [
    ['우선 조사 위치', t.primary_event_id, '우선 조사 위치 미확인'],
    ['최초 관측 신호', t.first_observed_signal_id, '사건과 연결된 첫 신호 미확인'],
    ...(unfinished(t) ? [['마지막 관측 위치', t.last_observed_event_id, '마지막 실행 위치 미확인']] : []),
  ] as const
  return <>
    <p className="actual-ai-conclusion"><Badge variant="outline">{causeLabels[t.cause_status]}</Badge>
      <span>{t.physical_cause_confirmed ? '물리적 원인 확인으로 반환됨 · 원문 검토 필요' : '물리적 원인 미확인'}</span>
    </p>
    <dl className="actual-ai-roles">
      {roles.map(([label, id, empty]) => <Fragment key={label}><dt>{label}</dt><dd>{id ? <SourceLink {...props} id={id}/> : empty}</dd></Fragment>)}
      <dt>관측된 중단 기록</dt><dd><Sources {...props} ids={t.abort_observation_event_ids}/></dd>
      <dt>병렬·주변 실행 근거</dt><dd><Sources {...props} ids={t.parallel_context_event_ids}/></dd>
    </dl>
    {unfinished(t) && <p className="actual-ai-contract-note">마지막 관측 위치는 End가 확인되지 않은 실행의 마지막 기록입니다. 오류 발생 지점이나 PC 종료 원인을 뜻하지 않습니다.</p>}

    <div className="actual-ai-candidates">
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
          <div className="actual-ai-relation-reason"><strong>관련성 판단 이유</strong>
            {reasons.length ? reasons.map(reason => <p key={reason}>{reason}</p>) : <p className="actual-ai-empty">별도의 관련성 판단 이유가 제공되지 않았습니다.</p>}
          </div>
          <EvidenceDetails {...props} supporting={candidate.supporting_event_ids} counter={candidate.counter_event_ids}/>
        </article>
      })}
      {!t.cause_candidates.length && <p className="actual-ai-empty">제시된 원인 후보가 없습니다. 관측 사실과 조사 위치를 확인해 주세요.</p>}
    </div>

    <details className="actual-ai-observations" open={!t.cause_candidates.length}>
      <summary>관측별 판단 · {t.findings.length}건</summary>
      {t.findings.map((finding, index) => <article className="actual-ai-observation" key={`${finding.event_id}-${index}`}>
        <div className="actual-ai-status-tags"><Badge variant="outline">{observationLabels[finding.observation_status]}</Badge>
          <span>{relationLabels[finding.incident_relation]}</span><span>{recoveryLabels[finding.recovery_status]}</span>
        </div>
        <p>{finding.description}</p>
        <SourceLink {...props} id={finding.event_id}/>
        <div className="actual-ai-relation-reason"><strong>관련성 판단 이유</strong><p>{finding.relation_reason || '별도 판단 이유 미제공'}</p></div>
        <EvidenceDetails {...props} supporting={finding.evidence_event_ids} counter={finding.counter_event_ids ?? []}/>
      </article>)}
      {!t.findings.length && <p>별도로 정리된 관측 사실이 없습니다.</p>}
    </details>

    <details className="actual-ai-observations">
      <summary>다른 실행과의 관련성 검토 · {assessments.length}건</summary>
      {assessments.map((assessment, index) => <article className="actual-ai-observation" key={`${assessment.execution_id}-${index}`}>
        <div className="actual-ai-status-tags"><strong>{relationLabels[assessment.relation]}</strong><span>{recoveryLabels[assessment.recovery_status]}</span></div>
        <p><strong>관련성 판단 이유</strong> · {assessment.reason}</p>
        <Sources {...props} ids={assessment.signal_event_ids}/>
        <EvidenceDetails {...props} supporting={assessment.supporting_event_ids} counter={assessment.counter_event_ids}/>
        <small>실행 ID: {assessment.execution_id}</small>
      </article>)}
      {!assessments.length && <p>저장된 별도 검토 결과가 없습니다. 다른 실행을 모두 확인했다는 의미는 아닙니다.</p>}
    </details>

    <details className="actual-ai-context"><summary>분석 대상 · 정상 기준 · 원문 목록</summary>
      <dl className="actual-ai-roles">
        <dt>사건 유형</dt><dd>{t.incident_kind}</dd>
        <dt>규칙 지정 위치</dt><dd><SourceLink {...props} id={t.anchor_event_id}/></dd>
        <dt>공정 실행 ID</dt><dd>{shown(t.process_execution_id)}</dd>
        <dt>사건 실행 ID</dt><dd>{shown(t.incident_execution_id)}</dd>
        <dt>정상 기준 ID</dt><dd>{t.baseline_id ?? '선택된 정상 기준 없음'}</dd>
      </dl>
      <p className="actual-ai-contract-note">정상 기준 ID는 선택한 기준입니다. 실제 정상 비교 도구 사용 여부는 아래 조회 기록에서 확인할 수 있습니다.</p>
      <Sources {...props} ids={t.sources.map(source => source.event_id)}/>
    </details>
  </>
}
