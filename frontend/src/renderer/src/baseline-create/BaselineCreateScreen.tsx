import { SherlogSelect } from '../components/ui/select'
import { AnalysisFooter } from '../components/AnalysisWizard'
import { Fragment, useEffect, useState, useSyncExternalStore } from 'react'
import { FolderOpenIcon, InfoIcon, RotateCcwIcon } from 'lucide-react'
import { AnalysisSteps } from '../components/AnalysisSteps'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Badge } from '../components/ui/badge'
import { Alert, AlertTitle, AlertDescription } from '../components/ui/alert'
import { SelectableTableRow } from '../components/ui/selectable-table-row'
import { formatDate } from '../log-selection/calendar.ts'
import { isDesktop, selectFolder } from '../platform'
import { CreationModel } from './model.ts'
import { eligible } from './ranges.ts'
import type { CreatedBaseline, CreationAdapter, CreationScope, RangeInput } from './types.ts'
import './style.css'
import './layout.css'

const number = (value: number | null) => value === null ? '—' : value.toLocaleString('ko-KR', { maximumFractionDigits: 4 })
const range = (values: [number, number] | null) => values ? `${number(values[0])}–${number(values[1])}` : '—'
export function BaselineCreateScreen({ scope, adapter, onCancel, onSaved }: { scope: CreationScope; adapter: CreationAdapter; onCancel: () => void; onSaved: (value: CreatedBaseline) => void }) {
  const [model] = useState(() => new CreationModel(adapter, scope))
  const state = useSyncExternalStore(model.subscribe, model.snapshot)
  const [percent, setPercent] = useState('5')
  const [picking, setPicking] = useState(false)
  const [folder, setFolder] = useState('')
  const [folderNotice, setFolderNotice] = useState('')
  useEffect(() => { void model.load(); return model.dispose }, [model])
  const locked = state.loading || state.saving || picking
  const blocked = picking ? '폴더 선택이 끝날 때까지 기다려 주세요.' : model.blockedReason()
  const preview = model.preview()
  async function browse() {
    if (locked) return
    setPicking(true); setFolderNotice('')
    try { const result = await selectFolder()
      if (result.status === 'selected') { setFolder(result.path); setFolderNotice('경로만 선택했어요. 파일 조회·권한 검사·학습 실행 추가는 수행하지 않았어요.') }
      else setFolderNotice(result.status === 'cancelled' ? '선택을 취소했어요. 기존 경로를 유지해요.' : result.message)
    } catch { setFolderNotice('폴더 선택을 완료하지 못했어요. 다시 선택해 주세요.') }
    finally { setPicking(false) }
  }
  async function save() { if (picking) return; const value = await model.save(); if (value) onSaved(value) }
  return <main className="selection-main profile-main creation-main">
    <AnalysisSteps current={3} logLabel={`${formatDate(scope.reading.logs.date)} · ${scope.reading.logs.moduleId.replace(/^module/, 'Module')}`} profileLabel={`${scope.reading.profile.name} v${scope.reading.profile.version}`} />
    <h1 className="title-1" tabIndex={-1}>정상 기준 만들기</h1>
    <p className="creation-intro caption">정상으로 고른 합성 실행으로 수행 시간·파라미터의 범위를 계산해요.</p>
    <Alert role="note" className="selection-preview"><InfoIcon aria-hidden="true" /><AlertTitle>합성 실행으로 만드는 세션 예시예요</AlertTitle><AlertDescription>실행 목록·값은 목업이에요. 고른 합성 값으로 화면에서 범위를 계산하며 실제 로그 읽기·학습·DB 저장은 하지 않아요. 저장한 기준은 앱 종료·새로고침 시 사라져요.</AlertDescription></Alert>
    <Card className="creation-panel creation-overview"><div><span className="caption">레시피 · 공정 · 모듈</span><strong>{scope.recipe} · {scope.processType} · {scope.reading.logs.moduleId.replace(/^module/, 'Module')}</strong></div><div className="sl-field"><label htmlFor="creation-name">기준 이름</label><div className="sl-input"><input id="creation-name" value={state.draft.name} maxLength={60} disabled={locked} onChange={event => model.setName(event.target.value)} /></div></div><div><span className="caption">선택 날짜 로그 경로 · 학습 실행은 합성</span><span className="creation-path mono-2">{scope.reading.logs.resolvedPath}</span><Button variant="ghost" size="sm" disabled={locked} onClick={() => void browse()}><FolderOpenIcon aria-hidden="true" />{picking ? '폴더 선택 중…' : folder || scope.reading.logs.resolvedPath ? '폴더 변경' : '폴더 선택'}</Button></div>{folder && <p className="caption creation-folder">{isDesktop ? '실제 선택 · 파일 조회 전' : '브라우저 목업 경로'}: {folder}</p>}{folderNotice && <p role="status" className="caption creation-folder">{folderNotice}</p>}</Card>
    {state.loading && <p role="status">합성 학습 실행을 불러오고 있어요…</p>}
    {state.error && <Alert variant="destructive"><AlertTitle>정상 기준 요청 실패</AlertTitle><AlertDescription>{state.error}<Button variant="secondary" onClick={() => state.data ? model.clearSaveError() : void model.load()}>{state.data ? '저장 다시 확인' : '학습 실행 다시 조회'}</Button></AlertDescription></Alert>}
    {state.data && <>
      <div className="creation-selection">
        <Card role="region" aria-labelledby="creation-runs-title" className="creation-panel creation-runs"><div className="creation-panel-heading"><div><h2 id="creation-runs-title" className="title-3">학습에 쓸 실행</h2><p className="caption">{state.data.runs.length}회 중 {state.draft.runIds.length}회 선택 · 완료는 정상 품질 보증이 아니에요</p></div><Button variant="ghost" size="sm" disabled={locked} onClick={() => model.resetRuns()}>자동 선택으로 되돌리기</Button></div>
          {!state.data.runs.length && <p>학습할 합성 실행이 없어요. 저장할 수 없어요.</p>}
          <div className="creation-table-scroll"><table className="sl-table creation-run-table" aria-label="합성 학습 실행"><thead><tr><th scope="col">선택</th><th scope="col">실행 ID</th><th scope="col">시작</th><th scope="col">소요</th><th scope="col">결과</th><th scope="col">확인할 점</th></tr></thead><tbody>{state.data.runs.map(run => { const selectable = eligible(run, scope); const selected = state.draft.runIds.includes(run.id); const disabled = locked || !selectable; return <SelectableTableRow key={run.id} aria-selected={selected} disabled={disabled} onSelect={() => model.chooseRun(run.id, !selected)}><td><input type="checkbox" aria-label={`${run.id} 학습에 포함`} checked={selected} disabled={disabled} onChange={event => model.chooseRun(run.id, event.target.checked)} /></td><th scope="row" className="is-mono">{run.id}</th><td className="is-mono">{run.start}</td><td>{number(run.duration)}s</td><td><Badge variant="outline" className={selectable ? '' : 'selection-denied'}>{run.status === 'completed' ? '완료' : run.status.toUpperCase()}</Badge></td><td>{!selectable ? <span className="caption">범위 불일치 또는 비정상 종료 · 제외</span> : '—'}</td></SelectableTableRow> })}</tbody></table></div>
        </Card>
        <Card role="region" aria-labelledby="creation-items-title" className="creation-panel creation-items"><h2 id="creation-items-title" className="title-3">기준에 넣을 항목</h2><label className="sl-check creation-item-row is-disabled"><input type="checkbox" disabled />실행 순서 · 후속 연동</label><p className="caption">현재 계약 범위인 수행 시간과 파라미터를 골라요.</p>{state.data.items.map((item, index) => { const selected = Boolean(state.draft.ranges[item.id]); return <Fragment key={item.id}>{(index === 0 || state.data!.items[index - 1].category !== item.category) && <p className="creation-item-group caption">{item.category === 'duration' ? '단계별 수행 시간' : '파라미터 · 로그에서 찾은 값'}</p>}<label className={`sl-check creation-item-row ${selected ? 'is-selected' : ''} ${locked ? 'is-disabled' : ''}`.trim()} key={item.id}><input type="checkbox" checked={selected} disabled={locked} onChange={event => model.chooseItem(item.id, event.target.checked)} />{item.label} <span className="caption">{item.unit}</span></label></Fragment> })}</Card>
      </div>
      <Card role="region" aria-labelledby="creation-preview-title" className="creation-panel creation-preview"><div className="creation-panel-heading creation-preview-heading"><div><h2 id="creation-preview-title" className="title-3">미리 보기 · 정상 범위 조정</h2><p className="caption">선택한 합성 실행 {state.draft.runIds.length}회로 계산해요. 3σ는 모집단 표준편차 기준이에요.</p></div><div className="creation-preview-tools"><Button variant="outline" size="sm" disabled={locked} onClick={() => model.allAuto()}><RotateCcwIcon aria-hidden="true" />모두 자동</Button><div className="creation-bulk"><label htmlFor="creation-percent">전체 항목 ±</label><div className="creation-percent-input"><input id="creation-percent" aria-label="모든 항목 ±%" className="creation-number" type="number" value={percent} min="0" max="50" step="any" disabled={locked} onChange={event => setPercent(event.target.value)} /><span aria-hidden="true">%</span></div><Button size="sm" disabled={locked} onClick={() => model.allPercent(percent)}>적용</Button></div></div>{state.bulkError && <p className="creation-bulk-error" role="alert">{state.bulkError}</p>}</div>
        {!preview.length && <p>기준에 넣을 항목을 선택해 주세요.</p>}
        <div className="creation-table-scroll"><table className="sl-table creation-range-table" aria-label="합성 정상 범위 미리보기"><thead><tr><th scope="col">항목 · 유효값</th><th scope="col">평균</th><th scope="col">자동 범위</th><th scope="col">조정 방식</th><th scope="col">값</th><th scope="col">적용할 정상 범위</th></tr></thead><tbody>{preview.map(row => { const input = state.draft.ranges[row.item.id]; return <tr key={row.item.id}><th scope="row">{row.item.label}<span className="caption">{row.count}/{state.draft.runIds.length}회 · {row.item.unit}</span></th><td>{number(row.mean)}</td><td><SherlogSelect aria-label={`${row.item.label} 자동 계산`} disabled={locked} value={input.automatic} onChange={event => model.setRange(row.item.id, { automatic: event.target.value as RangeInput['automatic'] })}><option value="minmax">최소–최대</option><option value="sigma">평균 ± 3σ</option></SherlogSelect></td><td><SherlogSelect aria-label={`${row.item.label} 범위 방식`} disabled={locked} value={input.mode} onChange={event => model.setRange(row.item.id, { mode: event.target.value as RangeInput['mode'] })}><option value="auto">자동</option><option value="percent">±%</option><option value="manual">직접</option></SherlogSelect></td><td>{input.mode === 'auto' && <span className="caption">—</span>}{input.mode === 'percent' && <input className="creation-number" type="number" step="any" aria-label={`${row.item.label} 비율`} value={input.percent} disabled={locked} onChange={event => model.setRange(row.item.id, { percent: event.target.value })} />}{input.mode === 'manual' && <div className="creation-manual"><input className="creation-number" type="number" step="any" aria-label={`${row.item.label} 하한`} value={input.lower} disabled={locked} onChange={event => model.setRange(row.item.id, { lower: event.target.value })} /><input className="creation-number" type="number" step="any" aria-label={`${row.item.label} 상한`} value={input.upper} disabled={locked} onChange={event => model.setRange(row.item.id, { upper: event.target.value })} /></div>}</td><td><strong>{range(row.applied)} {row.item.unit}</strong>{row.adjusted && <><Badge variant="outline" className="creation-adjusted-badge">조정됨</Badge><span className="caption creation-auto-reference">자동 계산값 {range(row.automatic)} {row.item.unit}</span></>}{row.error && <p role="alert" className="creation-range-error">{row.error.split('. ').map((sentence, index, sentences) => <Fragment key={`${row.item.id}-error-${index}`}>{sentence}{index < sentences.length - 1 ? '.' : ''}{index < sentences.length - 1 && <br />}</Fragment>)}</p>}</td></tr> })}</tbody></table></div>
      </Card>
    </>}
    <AnalysisFooter className="selection-footer creation-footer">{blocked && <p id="creation-save-reason" className="caption" role="status">{blocked}</p>}<Button variant="secondary" disabled={state.saving || picking} onClick={onCancel}>취소</Button><Button disabled={Boolean(blocked)} aria-describedby={blocked ? 'creation-save-reason' : undefined} onClick={() => void save()}>{state.saving ? '저장 중…' : '저장'}</Button></AnalysisFooter>
  </main>
}
