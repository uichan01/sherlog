import { ModulePathsDialog } from '../analysis-settings/ModulePathsDialog'
import type { SettingsSnapshot } from '../analysis-settings/types.ts'
import { AnalysisFooter } from '../components/AnalysisWizard'
import { AnalysisSteps } from '../components/AnalysisSteps'
import { CalendarDaysIcon, InfoIcon, RefreshCwIcon, FolderOpenIcon } from 'lucide-react'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Badge } from '../components/ui/badge'
import { Alert, AlertTitle, AlertDescription } from '../components/ui/alert'
import { RadioGroup, RadioGroupItem } from '../components/ui/radio-group'
import { useEffect, useState, useSyncExternalStore } from 'react'
import { isDesktop, selectFolder } from '../platform'
import { calendarFocusDate, formatDate, formatDateLong, monthCells } from './calendar.ts'
import { MAX_JOBS, SelectionModel } from './model.ts'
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
  const blocked = picking ? '폴더 선택 중' : model.blockedReason()
  const [year, month] = state.month.split('-')
  const module = state.modules.find(item => item.id === state.moduleId)
  const cells = monthCells(state.month)
  const calendarCells = [...cells, ...Array(Math.max(0, 42 - cells.length)).fill(null)]
  const availableDates = calendarCells.filter((date): date is string => Boolean(date && !state.calendarLoading && state.days.some(day => day.date === date && day.hasLogs)))
  const tabDate = [focusedDate, state.date, ...availableDates].find(date => date && availableDates.includes(date))
  const shown = real ? state.dates : state.date ? [state.date] : []  // one analysis per date
  const multi = real && state.moduleIds.length > 1, jobCount = multi ? model.jobs().length : shown.length
  const moduleBody = (item: typeof state.modules[number], selected: boolean) => <>
    <strong className="label-2">{item.name}</strong>
    <span className="mono-2 selection-module-path">{item.pathTemplate.replaceAll('{날짜}', state.date || '{날짜}')}</span>
    <Badge variant="outline" className={item.access !== 'available' ? 'selection-denied' : 'selection-available'}>{real?({available:'접근 가능',denied:'권한 없음',missing:'경로 없음',error:'확인 실패',unknown:'미확인'}[item.access]):item.access !== 'available' ? '목업 · 권한 없음' : `목업 · ${item.location === 'local' ? '이 PC' : '연결됨'}`}</Badge>
    {item.access !== 'available' && <span className="log-module-warning caption">{real?'경로와 권한 확인 후 목록 새로고침':'공유 폴더 권한 확인 · 목업 예시'}</span>}
    {selected && multi && item.id === state.moduleId && <span className="caption selection-module-first">달력·표본 기준</span>}
  </>
  async function register() {
    if (picking || state.registering) return
    setPicking(true); setPickerError(''); setNotice('')
    try {
      const selected = await selectFolder()
      if (selected.status === 'selected') await model.registerPath(selected.path, isDesktop ? 'electron' : 'browser-mock')
      else if (selected.status === 'cancelled') setNotice('폴더 선택 취소 · 기존 선택 유지')
      else setPickerError(selected.message)
    } catch { setPickerError('폴더 선택 요청 실패 · 다시 선택') }
    finally { setPicking(false) }
  }
  function next() {
    if (blocked) return
    const selected = model.selection()
    if (selected) { setHandoff(selected); onNext?.(selected) }
  }
  return <main className="selection-main log-selection-main">
    <h1 className="title-1" tabIndex={-1}>로그 선택</h1>
    <p className="caption">{real ? `모듈과 날짜 선택 · 모듈×날짜마다 분석 1건 · 한 번에 최대 ${MAX_JOBS}건` : '모듈 하나와 날짜 선택 · 날짜마다 분석 1건'}</p>
    <AnalysisSteps current={1} logLabel={state.date ? `${formatDate(shown[0] || state.date)}${shown.length > 1 ? ` 외 ${shown.length - 1}일` : ''} · ${multi ? `모듈 ${state.moduleIds.length}개` : module?.name}` : undefined} />
    {!real && <Alert className="selection-preview" role="note">
      <InfoIcon aria-hidden="true" />
      <AlertTitle>로그 조회 데이터: 목업</AlertTitle>
      <AlertDescription>
      <p>{isDesktop?'실제 값: 폴더 선택창과 선택한 경로뿐 · 파일 수·접근 상태·분석 이력·Recipe는 예시':'브라우저 미리보기 · 폴더 선택도 고정 목업 경로 · 파일 수·접근 상태·분석 이력·Recipe는 예시'}</p>
      </AlertDescription>
    </Alert>}
    {real && !state.modules.length && !state.registering && !state.registrationError && <Card className="selection-panel selection-registration"><h2 className="title-3">등록된 모듈 없음</h2><p>아래 모듈·경로 관리에서 모듈 추가</p></Card>}
    {!real && !state.modules.length && <Card role="region" className="selection-panel selection-registration" aria-labelledby="register-title">
      <div><h2 id="register-title" className="title-3">로그 폴더 등록</h2><p className="body-3">YYYYMMDD 날짜 폴더가 포함된 경로 · 이번 세션 동안만 유지</p></div>
      <Button variant="secondary" size="lg" disabled={picking || state.registering} onClick={register}>{picking || state.registering ? '폴더 선택 중…' : isDesktop ? '로그 폴더 등록' : '목업 폴더 등록'}</Button>
    </Card>}
    {!real && state.selectedPath && <div className="selection-path mono-2"><strong>{state.pathSource === 'electron' ? '실제 선택 경로' : '목업 선택 경로'}</strong><span>{state.selectedPath}</span><span className="caption">파일 접근 확인 전 · 목업 등록</span></div>}
    <p className="selection-notice caption" role="status">{notice}</p>
    {(pickerError || state.registrationError) && <Alert variant="destructive" className="selection-error"><AlertTitle>{real?'설정·접근 상태 조회 실패':'폴더 등록 실패'}</AlertTitle><AlertDescription>{pickerError || state.registrationError}</AlertDescription></Alert>}
    <Card role="region" className="selection-panel" aria-labelledby="module-title">
      <div className="log-panel-heading log-module-heading"><div className="log-module-title"><h2 id="module-title" className="title-3">분석할 모듈</h2></div>
        {real && <div className="catalog-toolbar" role="group" aria-label="모듈 목록 관리"><Button variant="outline" size="sm" className="catalog-refresh" disabled={state.registering} onClick={()=>void model.loadRegistered()}><RefreshCwIcon aria-hidden="true" />{state.registering?'새로고침 중…':'목록 새로고침'}</Button><Button variant="outline" size="sm" className="catalog-manage" disabled={!window.sherlog?.backend || state.registering} onClick={() => setPathsOpen(true)}><FolderOpenIcon aria-hidden="true" />모듈·경로 관리</Button></div>}
      </div>
      {real && state.registering && <p role="status" className="catalog-loading caption">저장된 모듈과 경로의 접근 상태 확인 중</p>}
      <div className="log-module-body">
      {!state.modules.length ? <p className="body-3">{real?(state.registering?'조회 중':'등록된 모듈 없음'):'폴더 등록 후 모듈 예시 표시'}</p> : real ? <div className="selection-modules" role="group" aria-label="분석할 모듈 선택">
        {state.modules.map(item => { const selected = state.moduleIds.includes(item.id); return <label key={item.id} className={`selection-module${selected ? ' is-selected' : ''}${item.access !== 'available' ? ' is-denied' : ''}`}>
          <input type="checkbox" className="selection-module-check" aria-label={item.name} checked={selected} disabled={item.access !== 'available' || state.calendarLoading || state.registering} onChange={() => void model.toggleModule(item.id)} />
          {moduleBody(item, selected)}
        </label> })}
      </div> : <RadioGroup className="selection-modules" aria-label="분석할 모듈 하나 선택" orientation="vertical" value={state.moduleId} onValueChange={value => void model.chooseModule(value)}>
        {state.modules.map(item => <label key={item.id} htmlFor={`module-${item.id}`} className={`selection-module${item.id === state.moduleId ? ' is-selected' : ''}${item.access !== 'available' ? ' is-denied' : ''}`}>
          <RadioGroupItem id={`module-${item.id}`} value={item.id} aria-label={item.name} disabled={item.access !== 'available'} />
          {moduleBody(item, item.id === state.moduleId)}
        </label>)}
      </RadioGroup>}
      </div>
    </Card>
    <Card role="region" className="selection-panel selection-date-panel" aria-labelledby="date-title">
      <div className="log-panel-heading"><div><h2 id="date-title" className="title-3">날짜</h2><span className="caption">{multi?'고른 날짜를 체크한 모든 모듈에 적용 · 그 날짜 폴더가 없는 모듈은 건너뜀 · 다시 누르면 해제':real?'날짜마다 분석 1건 접수 · 최대 10개 · 다시 누르면 해제':'날짜를 고르면 오른쪽에 로그 표시'}</span></div>{!real && <Badge variant="outline">목업 데이터</Badge>}</div>
      {real&&<div className="selection-batch-dates" role="group" aria-label="분석할 날짜"><strong className="label-2">선택한 날짜 {state.dates.length}/10</strong><div>{state.dates.map(date=><Button key={date} variant="outline" size="sm" disabled={state.calendarLoading} aria-label={`${formatDate(date)} 선택 해제`} onClick={()=>void model.removeDate(date)}>{formatDate(date)} <span aria-hidden="true">×</span></Button>)}</div>{!multi&&state.dates.length>1&&<p className="caption">날짜 {state.dates.length}개 = 분석 {state.dates.length}건 · 같은 모듈·프로파일·비교 기준 · 프로파일 표본 검사는 {formatDate(state.date)} 기준</p>}</div>}
      <div className="selection-date-layout">
        <div className="selection-calendar" aria-busy={state.calendarLoading}>
          <div className="selection-calendar-heading"><div className="log-month-navigation">
            <Button variant="ghost" size="icon-sm" aria-label="이전 달" disabled={state.registering} onClick={() => void model.changeMonth(-1)}>‹</Button>
            <h3 className="label-1" aria-live="polite">{year}년 {Number(month)}월</h3>
            <Button variant="ghost" size="icon-sm" aria-label="다음 달" disabled={state.registering} onClick={() => void model.changeMonth(1)}>›</Button>
          </div>{!real && <span className="caption">고른 날짜 <strong>{state.date ? formatDate(state.date) : '없음'}</strong></span>}</div>
          <p id="calendar-keys" className="visually-hidden">방향키: 로그가 있는 날짜 이동 · Enter 또는 Space: 선택 · 위아래: 같은 요일 · Home, End: 주의 처음과 마지막 · 월 이동: 이전 달, 다음 달 버튼</p>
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
          <div className="selection-log-preview-heading"><div><h3 id="summary-title" className="title-3">찾은 로그</h3>{multi ? <span className="caption">분석 {jobCount}건 · 최대 {MAX_JOBS}건</span> : shown.length > 1 && <span className="caption">날짜 {shown.length}개 · 날짜마다 분석 1건</span>}</div>{module && !multi && <Badge variant="outline">{module.name}</Badge>}</div>
          <div className="selection-log-preview-body">
            {!state.date ? <div className="selection-log-empty"><CalendarDaysIcon aria-hidden="true" /><strong>로그가 있는 날짜 선택</strong><span>날짜별 파일 수 표시</span></div>
              : state.summaryLoading ? <p role="status">날짜별 파일 수 조회 중…</p>
              : state.summaryError ? <div role="alert"><p>{state.summaryError}</p><Button variant="secondary" size="sm" onClick={() => void model.loadSummary()}>다시 조회</Button></div>
              : multi ? <ModuleCounts state={state} dates={[...shown].sort()} sample={state.summary} />
              : state.summary && <><ul className="selection-date-counts" aria-label="날짜별 파일 수">{shown.map(date => <li key={date} className={state.counts[date] ? undefined : 'is-empty'}><span className="selection-date-name">{formatDateLong(date)}{shown.length > 1 && date === state.date && <Badge variant="outline">표본 검사 기준</Badge>}</span><strong>파일 {state.counts[date] ?? 0}개</strong></li>)}</ul><p className="selection-log-path mono-2">{module?.pathTemplate.replaceAll('{날짜}', shown.length > 1 ? '{날짜}' : state.date)}</p></>}
            <div className="selection-date-help">
              {state.dateNotice && <p className="caption" role="status">{state.dateNotice}</p>}
              <p className="caption">그날 시작한 공정 분석 · 자정 넘어 끝난 공정 포함</p>
              {!real && !state.modules.length && <p className="caption">폴더 등록 후 예시 날짜 표시</p>}
              {state.calendarLoading && <p role="status">날짜 목록 조회 중…</p>}
              {state.modules.length > 0 && !state.calendarLoading && !state.calendarError && !state.days.length && <p role="status">{real?'이 달에 날짜 폴더 없음':'이 달에 목업 로그 없음'}</p>}
              {state.calendarError && <div role="alert"><p>{state.calendarError}</p><Button variant="secondary" size="sm" onClick={() => void model.loadMonth()}>날짜 다시 조회</Button></div>}
            </div>
          </div>
        </section>
      </div>
    </Card>
    <AnalysisFooter className="selection-footer wizard-navigation-footer">{onCancel && <Button variant="ghost" onClick={onCancel}>취소</Button>}{blocked && <p id="next-reason" className="caption" role="status">{blocked}</p>}<Button size="lg" aria-label="다음 · 파싱 기준" disabled={Boolean(blocked)} aria-describedby={blocked ? 'next-reason' : undefined} onClick={next}>다음</Button></AnalysisFooter>
    {!onNext && handoff && <Card role="region" className="selection-panel selection-handoff" aria-label="다음 단계 전달값"><p role="status"><strong>{real?'실제 파일 메타데이터 선택 준비됨':'다음 단계로 보낼 선택 준비됨 · 목업'}</strong></p><p className="caption">{real?'② 프로파일 조회·검증은 실제 연동 전 · 실제 파일을 목업 파싱 성공으로 처리하지 않음':'② 화면 미연결 · 이 화면의 선택 상태 유지'}</p>
      <p>{formatDate(handoff.date)} · {module?.name} · 파일 {handoff.summary.file_count}개</p><p className="mono-2">{handoff.resolvedPath}</p><Button variant="secondary" size="sm" onClick={() => setHandoff(null)}>선택 계속하기</Button>
    </Card>}
    {pathsOpen && window.sherlog?.backend && <ModulePathsDialog api={window.sherlog.backend} onClose={() => setPathsOpen(false)} onSaved={saved => { onSettingsSaved?.(saved); setNotice('모듈·경로 설정 저장됨 · 새 설정으로 다시 조회'); void model.loadRegistered() }} />}
  </main>
}

// -322: module x date file counts. A missing folder or an empty one is skipped, and the table says so.
function ModuleCounts({ state, dates, sample }: { state: ReturnType<SelectionModel['snapshot']>; dates: string[]; sample: { date: string } | null }) {
  const names = Object.fromEntries(state.modules.map(item => [item.id, item.name]))
  return <div className="selection-module-counts"><table className="sl-table" aria-label="모듈별 날짜별 파일 수"><thead><tr><th scope="col">모듈</th>{dates.map(date => <th scope="col" key={date}>{formatDate(date)}</th>)}</tr></thead>
    <tbody>{state.moduleIds.map(id => <tr key={id}><th scope="row">{names[id] || id}</th>{dates.map(date => { const count = state.moduleCounts[id]?.[date]; return <td key={date} className={count ? undefined : 'is-skipped'}>{count ? `파일 ${count}개` : count === 0 ? '파일 0개 · 건너뜀' : '없음 · 건너뜀'}</td> })}</tr>)}</tbody></table>
    {sample && <p className="caption">프로파일 표본 검사: 각 모듈의 첫 날짜 · 달력 기준 {names[state.moduleId] || state.moduleId}</p>}</div>
}
