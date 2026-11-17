import { ModulePathsDialog } from '../analysis-settings/ModulePathsDialog'
import type { SettingsSnapshot } from '../analysis-settings/types.ts'
import { AnalysisFooter } from '../components/AnalysisWizard'
import { AnalysisSteps } from '../components/AnalysisSteps'
import { BellPlusIcon, BellRingIcon, CalendarDaysIcon, RefreshCwIcon, FolderOpenIcon } from 'lucide-react'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Badge } from '../components/ui/badge'
import { Alert, AlertTitle, AlertDescription } from '../components/ui/alert'
import { SearchablePicker } from './SearchablePicker'
import { useEffect, useState, useSyncExternalStore } from 'react'
import { isDesktop, selectFolder } from '../platform'
import { calendarFocusDate, formatDate, formatDateLong, monthCells } from './calendar.ts'
import { SelectionModel } from './model.ts'
import type { LogSelection, LogSelectionAdapter, LogSelectionDraft } from './types.ts'
import { ErrorNotice } from '../components/ErrorNotice'
import './layout.css'

export function LogSelectionScreen({ adapter, initialDraft, onDraftChange, onNext, onCancel, onSettingsSaved }: { adapter: LogSelectionAdapter; initialDraft?: LogSelectionDraft | null; onDraftChange?: (draft: LogSelectionDraft) => void; onNext?: (value: LogSelection) => void; onCancel?: () => void; onSettingsSaved?: (saved: SettingsSnapshot) => void }) {
  const [model] = useState(() => new SelectionModel(adapter, initialDraft))
  const state = useSyncExternalStore(model.subscribe, model.snapshot)
  const real = model.source === 'backend'
  const [pathsOpen, setPathsOpen] = useState(false)
  const [equipmentId,setEquipmentId]=useState('')
  const [picking, setPicking] = useState(false)
  const [notice, setNotice] = useState('')
  const [pickerError, setPickerError] = useState('')
  const [handoff, setHandoff] = useState<LogSelection | null>(null)
  const [focusedDate, setFocusedDate] = useState('')
  useEffect(() => { void model.loadRegistered(); return model.dispose }, [model])
  useEffect(() => { onDraftChange?.(model.draft()) }, [model, state, onDraftChange])
  useEffect(() => { setHandoff(null) }, [state.date, state.moduleId, state.month, state.summary])
  const blocked = picking ? '폴더 선택 중' : model.blockedReason()
  const [year, month] = state.month.split('-')
  const module = state.modules.find(item => item.id === state.moduleId)
  const equipmentKey=(item:typeof state.modules[number])=>JSON.stringify(item.equipmentId??null)
  const equipments=[...new Map(state.modules.map(item=>[equipmentKey(item),{value:equipmentKey(item),label:item.equipmentId||(real?'설비 미지정':'데모 설비')}])).values()]
  const equipment=module?equipmentKey(module):equipments.some(item=>item.value===equipmentId)?equipmentId:equipments.length===1?equipments[0].value:''
  const visibleModules=state.modules.filter(item=>equipmentKey(item)===equipment)
  const accessLabel=(access:typeof state.modules[number]['access'])=>({available:'접근 가능',denied:'권한 없음',missing:'경로 없음',error:'확인 실패',unknown:'미확인',busy:'경로 조회 바쁨'}[access])
  function chooseEquipment(value:string){setEquipmentId(value);model.clearModule();setFocusedDate('');const rows=state.modules.filter(item=>equipmentKey(item)===value);if(rows.length===1&&rows[0].access==='available')void model.chooseModule(rows[0].id)}
  const cells = monthCells(state.month)
  const calendarCells = [...cells, ...Array(Math.max(0, 42 - cells.length)).fill(null)]
  const availableDates = calendarCells.filter((date): date is string => Boolean(date && !state.calendarLoading && state.days.some(day => day.date === date && day.hasLogs)))
  const tabDate = [focusedDate, state.date, ...availableDates].find(date => date && availableDates.includes(date))
  async function register() {
    if (picking || state.registering) return
    setPicking(true); setPickerError(''); setNotice('')
    try {
      const selected = await selectFolder()
      if (selected.status === 'selected') await model.registerPath(selected.path, isDesktop ? 'electron' : 'browser-mock')
      else if (selected.status === 'cancelled') setNotice('폴더 선택 취소')
      else setPickerError(selected.message)
    } catch { setPickerError('폴더 선택 실패') }
    finally { setPicking(false) }
  }
  function next() {
    if (blocked) return
    const selected = model.selection()
    if (selected) { setHandoff(selected); onNext?.(selected) }
  }
  return <main className="selection-main log-selection-main">
    <h1 className="title-1" tabIndex={-1}>로그 선택</h1>
    <AnalysisSteps current={1} logLabel={state.date ? `${formatDate(state.date)} · ${module?.name}` : undefined} />
    {real && !state.modules.length && !state.registering && !state.registrationError && <Card className="selection-panel selection-registration"><h2 className="title-3">등록된 모듈 없음</h2></Card>}
    {!real && !state.modules.length && <Card role="region" className="selection-panel selection-registration" aria-labelledby="register-title">
      <div><h2 id="register-title" className="title-3">로그 폴더 등록</h2></div>
      <Button variant="secondary" size="lg" disabled={picking || state.registering} onClick={register}>{picking || state.registering ? '폴더 선택 중…' : isDesktop ? '로그 폴더 등록' : '목업 폴더 등록'}</Button>
    </Card>}
    {!real && state.selectedPath && <div className="selection-path mono-2"><strong>{state.pathSource === 'electron' ? '실제 선택 경로' : '목업 선택 경로'}</strong><span>{state.selectedPath}</span></div>}
    {notice && <p className="selection-notice caption" role="status">{notice}</p>}
    {(pickerError || state.registrationError) && <Alert variant="destructive" className="selection-error"><AlertTitle>{real?'설정·접근 상태 조회 실패':'폴더 등록 실패'}</AlertTitle><AlertDescription>{pickerError || state.registrationError}</AlertDescription></Alert>}
    <Card role="region" className="selection-panel log-module-panel" aria-labelledby="module-title">
      <div className="log-panel-heading log-module-heading"><div className="log-module-title"><h2 id="module-title" className="title-3">분석할 모듈</h2></div>
        {real && <div className="catalog-toolbar" role="group" aria-label="모듈 목록 관리"><Button variant="outline" size="sm" className="catalog-refresh" disabled={state.registering} onClick={()=>void model.loadRegistered()}><RefreshCwIcon aria-hidden="true" />{state.registering?'새로고침 중…':'목록 새로고침'}</Button><Button variant="outline" size="sm" className="catalog-manage" disabled={!window.sherlog?.backend || state.registering} onClick={() => setPathsOpen(true)}><FolderOpenIcon aria-hidden="true" />모듈·경로 관리</Button></div>}
      </div>
      {real && state.registering && <p role="status" className="catalog-loading caption">접근 상태 확인 중</p>}
      <div className="log-module-body log-module-pickers">
       <label><span className="label-2">설비</span><SearchablePicker label="설비" value={equipment} options={equipments} disabled={state.registering||!equipments.length} onChange={chooseEquipment}/></label>
       <label><span className="label-2">모듈</span><SearchablePicker label="모듈" value={state.moduleId} options={visibleModules.map(item=>({value:item.id,label:item.pm??item.name,detail:item.access==='available'?undefined:accessLabel(item.access),disabled:item.access!=='available'}))} disabled={state.registering||!equipment||!visibleModules.length} onChange={value=>{setFocusedDate('');void model.chooseModule(value)}}/></label>
       <div className="log-selected-access">{module&&<><Badge variant="outline" className={module.access==='available'?'selection-available':'selection-denied'}>{real?accessLabel(module.access):'목업 · '+accessLabel(module.access)}</Badge>{real&&<Badge variant="outline" className={`log-alarm-status ${module.alarmRegistered?'is-registered':'is-missing'}`}>{module.alarmRegistered?<BellRingIcon aria-hidden="true"/>:<BellPlusIcon aria-hidden="true"/>}알람 {module.alarmRegistered?'등록됨':'미등록'}</Badge>}</>}</div>
      </div>
    </Card>
    <Card role="region" className="selection-panel selection-date-panel" aria-labelledby="date-title">
      <div className="log-panel-heading"><div><h2 id="date-title" className="title-3">날짜</h2></div>{!real && <Badge variant="outline">목업 데이터</Badge>}</div>
      <div className="selection-date-layout">
        <div className="selection-calendar" aria-busy={state.calendarLoading}>
          <div className="selection-calendar-heading"><div className="log-month-navigation">
            <Button variant="ghost" size="icon-sm" aria-label="이전 달" disabled={state.registering} onClick={() => void model.changeMonth(-1)}>‹</Button>
            <h3 className="label-1" aria-live="polite">{year}년 {Number(month)}월</h3>
            <Button variant="ghost" size="icon-sm" aria-label="다음 달" disabled={state.registering} onClick={() => void model.changeMonth(1)}>›</Button>
          </div><span className="caption">고른 날짜 <strong>{state.date ? formatDate(state.date) : '없음'}</strong></span></div>
          <div className="selection-calendar-grid" role="group" aria-label={`${year}년 ${Number(month)}월 날짜`} onKeyDown={event => {
            const target = event.target as HTMLElement, date = target.dataset.date
            if (!date || !['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End'].includes(event.key)) return
            event.preventDefault()
            const next = calendarFocusDate(availableDates, date, event.key)
            setFocusedDate(next)
            event.currentTarget.querySelector<HTMLButtonElement>(`[data-date="${next}"]`)?.focus()
          }}>
            {['일', '월', '화', '수', '목', '금', '토'].map((day, index) => <span className={`caption selection-weekday${index === 0 ? ' is-sunday' : index === 6 ? ' is-saturday' : ''}`} key={day}>{day}</span>)}
            {calendarCells.map((date, index) => {
              if (!date) return <span className="selection-day-placeholder" key={`empty-${index}`} aria-hidden="true" />
              const day = state.days.find(item => item.date === date)
              const hasLogs = Boolean(day?.hasLogs) && !state.calendarLoading
              const weekday = new Date(Number(date.slice(0, 4)), Number(date.slice(4, 6)) - 1, Number(date.slice(6))).getDay()
              const selected=date===state.date
              return <button key={date} data-date={date} tabIndex={hasLogs && date === tabDate ? 0 : -1} onFocus={() => setFocusedDate(date)} className={`selection-day${hasLogs ? ' has-logs' : ''}${day?.analyzed ? ' is-analyzed' : ''}${weekday === 0 ? ' is-sunday' : weekday === 6 ? ' is-saturday' : ''}`} disabled={!hasLogs} aria-label={`${formatDate(date)}${hasLogs ? (real?' 날짜 폴더 있음':' 로그 있음') : (real?' 날짜 폴더 없음':' 로그 없음')}${day?.analyzed ? ' · 분석한 날짜' : ''}`} aria-pressed={selected} onClick={() => void model.chooseDate(date)}>
                <span className="selection-day-number">{Number(date.slice(6))}</span>{hasLogs && <span className="selection-day-status" aria-hidden="true">{selected ? '✓ 선택' : day?.analyzed ? '분석함' : '로그'}</span>}
              </button>
            })}
          </div>
          <div className="selection-calendar-legend caption"><span><i className="calendar-legend-swatch is-log" aria-hidden="true" />{real?'날짜 폴더 있음':'로그 있음'}</span><span><i className="calendar-legend-swatch is-analyzed" aria-hidden="true" />분석함</span><span><i className="calendar-legend-swatch is-empty" aria-hidden="true" />로그 없음</span></div>
        </div>
        <section className="selection-log-preview" role="region" aria-labelledby="summary-title" aria-busy={state.summaryLoading}>
          <div className="selection-log-preview-heading"><div><h3 id="summary-title" className="title-3">찾은 로그</h3></div>{module && <Badge variant="outline">{module.name}</Badge>}</div>
          <div className="selection-log-preview-body">
            {!state.date ? <div className="selection-log-empty"><CalendarDaysIcon aria-hidden="true" /><strong>로그가 있는 날짜 선택</strong></div>
              : state.summaryLoading ? <p role="status">파일 수 조회 중…</p>
              : state.summaryError ? <div role="alert"><ErrorNotice announce={false} text={state.summaryError}/><Button variant="secondary" size="sm" onClick={() => void model.loadSummary()}>다시 조회</Button></div>
              : state.summary && <><ul className="selection-date-counts" aria-label="파일 수"><li className={state.summary.file_count ? undefined : 'is-empty'}><span className="selection-date-name">{formatDateLong(state.date)}</span><strong>파일 {state.summary.file_count}개</strong></li></ul><p className="selection-log-path mono-2">{module?.pathTemplate.replaceAll('{날짜}', state.date)}</p></>}
            {(state.dateNotice || state.calendarLoading || state.calendarError || (state.moduleId && !state.days.length)) && <div className="selection-date-help">
              {state.dateNotice && <p className="caption" role="status">{state.dateNotice}</p>}
              {state.calendarLoading && <p role="status">날짜 목록 조회 중…</p>}
              {state.moduleId && !state.calendarLoading && !state.calendarError && !state.days.length && <p role="status">{real?'이 달에 날짜 폴더 없음':'이 달에 목업 로그 없음'}</p>}
              {state.calendarError && <div role="alert"><ErrorNotice announce={false} text={state.calendarError}/><Button variant="secondary" size="sm" onClick={() => void model.loadMonth()}>날짜 다시 조회</Button></div>}
            </div>}
          </div>
        </section>
      </div>
    </Card>
    <AnalysisFooter className="selection-footer wizard-navigation-footer">{onCancel && <Button variant="ghost" onClick={onCancel}>취소</Button>}{blocked && <p id="next-reason" className="caption" role="status">{blocked}</p>}<Button size="lg" aria-label="다음 · 파싱 기준" disabled={Boolean(blocked)} aria-describedby={blocked ? 'next-reason' : undefined} onClick={next}>다음</Button></AnalysisFooter>
    {!onNext && handoff && <Card role="region" className="selection-panel selection-handoff" aria-label="다음 단계 전달값"><p role="status"><strong>선택 준비됨</strong></p>
      <p>{formatDate(handoff.date)} · {module?.name} · 파일 {handoff.summary.file_count}개</p><p className="mono-2">{handoff.resolvedPath}</p><Button variant="secondary" size="sm" onClick={() => setHandoff(null)}>선택 계속하기</Button>
    </Card>}
    {pathsOpen && window.sherlog?.backend && <ModulePathsDialog api={window.sherlog.backend} onClose={() => setPathsOpen(false)} onSaved={saved => { onSettingsSaved?.(saved); setNotice('설정 저장됨'); void model.loadRegistered() }} />}
  </main>
}
