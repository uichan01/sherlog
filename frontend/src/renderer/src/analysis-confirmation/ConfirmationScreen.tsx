import { AnalysisFooter } from '../components/AnalysisWizard'
import { useState, useSyncExternalStore, useEffect } from 'react'
import { InfoIcon, PencilIcon } from 'lucide-react'
import { AnalysisSteps } from '../components/AnalysisSteps'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Badge } from '../components/ui/badge'
import { Alert, AlertDescription, AlertTitle } from '../components/ui/alert'
import { formatDate } from '../log-selection/calendar.ts'
import type { ComparisonSelection } from '../baseline-selection/types.ts'
import { scopeKey } from '../baseline-selection/types.ts'
import type { AnalysisPreviewReceipt, ConfirmationAdapter } from './types.ts'
import type { SettingsSnapshot } from '../analysis-settings/types.ts'
import { ConfirmationModel, selectionProblem } from './model.ts'
import './style.css'

export function ConfirmationScreen({ selection, adapter, onEdit, onStart, settingsSnapshot, onSubmitting, intent = 'new' }: { intent?: 'new' | 'edit'; selection: ComparisonSelection; adapter: ConfirmationAdapter; onEdit: (step: 1 | 2 | 3) => void; onStart?: (receipt: AnalysisPreviewReceipt) => void; settingsSnapshot?: SettingsSnapshot; onSubmitting?: (busy: boolean) => void }) {
  const [model] = useState(() => new ConfirmationModel(adapter, selection))
  const state = useSyncExternalStore(model.subscribe, model.snapshot)
  useEffect(() => model.dispose, [model])
  useEffect(() => { onSubmitting?.(state.submitting); return () => onSubmitting?.(false) }, [onSubmitting, state.submitting])
  const { reading, choices } = selection, { logs, profile, alarm, preview } = reading
  const moduleName = logs.moduleId.replace(/^module/, 'Module')
  const notCompared = choices.filter(choice => choice.baseline === null)
  const compared = choices.length - notCompared.length
  const excludedAlarm = !alarm.include
  const exampleLines = preview.rows.filter(row => row.kind !== 'Alarm' || alarm.include).reduce((sum, row) => sum + row.totalLines, 0)
  const period = logs.summary.first_ts && logs.summary.last_ts ? `${logs.summary.first_ts} ～ ${logs.summary.last_ts}` : '미확인 · 공정 색인 미연결'
  const invalid = selectionProblem(selection)
  const blocked = model.blockedReason()
  const editing = intent === 'edit'
  function edit(step: 1 | 2 | 3) { if (!state.submitting) onEdit(step) }
  async function start() { await model.start(); const receipt = model.snapshot().receipt; if (receipt && onStart) { onStart(structuredClone(receipt)); model.resetReceipt() } }
  return <main className="selection-main profile-main confirmation-main">
    <h1 className="title-1" tabIndex={-1}>{editing ? '분석 설정 변경 · 확인' : '새 분석 · 확인 · 분석 시작'}</h1>
    <AnalysisSteps current={4} logLabel={`${formatDate(logs.date)} · ${moduleName}`} profileLabel={`${profile.name} v${profile.version}`} comparisonLabel={selection.explicitErrorsOnly ? '비교 안 함 · 명시적 오류만' : `${compared}/${choices.length}개 범위 비교`} onLogs={state.submitting ? undefined : () => edit(1)} onProfile={state.submitting ? undefined : () => edit(2)} onComparison={state.submitting ? undefined : () => edit(3)} />
    <section className="confirmation-intro"><h2 className="title-2">4. 확인 · {editing ? '다시 분석' : '분석 시작'}</h2><p className="caption">{editing ? '현재 결과에 사용한 설정을 확인해요. 필요한 항목만 바꾼 뒤 다시 분석할 수 있어요.' : '고른 설정을 확인해요. 바꿀 곳이 있으면 해당 단계로 돌아갈 수 있어요.'}</p></section>
    {settingsSnapshot && <Card role="region" aria-label="분석 설정 스냅샷" className="confirmation-panel"><h2 className="title-3">{settingsSnapshot.source==='backend'?'서버에서 저장한 설정 · 조회/저장 차수':'목업 설정 · 세션 버전'} {settingsSnapshot.revision}</h2><p className="caption">End 누락 {settingsSnapshot.data.missingEndMinutes}분 · 기준 초과 {settingsSnapshot.data.deviationPercent}% · 요청 옵션이며 실제 탐지는 수행하지 않아요. 새 분석을 시작할 때의 저장값을 유지해요.</p></Card>}
    <Alert role="note" className="selection-preview"><InfoIcon aria-hidden="true" /><AlertTitle>지금은 목업 분석 요청만 확인해요</AlertTitle><AlertDescription>실제 API·파일 읽기·파싱·AI·작업 생성은 호출하지 않아요. {editing ? '다시 분석' : '분석 시작'} 버튼은 요청 예시를 확인한 뒤 목업 진행 화면으로 이동해요. 표시되는 진행률은 실제 분석이 아니에요.</AlertDescription></Alert>
    <div className="confirmation-cards">
      <Card role="region" aria-labelledby="confirmation-logs-title" className="confirmation-panel"><div className="confirmation-panel-heading"><h2 id="confirmation-logs-title" className="title-3"><span className="confirmation-complete" aria-hidden="true">✓</span>1 로그 선택</h2><Button variant="outline" size="sm" disabled={state.submitting} onClick={() => edit(1)} aria-label="로그 선택 바꾸기"><PencilIcon aria-hidden="true" />바꾸기</Button></div><dl><dt>날짜 · 모듈</dt><dd>{formatDate(logs.date)} · {moduleName}</dd><dt>경로</dt><dd className="mono-2">{logs.resolvedPath}</dd><dt>파일 수</dt><dd>{logs.summary.file_count}개 · 목업</dd></dl><p className="caption">{logs.pathSource === 'electron' ? '폴더 경로만 실제 선택 · 파일/권한 미확인' : '경로·접근 상태는 목업'} · 선택 날짜에 시작한 공정 기준</p></Card>
      <Card role="region" aria-labelledby="confirmation-profile-title" className="confirmation-panel"><div className="confirmation-panel-heading"><h2 id="confirmation-profile-title" className="title-3"><span className="confirmation-complete" aria-hidden="true">✓</span>2 읽는 방법</h2><Button variant="outline" size="sm" disabled={state.submitting} onClick={() => edit(2)} aria-label="읽는 방법 바꾸기"><PencilIcon aria-hidden="true" />바꾸기</Button></div><strong>{profile.name} v{profile.version}</strong><ul className="confirmation-read-rates">{preview.rows.map(row => <li key={row.kind}><span>{row.kind}</span><span>{row.sampledLines ? `${(row.readLines / row.sampledLines * 100).toFixed(1).replace(/\.0$/, '')}%` : '미검사'} · {row.readLines}/{row.sampledLines}</span></li>)}</ul><p className="caption">앞 200줄 목업 검사 · {alarm.include ? 'Alarm 포함' : 'Alarm 제외'}</p><p className="caption confirmation-path">알람 경로: {alarm.folder || '없음'}</p></Card>
      <Card role="region" aria-labelledby="confirmation-baseline-title" className="confirmation-panel"><div className="confirmation-panel-heading"><h2 id="confirmation-baseline-title" className="title-3"><span className="confirmation-complete" aria-hidden="true">✓</span>3 비교 기준</h2><Button variant="outline" size="sm" disabled={state.submitting} onClick={() => edit(3)} aria-label="비교 기준 바꾸기"><PencilIcon aria-hidden="true" />바꾸기</Button></div>{choices.length ? <ul className="confirmation-choices">{choices.map(choice => <li key={scopeKey(choice)}><strong>{choice.recipe} · {choice.processType}</strong><span>{choice.baseline ? `${choice.baseline.name} v${choice.baseline.version} 비교` : '비교 안 함'}</span></li>)}</ul> : <p className="caption">확인된 레시피 없음 · 정상 기준 비교 없이 진행하는 목업 설정이에요.</p>}<p className="caption">기준과 학습 결과는 목업·세션 데이터예요.</p></Card>
    </div>
    <Card role="region" aria-labelledby="confirmation-target-title" className="confirmation-panel"><h2 id="confirmation-target-title" className="title-3">분석 대상 · 예시</h2><div className="confirmation-targets"><div><span className="caption">기간 · 목업</span><strong>{period}</strong></div><div><span className="caption">웨이퍼</span><strong>미확인</strong><span className="caption">파일 수에서 추정하지 않아요</span></div><div><span className="caption">로그 줄 수 · 합성 예시</span><strong>{exampleLines.toLocaleString('ko-KR')}줄</strong><span className="caption">{excludedAlarm ? 'Alarm 예시 제외' : '포함 종류 예시 합계'} · 실제 전체 파싱 전</span></div><div><span className="caption">예상 소요</span><strong>미확인</strong><span className="caption">성능 측정·예측 API 미연결</span></div></div></Card>
    <Card role="region" aria-labelledby="confirmation-warnings-title" className="confirmation-panel"><h2 id="confirmation-warnings-title" className="title-3">확인할 점</h2><ul className="confirmation-warnings">
      <li><Badge variant="outline">비교 기준</Badge><span>{notCompared.length ? `${notCompared.map(choice => `${choice.recipe} · ${choice.processType}`).join(', ')}는 비교하지 않고 명시적인 오류만 확인하는 설정이에요.` : choices.length ? '선택한 모든 범위에 정상 기준을 적용하는 목업 설정이에요.' : '레시피가 확인되지 않았어요. 실제 연결 시 공정 색인 결과를 먼저 확인해야 해요.'}</span></li>
      {excludedAlarm && <li><Badge variant="outline">Alarm 제외</Badge><span>②에서 알람 없이 진행을 확인했어요. 알람 관측 여부는 실제 API 연결 후 다시 확인해야 해요.</span></li>}
      <li><Badge variant="outline">접근 상태</Badge><span>{moduleName}만 분석 대상으로 골랐어요. 실제 파일 존재·권한은 확인 전이며 다른 모듈의 접근 권한을 여기서 단정하지 않아요.</span></li>
      <li><Badge variant="outline">AI 해석</Badge><span>분석 시작으로 AI를 자동 호출하지 않아요. 실제 해석은 결과 화면에서 필요한 항목을 골라 요청하는 후속 기능이에요.</span></li>
    </ul></Card>
    <div className="confirmation-remember"><label className="sl-check"><input type="checkbox" checked={state.remember} disabled={state.submitting} onChange={event => model.setRemember(event.target.checked)} />이 설정을 {moduleName} 기본으로 기억하기 · 목업 옵션</label><p className="caption">옵션을 요청 예시에 포함해요. 실제 설정 저장·다음 분석 자동 복원은 수행하지 않아요.</p></div>
    {invalid && <Alert variant="destructive"><AlertTitle>설정 확인 필요</AlertTitle><AlertDescription>{invalid}</AlertDescription></Alert>}
    {state.error && <Alert variant="destructive"><AlertTitle>목업 요청 준비 실패</AlertTitle><AlertDescription>{state.error}<Button variant="secondary" onClick={() => void start()}>목업 요청 다시 확인</Button></AlertDescription></Alert>}
    {state.receipt && <Card role="region" aria-label="목업 분석 요청 확인" className="confirmation-panel confirmation-receipt"><h2 className="title-3">목업 요청 예시를 준비했어요</h2><p>{formatDate(state.receipt.request.selection.reading.logs.date)} · {moduleName} · {state.receipt.request.selection.reading.profile.name} v{state.receipt.request.selection.reading.profile.version}</p><p>{state.receipt.request.selection.explicitErrorsOnly ? '모든 범위 비교 안 함' : `${compared}개 범위 정상 기준 비교`} · {state.receipt.request.rememberDefaults ? '기본 기억 옵션 포함' : '기본 기억 옵션 미포함'} · AI 요청 안 함</p><p className="caption">실제 분석 작업은 만들지 않았어요. 8번 진행 화면·진행률·취소는 다음 작업에서 연결해요.</p><Button variant="outline" onClick={() => model.resetReceipt()}>요청 예시 다시 준비하기</Button></Card>}
    <AnalysisFooter className="selection-footer profile-footer wizard-navigation-footer confirmation-footer"><span className="confirmation-footer-rule" aria-hidden="true" /><Button variant="secondary" size="lg" aria-label="이전 · 비교 기준" disabled={state.submitting} onClick={() => edit(3)}>이전</Button>{blocked && <p id="confirmation-start-reason" className="caption" role="status">{blocked}</p>}<Button size="lg" aria-label={`${editing ? '다시 분석' : '분석 시작'} · 목업`} disabled={Boolean(blocked)} aria-describedby={blocked ? 'confirmation-start-reason' : undefined} onClick={() => void start()}>{state.submitting ? '준비 중…' : editing ? '다시 분석' : '분석 시작'}</Button></AnalysisFooter>
  </main>
}
