import { SherlogSelect } from '../components/ui/select'
import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { InfoIcon } from 'lucide-react'
import { AnalysisSteps } from '../components/AnalysisSteps'
import { Alert, AlertDescription, AlertTitle } from '../components/ui/alert'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '../components/ui/dialog'
import { formatDate } from '../log-selection/calendar.ts'
import type { AnalysisPreviewReceipt } from '../analysis-confirmation/types.ts'
import { ProgressModel } from './model.ts'
import { STAGE_NAMES, type ProgressAdapter, type Scenario } from './types.ts'
import type { ResultHandoff, ProgressSnapshot } from './types.ts'
import type { ProgressUpdate } from '../home/model.ts'
import './style.css'

const statusText = { running: '진행 중 · 목업', completed: '완료 · 목업', partial: '일부 실패 · 목업', failed: '실패 · 목업', cancelled: '취소됨 · 목업' }
const stageText = { pending: '대기', running: '진행 중', completed: '완료', skipped: '건너뜀', failed: '실패' }
const duration = (ms: number) => `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, '0')}`
export function ProgressScreen({ receipt, adapter, onBack, onProfile, onHome, onUpdate, initialSnapshot, onResult }: { onResult?: (handoff: ResultHandoff) => void; receipt: AnalysisPreviewReceipt; adapter: ProgressAdapter; onBack: () => void; onProfile: () => void; onHome?: () => void; onUpdate?: (update: ProgressUpdate) => void; initialSnapshot?: ProgressSnapshot }) {
  const [model] = useState(() => new ProgressModel(adapter, receipt, 500, initialSnapshot))
  const state = useSyncExternalStore(model.subscribe, model.snapshot)
  const [cancelOpen, setCancelOpen] = useState(false)
  const cancelButton = useRef<HTMLButtonElement>(null)
  const backButton = useRef<HTMLButtonElement>(null)
  useEffect(() => { if (!initialSnapshot) void model.start(); return model.dispose }, [model, initialSnapshot])
  useEffect(() => { onUpdate?.(structuredClone({ snapshot: state.snapshot, starting: state.starting, cancelling: state.cancelling, error: state.error })) }, [state.snapshot, state.starting, state.cancelling, state.error, onUpdate])
  const snapshot = state.snapshot, active = model.active()
  const { reading, choices, explicitErrorsOnly } = receipt.request.selection
  const { logs, profile } = reading
  const details = [
    `로그 파일 ${logs.summary.file_count}개 · 목업 목록`,
    `${reading.preview.rows.filter(row => row.kind !== 'Alarm' || reading.alarm.include).reduce((sum, row) => sum + row.totalLines, 0).toLocaleString('ko-KR')}줄 · 합성 예시 · 실제 파싱 안 함`,
    '실행 흐름 복원 단계의 모의 진행 · 웨이퍼 수 미확인',
    '중단·알람·값 이상 규칙의 모의 진행 · 실제 특이사항 미판정',
    explicitErrorsOnly ? '선택한 정상 기준 없음 · 비교 건너뜀' : choices.map(row => `${row.recipe} ${row.processType}: ${row.baseline ? `${row.baseline.name} v${row.baseline.version}` : '건너뜀'}`).join(' · '),
  ]
  return <main className="selection-main profile-main progress-main">
    <h1 className="title-1" tabIndex={-1}>새 분석 · 분석 진행</h1>
    <AnalysisSteps current="complete" logLabel={`${formatDate(logs.date)} · ${logs.moduleId.replace(/^module/, 'Module')}`} profileLabel={`${profile.name} v${profile.version}`} comparisonLabel={explicitErrorsOnly ? '비교 안 함 · 명시적 오류만' : '레시피·공정별 선택 완료'} />
    <Alert role="note" className="selection-preview"><InfoIcon aria-hidden="true" /><AlertTitle>목업 진행 화면이에요</AlertTitle><AlertDescription>파일을 읽거나 분석하지 않아요. 진행률·소요 시간·실패 파일은 화면 검증용 예시이며 실제 작업 상태가 아니에요. AI 해석은 여기서 돌리지 않아요.</AlertDescription></Alert>
    <Card className="progress-panel" role="region" aria-label="분석 진행">
      <div className="progress-panel-heading"><div><h2 className="title-2">분석 진행</h2><p className="caption">{formatDate(logs.date)} · {logs.moduleId.replace(/^module/, 'Module')} · {profile.name} v{profile.version}</p></div><div className="progress-heading-actions"><Badge variant="outline" className={`progress-status is-${snapshot?.status || 'running'}`} role="status">{state.starting ? '준비 중 · 목업' : state.cancelling ? '취소 요청 중 · 목업' : snapshot ? statusText[snapshot.status] : '시작 전 · 목업'}</Badge><Button ref={cancelButton} variant="outline" disabled={state.starting || state.cancelling || snapshot?.status !== 'running'} onClick={() => setCancelOpen(true)}>분석 취소</Button></div></div>
      <div className="progress-meter"><div className="progress-total"><strong className="num-l">{snapshot?.percent ?? 0}%</strong><span className="caption">{duration(snapshot?.elapsedMs ?? 0)} 경과 · 목업 시간 · 남은 시간 미확인</span></div>
      <div className="sl-progress" role="progressbar" aria-label="전체 목업 진행률" aria-valuemin={0} aria-valuemax={100} aria-valuenow={snapshot?.percent ?? 0}><i style={{ width: `${snapshot?.percent ?? 0}%` }} /></div>
      </div><ol className="progress-stages" aria-label="분석 처리 단계">{STAGE_NAMES.map((name, index) => {
        const row = snapshot?.stages[index], status = row?.status ?? 'pending'
        return <li key={name} className={`progress-stage is-${status}`} aria-current={status === 'running' ? 'step' : undefined}><span className="progress-stage-icon" aria-hidden="true">{status === 'completed' || status === 'skipped' ? '✓' : status === 'failed' ? '!' : index + 1}</span><div><h3 className="title-3">{name}</h3><p className="caption">{details[index]}</p></div><div className="progress-stage-meta"><Badge variant="outline" className={`progress-status is-${status}`}>{stageText[status]}</Badge><span className="mono-2">{status === 'pending' ? '—' : `${duration(row?.elapsedMs ?? 0)} · 예시`}</span></div></li>
      })}</ol><p className="progress-panel-note caption">AI 해석은 여기서 돌리지 않아요. 실제 결과 화면과 작업 API는 후속 연동이에요.</p>
    </Card>
    {state.error && <Alert variant="destructive"><AlertTitle>목업 요청 확인 필요</AlertTitle><AlertDescription>{state.error}{snapshot?.status === 'running' ? <Button variant="outline" disabled={state.cancelling} onClick={() => void model.refresh()}>상태 다시 확인</Button> : <Button variant="outline" disabled={state.starting} onClick={() => void model.start()}>목업 시작 재시도</Button>}</AlertDescription></Alert>}
    {snapshot?.failure && <Alert variant="destructive"><AlertTitle>{snapshot.status === 'partial' ? '일부 실패 · 결과 연결 확인 가능' : '분석 실패 · 목업'}</AlertTitle><AlertDescription><p>실패 단계: {STAGE_NAMES[['files', 'parse', 'pair', 'detect', 'compare'].indexOf(snapshot.failure.stage)]}</p><p className="mono-2 progress-file">예시 파일: {snapshot.failure.file}</p><p>{snapshot.failure.message}</p></AlertDescription></Alert>}
    {snapshot?.status === 'cancelled' && <Alert role="status"><AlertTitle>목업 진행을 취소했어요</AlertTitle><AlertDescription>결과 전달은 막았어요. 설정은 유지되며 실제 로그·분석 작업은 변경하지 않았어요.</AlertDescription></Alert>}
    <Card className="progress-demo" role="region" aria-label="목업 테스트 옵션"><label className="label-2" htmlFor="progress-scenario">다음 실행 시나리오 · 화면 테스트 전용</label><SherlogSelect id="progress-scenario" disabled={Boolean(active)} value={state.scenario} onChange={event => model.setScenario(event.target.value as Scenario)}><option value="success">정상 완료</option><option value="partial">일부 실패 · 결과 있음</option><option value="failure">실패 · 결과 없음</option></SherlogSelect><span className="caption">실행 중 변경할 수 없어요. 종료 후 시나리오를 골라 다시 실행할 수 있어요. 앱 종료 시 모의 진행은 사라져요.</span>{!active && snapshot && <Button variant="outline" onClick={() => void model.start()}>목업 다시 실행</Button>}</Card>
    {state.handoff && <Card className="progress-demo" role="region" aria-label="결과 화면 전달값"><h2 className="title-3">결과 화면 연결 준비</h2>{state.handoff.request.settingsSnapshot && <p className="caption">{state.handoff.request.settingsSnapshot.source==='backend'?'저장된 서버 설정 · 조회/저장 차수':'목업 설정 세션 버전'} {state.handoff.request.settingsSnapshot.revision} · 기준 초과 {state.handoff.request.settingsSnapshot.data.deviationPercent}% · 실제 정책 적용 안 함</p>}<p>{formatDate(state.handoff.request.selection.reading.logs.date)} · {state.handoff.request.selection.reading.profile.name} v{state.handoff.request.selection.reading.profile.version} · {state.handoff.snapshot.status === 'partial' ? '일부 실패' : '완료'} · 목업</p><p className="caption">선택 스냅샷과 목업 실행 상태를 전달값으로 준비했어요. 아래에서 합성 웨이퍼 결과를 확인할 수 있어요. 실제 API 결과는 아니에요.</p>{onResult && <Button onClick={() => onResult(structuredClone(state.handoff!))}>웨이퍼 결과 보기 · 목업</Button>}</Card>}
    <footer className="selection-footer progress-footer"><div className="progress-actions">{onHome && <Button variant="outline" onClick={onHome}>홈에서 기다리기</Button>}<Button ref={backButton} variant="outline" disabled={Boolean(active)} onClick={onBack}>설정 확인으로 돌아가기</Button>{snapshot?.failure && <Button variant="outline" onClick={onProfile}>② 읽는 방법으로</Button>}</div><Button disabled={!snapshot?.resultAvailable || state.cancelling} onClick={() => model.showResult()}>{snapshot?.status === 'partial' ? '이대로 결과 연결 확인 · 목업' : '결과 연결 확인 · 목업'}</Button><p className="caption">홈에서 기다려도 목업 진행은 계속돼요. 앱 종료 시 이력은 사라지며 실제 결과 본문·작업 API는 미연결이에요.</p></footer>
    <Dialog open={cancelOpen} onOpenChange={open => { if (!state.cancelling) setCancelOpen(open) }}><DialogContent className="progress-cancel-dialog" showCloseButton={!state.cancelling} onCloseAutoFocus={event => { event.preventDefault(); (cancelButton.current && !cancelButton.current.disabled ? cancelButton.current : backButton.current)?.focus() }}><DialogHeader><DialogTitle>목업 분석 진행 취소</DialogTitle><DialogDescription>모의 진행을 멈추고 설정은 유지해요. 요청 중 완료되면 완료 상태를 보여주며 취소됐다고 표시하지 않아요.</DialogDescription></DialogHeader><DialogFooter><Button variant="outline" disabled={state.cancelling} onClick={() => setCancelOpen(false)}>계속 진행</Button><Button variant="destructive" disabled={state.cancelling || snapshot?.status !== 'running'} onClick={async () => { await model.cancel(); setCancelOpen(false) }}>{state.cancelling ? '취소 요청 중…' : '취소 확인'}</Button></DialogFooter></DialogContent></Dialog>
  </main>
}
