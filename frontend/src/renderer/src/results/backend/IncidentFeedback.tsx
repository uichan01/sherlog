import { useEffect, useId, useRef, useState, useSyncExternalStore } from 'react'
import { CheckCheckIcon, MessageSquareIcon, XCircleIcon } from 'lucide-react'
import { Button } from '../../components/ui/button'
import { Badge } from '../../components/ui/badge'
import { IncidentFeedbackModel, type FeedbackApi, type FeedbackAction } from './feedbackModel.ts'
import { classifications } from './followupModel.ts'
import './feedback.css'

const labels = { confirmed: '확인함', irrelevant: '관련 없음', note: '메모', classification_override: '사용자 분류 수정' }
export function IncidentFeedback({ api, jobId, incidentId }: { api: FeedbackApi; jobId: string; incidentId: string }) {
  const [model] = useState(() => new IncidentFeedbackModel(api, jobId, incidentId))
  const state = useSyncExternalStore(model.subscribe, model.snapshot)
  const noteId = useId(), errorId = useId(), headingId = useId()
  const input = useRef<HTMLTextAreaElement>(null)
  useEffect(() => { void model.initialize(); return model.dispose }, [model])
  const writable = model.canWrite()
  const decision = state.feedback.slice().reverse().find(row => row.action === 'confirmed' || row.action === 'irrelevant')
  async function save(action: FeedbackAction) {
    await model.save(action)
    if (model.snapshot().noteError) input.current?.focus()
  }
  return <section className="incident-feedback" aria-labelledby={headingId} aria-busy={state.loading || state.saving}>
    <div className="incident-feedback-heading"><h3 id={headingId}>사용자 판단</h3><Button variant="outline" size="sm" disabled={state.loading || state.saving} onClick={() => void model.refresh()}>판단 이력 새로고침</Button></div>
    <p className="caption">사건에 대한 검토 기록이에요. 원래 코드 후보와 AI 분류는 바꾸지 않아요.</p>
    {decision && <p className="incident-feedback-decision"><span>최근 판단</span><Badge variant="outline">{labels[decision.action]}</Badge>{state.needsRefresh && <span className="caption">새로 확인 필요</span>}</p>}
    {state.loading && <p role="status">작업 상태와 판단 이력을 불러오고 있어요…</p>}
    {!state.loading && !state.needsRefresh && !writable && !state.saving && <p role="status">분석이 아직 끝나지 않았어요. 작업이 종료된 뒤 판단을 남길 수 있어요.</p>}
    {state.error && <p role="alert" className="incident-feedback-error">{state.error}</p>}
    <div className="incident-feedback-actions"><Button variant="outline" disabled={!writable} onClick={() => void save('confirmed')}><CheckCheckIcon aria-hidden="true"/>확인함</Button><Button variant="outline" disabled={!writable} onClick={() => void save('irrelevant')}><XCircleIcon aria-hidden="true"/>관련 없음</Button></div>
    <label htmlFor={noteId}>검토 메모 <span className="caption">최대 2000자</span></label>
    <textarea ref={input} id={noteId} value={state.note} maxLength={4000} aria-invalid={Boolean(state.noteError)} aria-describedby={state.noteError ? errorId : undefined} disabled={state.saving} onChange={event => model.setNote(event.target.value)} placeholder="확인한 내용이나 추가로 살펴볼 점을 남겨 주세요."/>
    {state.noteError && <p role="alert" id={errorId} className="incident-feedback-error">{state.noteError}</p>}
    <div className="incident-feedback-actions"><Button variant="outline" disabled={!writable} onClick={() => void save('note')}><MessageSquareIcon aria-hidden="true"/>메모 저장</Button><span className="caption">{[...state.note].length}/2000자</span></div>
    {state.saving && <p role="status">판단을 저장하고 이력을 확인하고 있어요…</p>}
    {state.notice && <p role="status">{state.notice}</p>}
    <details className="incident-feedback-history"><summary>저장된 판단 이력 {state.feedback.length}개</summary>{!state.feedback.length && !state.loading && <p>{state.needsRefresh ? '이력을 다시 불러와 확인해 주세요.' : '아직 저장된 판단이 없어요.'}</p>}<ol>{state.feedback.map((row, index) => ({ row, index })).reverse().map(({ row, index }) => <li key={`${index}-${row.created_at}`}>
      <div className="incident-feedback-history-heading"><strong>{labels[row.action]}</strong><time dateTime={row.created_at}>{new Date(row.created_at).toLocaleString('ko-KR')}</time></div>
      {row.note && <p>{row.note}</p>}
      {row.action === 'classification_override' && <p>{row.before ? classifications[row.before] : '기록 없음'} → {row.after ? classifications[row.after] : '기록 없음'}{row.analysis_id && <span className="caption"> · AI 요청 {row.analysis_id}</span>}</p>}
    </li>)}</ol></details>
  </section>
}
