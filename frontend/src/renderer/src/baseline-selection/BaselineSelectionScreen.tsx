import { AnalysisFooter } from '../components/AnalysisWizard'
import { useEffect, useState, useSyncExternalStore } from 'react'
import { InfoIcon, PlusIcon } from 'lucide-react'
import { AnalysisSteps } from '../components/AnalysisSteps'
import { Alert, AlertDescription, AlertTitle } from '../components/ui/alert'
import { Badge } from '../components/ui/badge'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from '../components/ui/dialog'
import { formatDate } from '../log-selection/calendar.ts'
import type { ReadingSelection } from '../parsing-profile/types.ts'
import { BaselineModel } from './model.ts'
import { scopeKey, type BaselineAdapter, type ComparisonSelection, type RecipeScope, type BaselineOption } from './types.ts'
import './style.css'

export function BaselineSelectionScreen({ reading, adapter, onBack, onLogs, onCreate, createdBaseline, onNext }: { reading: ReadingSelection; adapter: BaselineAdapter; onBack: () => void; onLogs: () => void; onCreate?: (row: RecipeScope) => void; createdBaseline?: BaselineOption; onNext?: (selection: ComparisonSelection) => void }) {
  const [model] = useState(() => new BaselineModel(adapter, reading))
  const state = useSyncExternalStore(model.subscribe, model.snapshot)
  const [handoff, setHandoff] = useState<ComparisonSelection | null>(null)
  useEffect(() => { void model.load(); return model.dispose }, [model])
  useEffect(() => { setHandoff(null) }, [state.catalog])
  useEffect(() => { if (createdBaseline) model.useCreatedBaseline(createdBaseline) }, [model, createdBaseline])
  const blocked = model.blockedReason()
  const moduleName = reading.logs.moduleId.replace(/^module/, 'Module')
  const selectedCount = Object.values(state.selected).filter(Boolean).length
  function next(skip = false) { const selection = model.selection(skip); if (selection) { setHandoff(selection); onNext?.(selection) } }
  return <main className="selection-main profile-main baseline-main">
    <h1 className="title-1" tabIndex={-1}>새 분석 · 비교 기준</h1>
    <AnalysisSteps current={3} logLabel={`${formatDate(reading.logs.date)} · ${moduleName}`} profileLabel={`${reading.profile.name} v${reading.profile.version}`} onLogs={onLogs} onProfile={onBack} />
    <section aria-labelledby="baseline-heading"><div className="baseline-heading"><h2 id="baseline-heading" className="title-2">3. 비교 기준</h2><Badge variant="outline">선택 사항</Badge></div><p className="body-3">같은 모듈·레시피의 이전 실행과 비교해 수행 시간·파라미터의 작은 변화를 찾아요.</p></section>
    <div className="baseline-explanations">
      <Card className="selection-panel"><h3 className="label-1">정상 기준과 비교하면</h3><p className="caption">명시적인 오류와 단계별 수행 시간·정상 범위 이탈을 함께 확인해요.</p></Card>
      <Card className="selection-panel"><h3 className="label-1">비교하지 않으면</h3><p className="caption">중단·ERROR{reading.alarm.include ? '·알람' : ''} 등 명시적인 오류만 찾아요.{!reading.alarm.include && ' ②에서 Alarm 제외를 선택했어요.'}</p></Card>
    </div>
    <Alert role="note" className="selection-preview"><InfoIcon aria-hidden="true" /><AlertTitle>비교 기준 데이터는 목업이에요</AlertTitle><AlertDescription>레시피·공정 종류·실행 수·정상 기준·학습 수는 합성 예시예요. 실제 로그 조회·학습·저장·분석을 수행하지 않아요.</AlertDescription></Alert>
    <Card role="region" className="selection-panel baseline-panel" aria-labelledby="baseline-table-title">
      <div className="baseline-panel-heading"><h2 id="baseline-table-title" className="title-3">레시피별 정상 기준</h2><span className="caption"><Badge variant="outline">선택</Badge> 이 폴더에서 찾은 레시피·공정 {state.catalog?.recipes.length ?? '—'}개 · 목업</span></div>
      <p className="caption baseline-compatibility">{moduleName} · {reading.profile.name} v{reading.profile.version}와 호환되는 기준만 선택할 수 있어요. 처음에는 모두 비교하지 않기로 시작해요.</p>
      {state.loading && <p role="status">레시피와 정상 기준을 불러오고 있어요…</p>}
      {state.error && <Alert variant="destructive"><AlertTitle>비교 기준 조회 실패</AlertTitle><AlertDescription>{state.error}<Button variant="secondary" onClick={() => void model.load()}>비교 기준 다시 조회</Button></AlertDescription></Alert>}
      {state.catalog && !state.catalog.recipes.length && <p role="status">확인된 레시피가 없어요. 정상 기준 없이 진행할 수 있어요. 실제 API 연동 시 공정 색인 결과를 먼저 확인해야 해요.</p>}
      {state.catalog && state.catalog.recipes.length > 0 && <div className="baseline-table-scroll"><table className="sl-table baseline-table" aria-label="레시피별 목업 정상 기준"><thead><tr><th scope="col">레시피 · 공정</th><th scope="col">이 폴더 실행</th><th scope="col">정상 기준</th><th scope="col">학습 실행</th><th scope="col">기준 관리</th></tr></thead><tbody>
        {state.catalog.recipes.map(row => {
          const key = scopeKey(row); const options = model.options(row); const selected = options.find(item => item.id === state.selected[key])
          return <tr key={key}><th scope="row" className="is-mono">{row.recipe}<span className="baseline-process caption">{row.processType}</span></th><td>{row.executionCount}회 · 목업</td><td>
            <div className="sl-input"><select aria-label={`${row.recipe} ${row.processType} 정상 기준`} value={state.selected[key] || ''} onChange={event => { setHandoff(null); model.choose(key, event.target.value || null) }}><option value="">비교하지 않기</option>{options.map(item => <option key={item.id} value={item.id}>{item.name} v{item.version}</option>)}</select></div>
            {!options.length && <span className="caption baseline-no-option">호환되는 정상 기준 없음</span>}
          </td><td>{selected ? <Dialog><DialogTrigger asChild><Button variant="ghost" size="sm" aria-label={`${row.recipe} ${row.processType} 학습 정보 보기`}>{selected.trainingCount}회 사용 · {selected.excludedCount}회 제외</Button></DialogTrigger><DialogContent className="profile-dialog baseline-dialog"><DialogHeader><DialogTitle>정상 기준 학습 정보 · 목업</DialogTitle><DialogDescription>{selected.name} v{selected.version} · {moduleName} · {row.recipe} · {row.processType}</DialogDescription></DialogHeader><p>학습 {selected.trainingCount}회 · 제외 {selected.excludedCount}회</p><p className="caption">학습 수만 합성 예시로 제공해요. 실제 실행 목록·파일·행 근거는 아직 연결되지 않았어요. 실행 추가·제외와 기준 저장은 정상 기준 만들기 화면에서 별도로 구현해요.</p></DialogContent></Dialog> : '—'}</td><td><Button variant="outline" size="sm" className="baseline-create-button" disabled={!onCreate || Boolean(blocked)} aria-label={`${row.recipe} ${row.processType} 정상 기준 만들기`} onClick={() => onCreate?.(row)} aria-describedby="baseline-create-reason"><PlusIcon aria-hidden="true" />정상 기준 만들기</Button></td></tr>
        })}
      </tbody></table></div>}
      <p id="baseline-create-reason" className="caption">정상 기준 만들기에서 합성 실행과 범위를 선택할 수 있어요. 새 기준은 앱 세션에만 보관하며 실제 DB에는 저장하지 않아요.</p>
      {state.catalog && <section className="baseline-inline-choice" role="region" aria-label="이번 비교 선택"><h3 className="label-2">이번 분석</h3><p className="caption">{formatDate(reading.logs.date)} · {moduleName} · {reading.profile.name} v{reading.profile.version} · {reading.alarm.include ? 'Alarm 포함' : 'Alarm 제외'}</p><ul>{state.catalog.recipes.map(row => <li key={scopeKey(row)}><span className="mono-2">{row.recipe} · {row.processType}</span><span> → {model.options(row).find(item => item.id === state.selected[scopeKey(row)])?.name || '비교 안 함'}</span></li>)}</ul></section>}
      {state.catalog && <p role="status" className="baseline-summary">이번 분석 · {selectedCount}/{state.catalog.recipes.length}개 레시피·공정 범위 비교{selectedCount === 0 ? ' · 명시적인 오류만 확인' : ''}</p>}
    </Card>
    <AnalysisFooter className="selection-footer profile-footer wizard-navigation-footer baseline-footer"><span className="profile-footer-rule" aria-hidden="true"><span /></span><Button variant="secondary" size="lg" aria-label="이전 · 읽는 방법" onClick={onBack}>이전</Button>{blocked && <p id="baseline-next-reason" className="caption" role="status">{blocked}</p>}<div className="wizard-forward-actions"><Button variant="outline" className="baseline-skip-button" size="lg" disabled={Boolean(blocked)} aria-describedby={blocked ? 'baseline-next-reason' : undefined} onClick={() => next(true)}>정상 기준 없이 진행</Button><Button size="lg" aria-label="다음 · 확인" disabled={Boolean(blocked)} aria-describedby={blocked ? 'baseline-next-reason' : undefined} onClick={() => next()}>다음</Button></div></AnalysisFooter>
    {!onNext && handoff && <Card className="selection-panel" role="region" aria-label="확인 단계 전달값"><h2 className="title-3">④로 보낼 선택을 준비했어요 · 목업</h2><p>{handoff.explicitErrorsOnly ? '모든 범위 비교 안 함' : `${handoff.choices.filter(item => item.baseline).length}개 범위 정상 기준 비교`} · {handoff.reading.alarm.include ? 'Alarm 포함' : 'Alarm 제외'}</p><ul>{handoff.choices.map(item => <li key={scopeKey(item)}>{item.recipe} · {item.processType} → {item.baseline ? `${item.baseline.name} v${item.baseline.version}` : '비교 안 함'}</li>)}</ul><p className="caption">④ 확인 화면과 분석 실행은 아직 연결하지 않았어요. 이 전달값은 FE 내부 목업이며 실제 작업 요청이 아니에요.</p><Button variant="secondary" onClick={() => setHandoff(null)}>비교 기준 계속 확인</Button></Card>}
  </main>
}
