import { ModulePathsDialog } from '../analysis-settings/ModulePathsDialog'
import type { SettingsSnapshot } from '../analysis-settings/types.ts'
import { AnalysisFooter } from '../components/AnalysisWizard'
import { CatalogFiles } from './CatalogFiles'
import { AnalysisSteps } from '../components/AnalysisSteps'
import { CalendarDaysIcon, InfoIcon, RefreshCwIcon, FolderOpenIcon } from 'lucide-react'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Badge } from '../components/ui/badge'
import { Alert, AlertTitle, AlertDescription } from '../components/ui/alert'
import { RadioGroup, RadioGroupItem } from '../components/ui/radio-group'
import { useEffect, useState, useSyncExternalStore } from 'react'
import { isDesktop, selectFolder } from '../platform'
import { calendarCoordinate, calendarFocusDate, formatDate, formatDateLong, monthCells } from './calendar.ts'
import { SelectionModel } from './model.ts'
import type { LogSelection, LogSelectionAdapter, LogSelectionDraft } from './types.ts'
import './layout.css'

export function LogSelectionScreen({ adapter, initialDraft, onDraftChange, onNext, onCancel, onSettingsSaved }: { adapter: LogSelectionAdapter; initialDraft?: LogSelectionDraft | null; onDraftChange?: (draft: LogSelectionDraft) => void; onNext?: (value: LogSelection) => void; onCancel?: () => void; onSettingsSaved?: (saved: SettingsSnapshot) => void }) {
  const [model] = useState(() => new SelectionModel(adapter, initialDraft))
  const state = useSyncExternalStore(model.subscribe, model.snapshot)
  const real = model.source === 'backend'
  const [pathsOpen, setPathsOpen] = useState(false)
  const [picking, setPicking] = useState(false)
  const [notice, setNotice] = useState('')
  const [pickerError, setPickerError] = useState('')
  const [handoff, setHandoff] = useState<LogSelection | null>(null)
  const [focusedDate, setFocusedDate] = useState('')
  useEffect(() => { void model.loadRegistered(); return model.dispose }, [model])
  useEffect(() => { onDraftChange?.(model.draft()) }, [model, state, onDraftChange])
  useEffect(() => { setHandoff(null) }, [state.date, state.moduleId, state.month, state.summary])
  const blocked = picking ? '폴더 선택이 끝날 때까지 기다려 주세요.' : model.blockedReason()
  const [year, month] = state.month.split('-')
  const module = state.modules.find(item => item.id === state.moduleId)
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
      else if (selected.status === 'cancelled') setNotice('폴더 선택을 취소했어요. 기존 선택은 유지돼요.')
      else setPickerError(selected.message)
    } catch { setPickerError('폴더 선택 요청을 처리하지 못했어요. 다시 선택해 주세요.') }
    finally { setPicking(false) }
  }
  function next() {
    if (blocked) return
    const selected = model.selection()
    if (selected) { setHandoff(selected); onNext?.(selected) }
  }
  return <main className="selection-main log-selection-main">
    <h1 className="title-1" tabIndex={-1}>로그 선택</h1>
    <p className="caption">분석할 모듈을 먼저 고르고, 해당 모듈에 로그가 있는 날짜를 선택해 주세요.</p>
    <AnalysisSteps current={1} logLabel={state.date ? `${formatDate(state.date)} · ${module?.name}` : undefined} />
    {!real && <Alert className="selection-preview" role="note">
      <InfoIcon aria-hidden="true" />
      <AlertTitle>로그 조회 데이터는 목업이에요</AlertTitle>
      <AlertDescription>
      <p>{isDesktop?'폴더 선택창과 선택한 경로만 실제예요. 파일 수·접근 상태·분석 이력·Recipe는 예시이며 실제 파일을 읽거나 권한을 검사하지 않아요.':'브라우저 미리보기 · 폴더 선택도 고정 목업 경로를 사용해요. 파일 수·접근 상태·분석 이력·Recipe는 예시이며 실제 파일을 읽거나 권한을 검사하지 않아요.'}</p>
      </AlertDescription>
    </Alert>}
    {real && !state.modules.length && !state.registering && !state.registrationError && <Card className="selection-panel selection-registration"><h2 className="title-3">등록된 모듈이 없어요</h2><p>분석 설정에서 모듈·로그 경로·데이터 출처를 저장한 뒤 새 분석을 시작해 주세요.</p></Card>}
    {!real && !state.modules.length && <Card role="region" className="selection-panel selection-registration" aria-labelledby="register-title">
      <div><h2 id="register-title" className="title-3">처음 사용할 로그 폴더를 등록해 주세요</h2><p className="body-3">YYYYMMDD 날짜 폴더가 포함된 경로를 선택해요. 이번 등록은 세션 동안만 유지돼요.</p></div>
      <Button variant="secondary" size="lg" disabled={picking || state.registering} onClick={register}>{picking || state.registering ? '폴더 선택 중…' : isDesktop ? '로그 폴더 등록' : '목업 폴더 등록'}</Button>
    </Card>}
    {!real && state.selectedPath && <div className="selection-path mono-2"><strong>{state.pathSource === 'electron' ? '실제 선택 경로' : '목업 선택 경로'}</strong><span>{state.selectedPath}</span><span className="caption">파일 접근 확인 전 · 목업 등록</span></div>}
    <p className="selection-notice caption" role="status">{notice}</p>
    {(pickerError || state.registrationError) && <Alert variant="destructive" className="selection-error"><AlertTitle>{real?'설정·접근 상태 조회 실패':'폴더를 등록하지 못했어요'}</AlertTitle><AlertDescription>{pickerError || state.registrationError}</AlertDescription></Alert>}
    <Card role="region" className="selection-panel" aria-labelledby="module-title">
      <div className="log-panel-heading log-module-heading"><div className="log-module-title"><h2 id="module-title" className="title-3">분석할 모듈</h2><span className="caption">모듈을 고르면 로그가 있는 날짜를 확인할 수 있어요.</span></div>
        {real && <div className="catalog-toolbar" role="group" aria-label="모듈 목록 관리"><Button variant="outline" size="sm" className="catalog-refresh" disabled={state.registering} onClick={()=>void model.loadRegistered()}><RefreshCwIcon aria-hidden="true" />{state.registering?'새로고침 중…':'목록 새로고침'}</Button><Button variant="outline" size="sm" className="catalog-manage" disabled={!window.sherlog?.backend || state.registering} onClick={() => setPathsOpen(true)}><FolderOpenIcon aria-hidden="true" />모듈·경로 관리</Button></div>}
      </div>
      {real && state.registering && <p role="status" className="catalog-loading caption">저장된 모듈과 경로의 접근 상태를 확인하고 있어요.</p>}
      <div className="log-module-body">
      {!state.modules.length ? <p className="body-3">{real?'등록된 모듈이 없거나 조회 중이에요.':'폴더 등록 후 모듈 예시가 표시돼요.'}</p> : <RadioGroup className="selection-modules" aria-label="분석할 모듈 하나 선택" orientation="vertical" value={state.moduleId} onValueChange={value => void model.chooseModule(value)}>
        {state.modules.map(item => <label key={item.id} htmlFor={`module-${item.id}`} className={`selection-module${item.id === state.moduleId ? ' is-selected' : ''}${item.access !== 'available' ? ' is-denied' : ''}`}>
          <RadioGroupItem id={`module-${item.id}`} value={item.id} aria-label={item.name} disabled={item.access !== 'available'} />
          <strong className="label-2">{item.name}</strong>
          <span className="mono-2 selection-module-path">{item.pathTemplate.replaceAll('{날짜}', state.date || '{날짜}')}</span>
          <Badge variant="outline" className={item.access !== 'available' ? 'selection-denied' : 'selection-available'}>{real?({available:'접근 가능',denied:'권한 없음',missing:'경로 없음',error:'확인 실패',unknown:'미확인'}[item.access]):item.access !== 'available' ? '목업 · 권한 없음' : `목업 · ${item.location === 'local' ? '이 PC' : '연결됨'}`}</Badge>
          {item.access !== 'available' && <span className="log-module-warning caption">{real?'기준 경로와 권한을 확인한 뒤 새로 조회해 주세요.':'공유 폴더 권한을 확인해 주세요 · 목업 예시'}</span>}
        </label>)}
      </RadioGroup>}
      </div>
    </Card>
    <Card role="region" className="selection-panel selection-date-panel" aria-labelledby="date-title">
      <div className="log-panel-heading"><div><h2 id="date-title" className="title-3">날짜</h2><span className="caption">{real?'최대 10개 날짜를 선택할 수 있어요. 다시 누르면 선택이 해제돼요.':'왼쪽에서 날짜를 고르면 해당 날짜의 로그가 오른쪽에 표시돼요.'}</span></div>{!real && <Badge variant="outline">목업 데이터</Badge>}</div>
      {real&&<div className="selection-batch-dates" role="group" aria-label="분석할 날짜"><strong className="label-2">선택한 날짜 {state.dates.length}/10</strong><div>{state.dates.map(date=><Button key={date} variant="outline" size="sm" disabled={state.calendarLoading} aria-label={`${formatDate(date)} 선택 해제`} onClick={()=>void model.removeDate(date)}>{formatDate(date)} <span aria-hidden="true">×</span></Button>)}</div>{state.dates.length>1&&<p className="caption">파일 목록과 프로파일 표본 검사는 {formatDate(state.date)} 기준이에요. 같은 설정으로 날짜별 작업을 접수하고 각 날짜의 로그는 실행 시 읽어요.</p>}</div>}
      <div className="selection-date-layout">
        <div className="selection-calendar" aria-busy={state.calendarLoading}>
          <div className="selection-calendar-heading"><div className="log-month-navigation">
            <Button variant="ghost" size="icon-sm" aria-label="이전 달" disabled={state.registering} onClick={() => void model.changeMonth(-1)}>‹</Button>
            <h3 className="label-1" aria-live="polite">{year}년 {Number(month)}월</h3>
            <Button variant="ghost" size="icon-sm" aria-label="다음 달" disabled={state.registering} onClick={() => void model.changeMonth(1)}>›</Button>
          </div><span className="caption">{real?'미리보기':'고른 날짜'} <strong>{state.date ? formatDate(state.date) : '없음'}</strong></span></div>
          <p id="calendar-keys" className="visually-hidden">방향키로 로그가 있는 날짜를 탐색하고 Enter 또는 Space로 선택해요. 위아래는 같은 요일, Home과 End는 주의 처음과 마지막 날짜예요. 월은 이전 달과 다음 달 버튼으로 바꿔요.</p>
          <div className="selection-calendar-grid" role="group" aria-label={`${year}년 ${Number(month)}월 날짜`} aria-describedby="calendar-keys" onKeyDown={event => {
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
              const selected=real?state.dates.includes(date):date===state.date
              return <button key={date} data-date={date} tabIndex={hasLogs && date === tabDate ? 0 : -1} onFocus={() => setFocusedDate(date)} className={`selection-day${hasLogs ? ' has-logs' : ''}${day?.analyzed ? ' is-analyzed' : ''}${weekday === 0 ? ' is-sunday' : weekday === 6 ? ' is-saturday' : ''}`} disabled={!hasLogs} aria-label={`${formatDate(date)}${hasLogs ? (real?' 날짜 폴더 있음':' 로그 있음') : (real?' 날짜 폴더 없음':' 로그 없음')}${day?.analyzed ? ' · 분석한 날짜' : ''}`} aria-pressed={selected} onClick={() => void model.chooseDate(date)}>
                <span className="selection-day-number">{Number(date.slice(6))}</span>{hasLogs && <span className="selection-day-status" aria-hidden="true">{selected ? '✓ 선택' : day?.analyzed ? '분석함' : '로그'}</span>}
              </button>
            })}
          </div>
          <div className="selection-calendar-legend caption"><span><i className="calendar-legend-swatch is-log" aria-hidden="true" />{real?'날짜 폴더 있음':'로그 있음'}</span><span><i className="calendar-legend-swatch is-analyzed" aria-hidden="true" />분석함</span><span><i className="calendar-legend-swatch is-empty" aria-hidden="true" />로그 없음</span></div>
        </div>
        <section className="selection-log-preview" role="region" aria-labelledby="summary-title" aria-busy={state.summaryLoading}>
          <div className="selection-log-preview-heading"><div><span className="caption">선택 날짜의 조회 결과</span><h3 id="summary-title" className="title-3">찾은 로그</h3></div>{module && <Badge variant="outline">{module.name}</Badge>}</div>
          <div className="selection-log-preview-body">
            {state.date ? <div className="selection-picked-date"><CalendarDaysIcon aria-hidden="true" /><div><strong>{formatDateLong(state.date)}</strong><span>달력 위치 {calendarCoordinate(state.date)}</span></div></div> : <div className="selection-log-empty"><CalendarDaysIcon aria-hidden="true" /><strong>로그가 있는 날짜를 선택해 주세요.</strong><span>선택한 날짜의 파일 수와 파일 목록이 여기에 표시돼요.</span></div>}
            {state.summaryLoading ? <p role="status">로그 요약을 조회하고 있어요…</p> : state.summaryError ? <div role="alert"><p>{state.summaryError}</p><Button variant="secondary" size="sm" onClick={() => void model.loadSummary()}>요약 다시 조회</Button></div> : state.summary ? <><dl className="selection-summary selection-file-count"><div><dt className="caption">파일 수</dt><dd className="label-1">{real?'발견한 파일':'로그 파일'} {state.summary.file_count}개</dd></div></dl><p className="selection-log-path mono-2">{module?.pathTemplate.replaceAll('{날짜}', state.date)}</p></> : <p className="caption">{real?'날짜와 모듈을 선택하면 실제 파일 목록과 전체 개수를 조회해요.':'날짜와 모듈을 선택하면 예시 파일 수를 표시해요.'}</p>}
            <div className="selection-date-help">
              {state.dateNotice && <p className="caption" role="status">{state.dateNotice}</p>}
              <p className="caption">{real?'날짜 폴더의 존재를 조회한 결과예요. 공정 시작·종료 날짜 판정은 실제 본문 파싱과 분석 연결 후 확인해요.':<>선택한 날짜에 <strong>시작한 공정</strong>을 분석하며 다음 날 종료된 공정도 포함해요.</>}</p>
              {!state.modules.length && <p className="caption">{real?'저장된 모듈을 불러온 뒤 날짜를 조회해요.':'폴더를 등록하면 예시 날짜 목록이 나타나요.'}</p>}
              {state.calendarLoading && <p role="status">날짜 목록을 조회하고 있어요…</p>}
              {state.modules.length > 0 && !state.calendarLoading && !state.calendarError && !state.days.length && <p role="status">{real?'이 달에는 날짜 폴더가 없어요.':'이 달에는 목업 로그가 없어요.'}</p>}
              {state.calendarError && <div role="alert"><p>{state.calendarError}</p><Button variant="secondary" size="sm" onClick={() => void model.loadMonth()}>날짜 다시 조회</Button></div>}
            </div>
          </div>
          {real && state.summary && <CatalogFiles summary={state.summary} onPage={cursor=>void model.loadSummary(cursor)}/>}
        </section>
      </div>
    </Card>
    <AnalysisFooter className="selection-footer wizard-navigation-footer">{onCancel && <Button variant="ghost" onClick={onCancel}>취소</Button>}{blocked && <p id="next-reason" className="caption" role="status">{blocked}</p>}<Button size="lg" aria-label="다음 · 읽는 방법" disabled={Boolean(blocked)} aria-describedby={blocked ? 'next-reason' : undefined} onClick={next}>다음</Button></AnalysisFooter>
    {!onNext && handoff && <Card role="region" className="selection-panel selection-handoff" aria-label="다음 단계 전달값"><p role="status"><strong>{real?'실제 파일 메타데이터 선택을 준비했어요':'다음 단계로 보낼 선택을 준비했어요 · 목업'}</strong></p><p className="caption">{real?'② 프로파일 조회·검증은 실제 연동 전이에요. 실제 파일을 목업 파싱 성공으로 처리하지 않아요.':'② 화면은 아직 연결되지 않았어요. 이 화면의 선택 상태는 유지돼요.'}</p>
      <p>{formatDate(handoff.date)} · {module?.name} · {real?'발견한 파일':'로그 파일'} {handoff.summary.file_count}개</p><p className="mono-2">{handoff.resolvedPath}</p><Button variant="secondary" size="sm" onClick={() => setHandoff(null)}>선택 계속하기</Button>
    </Card>}
    {pathsOpen && window.sherlog?.backend && <ModulePathsDialog api={window.sherlog.backend} onClose={() => setPathsOpen(false)} onSaved={saved => { onSettingsSaved?.(saved); setNotice('모듈·경로 설정을 저장했어요. 새 설정으로 로그를 다시 조회해 주세요.'); void model.loadRegistered() }} />}
  </main>
}
