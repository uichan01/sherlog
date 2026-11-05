import { SherlogSelect } from '../components/ui/select'
import { AnalysisFooter } from '../components/AnalysisWizard'
import { useEffect, useState, useSyncExternalStore } from 'react'
import { InfoIcon } from 'lucide-react'
import { AnalysisSteps } from '../components/AnalysisSteps'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Badge } from '../components/ui/badge'
import { Alert, AlertTitle, AlertDescription } from '../components/ui/alert'
import { LOG_TYPES, type LogType } from '../parsing-profile/types.ts'
import { formatDate } from '../log-selection/calendar.ts'
import { MOCK_REVIEW_LINES } from './fixtures.ts'
import { ReviewModel } from './model.ts'
import type { ReviewAdapter, ReviewApproval, ReviewLaunch, SampleLine } from './types.ts'
import './style.css'

function lineContent(line: SampleLine, ruleId: string) {
  if (line.highlight?.ruleId !== ruleId) return line.text
  const { start, end } = line.highlight
  return <>{line.text.slice(0, start)}<mark>{line.text.slice(start, end)}</mark>{line.text.slice(end)}</>
}
export function ProfileReviewScreen({ launch, adapter, onBack, onApproved }: { launch: ReviewLaunch; adapter: ReviewAdapter; onBack: () => void; onApproved: (approval: ReviewApproval) => void }) {
  const [model] = useState(() => new ReviewModel(adapter, launch))
  const state = useSyncExternalStore(model.subscribe, model.snapshot)
  const [kind, setKind] = useState<LogType>('Alarm')
  const [ruleId, setRuleId] = useState('Alarm-response')
  const [failedOnly, setFailedOnly] = useState(false)
  useEffect(() => { void model.propose(); return model.dispose }, [model])
  const busy = state.busy !== 'idle'
  const saving = state.busy === 'approving'
  const rules = state.candidate?.rules.filter(rule => rule.kind === kind) || []
  const rule = rules.find(item => item.id === ruleId) || rules[0]
  const blocked = model.blockedReason()
  const counts = state.report?.counts[kind]
  const lines = MOCK_REVIEW_LINES.filter(line => line.kind === kind && (!failedOnly || line.failed))
  const back = () => { if (saving) return; model.cancelPending(); onBack() }
  async function approve() { const approved = await model.approve(); if (approved) onApproved(approved) }
  function changeKind(value: LogType) { setKind(value); setRuleId(`${value}-timestamp`) }
  return <main className="selection-main profile-main review-main">
    <AnalysisSteps current={2} logLabel={`${formatDate(launch.logs.date)} · ${launch.logs.moduleId.replace(/^module/, 'Module')}`} profileLabel="프로파일 검토 중" />
    <h1 className="title-1" tabIndex={-1}>파싱 프로파일 검토</h1>
    <Alert role="note" className="selection-preview"><InfoIcon aria-hidden="true" /><AlertTitle>후보·원문·검증은 모두 목업이에요</AlertTitle><AlertDescription>선택한 파일 이름만 받았으며 파일 내용 읽기·패턴 실행·AI 호출은 하지 않아요. 승인은 앱 메모리에만 보관하고 종료·새로고침하면 사라져요.</AlertDescription></Alert>
    <div className="review-heading"><div><h2 className="title-2">{launch.name} · {kind} 규칙 후보 {state.candidate ? `v${state.candidate.version}` : ''}</h2><p className="caption">아래 원문은 선택 파일의 내용이 아닌 합성 예시예요. 200개 표본 수와 성공률도 고정 목업이에요.</p></div><Button variant="secondary" disabled={saving} onClick={back}>파싱 기준으로</Button></div>
    <div className="sl-seg review-kinds" role="group" aria-label="검토할 로그 종류">{LOG_TYPES.map(value => <button key={value} aria-pressed={kind === value} onClick={() => changeKind(value)}>{value}</button>)}</div>
    <p className="caption review-sample-names">준비한 파일 이름 · {launch.samples[kind].join(' · ')} · 내용 미열람</p>
    <div className="review-summary" aria-label="목업 검증 요약">
      <Card><span className="caption">파싱 성공 · {kind}</span><strong>{counts ? `${(counts.parsed / counts.sampled * 100).toFixed(1)}%` : '검증 전'}</strong>{counts && <progress className="review-parse-rate" aria-label={`${kind} 목업 파싱 성공률`} value={counts.parsed} max={counts.sampled} />}<span className="caption">{counts ? `${counts.parsed}/${counts.sampled} · 목업` : '현재 규칙 재검증 필요'}</span></Card>
      <Card><span className="caption">실패한 기록</span><strong>{counts ? `${counts.sampled - counts.parsed}개` : '—'}</strong><span className="caption">전체 파일 실패 수가 아니에요</span></Card>
      <Card><span className="caption">검토가 필요한 규칙</span><strong>{state.report ? `${state.report.rules.filter(item => item.status === 'review').length}개` : '—'}</strong><span className="caption">세 종류 합계 · 목업</span></Card>
      <Card><span className="caption">알람 발생 · 처리 표기</span><strong>{state.report ? `${state.report.occurrenceCount} · ${state.report.responseCount}` : '—'}</strong><span className="caption">발생·처리 건수 예시 · 짝 검증 미연결</span></Card>
    </div>
    {busy && <p role="status">{state.busy === 'proposing' ? '목업 후보를 준비하고 있어요…' : state.busy === 'validating' ? '목업 검증 응답을 기다리고 있어요…' : '목업 승인을 처리하고 있어요…'}</p>}
    {state.error && <Alert variant="destructive"><AlertTitle>검토 요청 실패</AlertTitle><AlertDescription>{state.error}<Button variant="secondary" onClick={() => void model.retry()}>요청 다시 확인</Button></AlertDescription></Alert>}
    <div className="review-workspace">
      <Card role="region" aria-labelledby="review-source-title" className="review-source"><div className="review-panel-heading"><div><h2 id="review-source-title" className="title-3">샘플 원문 · 합성 예시</h2><p className="caption">{rule?.label || '규칙'} 관련 행은 강조해요. 실제 패턴 매칭 결과가 아니에요.</p></div><label className="sl-check"><input type="checkbox" checked={failedOnly} onChange={event => setFailedOnly(event.target.checked)} />실패한 줄만</label></div>
        <div className="review-lines sl-log" aria-label={`${kind} 합성 원문`} tabIndex={0}>
          {lines.map(line => <div key={`${line.kind}-${line.line}`} className={`review-line${line.failed ? ' is-failed' : ''}${rule && line.ruleIds.includes(rule.id) ? ' is-related' : ''}`}><span className="review-line-number">{line.line}</span><div><span className="review-line-file caption">{line.file}:{line.line}</span><code>{lineContent(line, rule?.id || '')}</code></div></div>)}
          {!lines.length && <p className="caption">표시할 실패 예시가 없어요. 전체 표본에 실패가 없다는 뜻은 아니에요.</p>}
        </div><p className="caption">표본 전체가 아닌 일부 합성 행이에요. 빨간 배경은 파싱 실패 예시이며 설비 이상 판정이 아니에요.</p>
      </Card>
      <Card role="region" aria-labelledby="review-rules-title" className="review-rules"><h2 id="review-rules-title" className="title-3">추출 규칙</h2><p className="caption">규칙을 고르면 합성 예시에서 관련 행을 강조해요.</p><div className="review-rule-list" role="group" aria-label={`${kind} 추출 규칙`}>
        {rules.map(item => { const result = state.report?.rules.find(value => value.id === item.id); return <button key={item.id} className="review-rule" aria-pressed={rule?.id === item.id} onClick={() => setRuleId(item.id)}><strong>{item.label}</strong><span className="caption">{result ? `${result.matched}/${result.sampled}` : '검증 전'}</span><Badge variant="outline" className={result?.status === 'review' ? 'review-warning' : ''}>{!result ? '확인 전' : result.status === 'ignored' ? '무시' : result.status === 'review' ? '검토 필요' : '통과'}</Badge><code className="review-rule-pattern">{item.pattern}</code></button> })}
      </div>
      {rule && <div className="review-editor"><label htmlFor="review-pattern">{rule.label} 패턴 직접 수정{rule.required ? ' · 필수 규칙' : ''}</label><textarea id="review-pattern" className="review-textarea" maxLength={2000} value={rule.pattern} disabled={state.busy === 'proposing' || saving} onChange={event => model.editRule(rule.id, { pattern: event.target.value })} spellCheck={false} /><label className="review-mode" htmlFor="review-mode">처리 방식<SherlogSelect id="review-mode" value={rule.mode} disabled={state.busy === 'proposing' || saving} onChange={event => model.editRule(rule.id, { mode: event.target.value as 'extract' | 'ignore' })}><option value="extract">추출</option><option value="ignore">무시</option></SherlogSelect></label><p className="caption">규칙을 바꾸면 검증이 무효화돼요. 실제 정규식 문법·일치 검사는 DATA 연결 후 제공해요.</p><Alert role="note" className="selection-preview"><AlertTitle>제안 이유 · 고정 목업</AlertTitle><AlertDescription>{rule.reason}</AlertDescription></Alert></div>}
      <Button variant="secondary" disabled={Boolean(model.draftProblem()) || state.busy === 'proposing' || saving || state.busy === 'validating'} onClick={() => void model.validate()}>현재 규칙 목업 검증</Button>
      </Card>
    </div>
    <Card className="review-feedback"><label htmlFor="review-feedback" className="label-1">다시 제안받을 때 알려줄 내용</label><textarea id="review-feedback" className="review-textarea" maxLength={1000} value={state.feedback} disabled={busy} onChange={event => model.setFeedback(event.target.value)} placeholder="예: 응답 뒤 괄호 설명이 없는 행도 확인해 주세요" /><Button variant="secondary" disabled={busy} onClick={() => void model.propose()}>다시 제안받기 · 목업</Button><p className="caption">목업 재제안은 고정 규칙으로 새 버전을 만들어요. 입력 내용을 AI에 전송하거나 규칙에 반영하지 않아요.</p></Card>
    {state.report && <Card className="review-warning-card" role="region" aria-label="검증 경고 확인"><h2 className="title-3">승인 전 확인</h2><ul>{state.report.warnings.map(warning => <li key={warning}>{warning}</li>)}</ul>{!state.report.canProceed && <p role="alert">필수 규칙을 읽을 수 없어 승인할 수 없어요. 추출 모드와 패턴을 확인한 뒤 다시 검증해 주세요.</p>}<label className="sl-check"><input type="checkbox" checked={state.accepted} disabled={busy} onChange={event => model.acceptWarnings(event.target.checked)} />경고를 검토했고 실제 저장이 아닌 세션 목업 승인임을 확인했어요</label></Card>}
    <AnalysisFooter className="selection-footer review-footer"><p id="review-approve-reason" className="caption" role="status">{blocked || '현재 검증한 목업 후보를 세션에 보관할 수 있어요.'}</p><Button variant="ghost" disabled={saving} onClick={back}>나중에</Button><Button disabled={Boolean(blocked)} aria-describedby="review-approve-reason" onClick={() => void approve()}>목업 승인·세션에 저장</Button></AnalysisFooter>
  </main>
}
