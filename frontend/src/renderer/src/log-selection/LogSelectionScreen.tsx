import { CatalogFiles } from './CatalogFiles'
import { AnalysisSteps } from '../components/AnalysisSteps'
import { InfoIcon } from 'lucide-react'
import { Button } from '../components/ui/button'
import { Card } from '../components/ui/card'
import { Badge } from '../components/ui/badge'
import { Alert, AlertTitle, AlertDescription } from '../components/ui/alert'
import { RadioGroup, RadioGroupItem } from '../components/ui/radio-group'
import { useEffect, useState, useSyncExternalStore } from 'react'
import { isDesktop, selectFolder } from '../platform'
import { formatDate, monthCells } from './calendar.ts'
import { SelectionModel } from './model.ts'
import type { LogSelection, LogSelectionAdapter } from './types.ts'
import './layout.css'

export function LogSelectionScreen({ adapter, onNext, onCancel, onSettings }: { adapter: LogSelectionAdapter; onNext?: (value: LogSelection) => void; onCancel?: () => void; onSettings?: () => void }) {
  const [model] = useState(() => new SelectionModel(adapter))
  const state = useSyncExternalStore(model.subscribe, model.snapshot)
  const real = model.source === 'backend'
  const [picking, setPicking] = useState(false)
  const [notice, setNotice] = useState('')
  const [pickerError, setPickerError] = useState('')
  const [handoff, setHandoff] = useState<LogSelection | null>(null)
  useEffect(() => { void model.loadRegistered(); return model.dispose }, [model])
  useEffect(() => { setHandoff(null) }, [state.date, state.moduleId, state.month, state.summary])
  const blocked = picking ? '폴더 선택이 끝날 때까지 기다려 주세요.' : model.blockedReason()
  const [year, month] = state.month.split('-')
  const module = state.modules.find(item => item.id === state.moduleId)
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
    <h1 className="title-1" tabIndex={-1}>새 분석</h1>
    <AnalysisSteps current={1} logLabel={state.date ? `${formatDate(state.date)} · ${module?.name}` : undefined} />
    <Alert className="selection-preview" role="note">
      <InfoIcon aria-hidden="true" />
      <AlertTitle>{real?'실제 저장 경로와 파일 메타데이터를 조회해요':'로그 조회 데이터는 목업이에요'}</AlertTitle>
      <AlertDescription>
      <p>{real?'서버 설정의 모듈·경로, 실제 접근 상태, 날짜 폴더와 파일 목록이에요. 로그 본문·Recipe·공정 시각은 읽지 않아요. 다음 단계에서 실제 프로파일을 검증해요. 전체 분석 실행은 아직 미연결이에요.':isDesktop?'폴더 선택창과 선택한 경로만 실제예요. 파일 수·접근 상태·분석 이력·Recipe는 예시이며 실제 파일을 읽거나 권한을 검사하지 않아요.':'브라우저 미리보기 · 폴더 선택도 고정 목업 경로를 사용해요. 파일 수·접근 상태·분석 이력·Recipe는 예시이며 실제 파일을 읽거나 권한을 검사하지 않아요.'}</p>
      </AlertDescription>
    </Alert>
    {real && <div className="catalog-toolbar"><Button variant="outline" disabled={state.registering} onClick={()=>void model.loadRegistered()}>설정·접근 상태 새로 조회</Button><Button variant="outline" disabled={!onSettings} onClick={onSettings}>모듈·경로 설정</Button><p role="status" className="caption">{state.registering?'등록된 모듈과 실제 경로 접근을 확인하고 있어요.':'경로와 모듈을 바꿨다면 새로 조회해 주세요.'}</p></div>}
    {real && !state.modules.length && !state.registering && !state.registrationError && <Card className="selection-panel selection-registration"><h2 className="title-3">등록된 모듈이 없어요</h2><p>분석 설정에서 모듈·로그 경로·데이터 출처를 저장한 뒤 새 분석을 시작해 주세요.</p></Card>}
    {!real && !state.modules.length && <Card role="region" className="selection-panel selection-registration" aria-labelledby="register-title">
      <div><h2 id="register-title" className="title-3">처음 사용할 로그 폴더를 등록해 주세요</h2><p className="body-3">YYYYMMDD 날짜 폴더가 포함된 경로를 선택해요. 이번 등록은 세션 동안만 유지돼요.</p></div>
      <Button variant="secondary" size="lg" disabled={picking || state.registering} onClick={register}>{picking || state.registering ? '폴더 선택 중…' : isDesktop ? '로그 폴더 등록' : '목업 폴더 등록'}</Button>
    </Card>}
    {!real && state.selectedPath && <div className="selection-path mono-2"><strong>{state.pathSource === 'electron' ? '실제 선택 경로' : '목업 선택 경로'}</strong><span>{state.selectedPath}</span><span className="caption">파일 접근 확인 전 · 목업 등록</span></div>}
    <p className="selection-notice caption" role="status">{notice}</p>
    {(pickerError || state.registrationError) && <Alert variant="destructive" className="selection-error"><AlertTitle>{real?'설정·접근 상태 조회 실패':'폴더를 등록하지 못했어요'}</AlertTitle><AlertDescription>{pickerError || state.registrationError}</AlertDescription></Alert>}
    <Card role="region" className="selection-panel" aria-labelledby="date-title">
      <div className="log-panel-heading"><h2 id="date-title" className="title-3">날짜</h2><span className="caption">{real?'실제 날짜 폴더 · 내용 확인 전':'로그는 날짜 폴더로 저장돼요 · 목업'}</span></div>
      <div className="selection-date-layout">
        <div className="selection-calendar" aria-busy={state.calendarLoading}>
          <div className="selection-calendar-heading"><div className="log-month-navigation">
            <Button variant="ghost" size="icon-sm" aria-label="이전 달" disabled={state.registering} onClick={() => void model.changeMonth(-1)}>‹</Button>
            <h3 className="label-1" aria-live="polite">{year}년 {Number(month)}월</h3>
            <Button variant="ghost" size="icon-sm" aria-label="다음 달" disabled={state.registering} onClick={() => void model.changeMonth(1)}>›</Button>
          </div><span className="caption">고른 날짜 <strong>{state.date ? formatDate(state.date) : '없음'}</strong></span></div>
          <div className="selection-calendar-grid" aria-label={`${year}년 ${Number(month)}월 날짜`}>
            {['일', '월', '화', '수', '목', '금', '토'].map(day => <span className="caption selection-weekday" key={day}>{day}</span>)}
            {monthCells(state.month).map((date, index) => {
              if (!date) return <span key={`empty-${index}`} aria-hidden="true" />
              const day = state.days.find(item => item.date === date)
              const hasLogs = Boolean(day?.hasLogs) && !state.calendarLoading
              return <button key={date} className={`selection-day${hasLogs ? ' has-logs' : ''}`} disabled={!hasLogs} aria-label={`${formatDate(date)}${hasLogs ? (real?' 날짜 폴더 있음':' 로그 있음') : (real?' 날짜 폴더 없음':' 로그 없음')}${day?.analyzed ? ' · 분석한 날짜' : ''}`} aria-pressed={date === state.date} onClick={() => void model.chooseDate(date)}>
                <span>{Number(date.slice(6))}</span>{day?.analyzed ? <span className="selection-analyzed-mark" aria-hidden="true">분석함</span> : <span className="design-log-dot" aria-hidden="true" hidden={!hasLogs} />}
              </button>
            })}
          </div>
          <div className="selection-calendar-legend caption"><span><span className="design-log-dot" aria-hidden="true" /> {real?'날짜 폴더 있음':'로그 있음'}</span><span><span className="log-analyzed-key">분석함</span> 이미 분석한 날</span><span>흐린 날짜 = 로그 폴더 없음</span></div>
        </div>
        <div className="selection-date-help">
          <p className="caption">{real?'날짜 폴더의 존재를 조회한 결과예요. 공정 시작·종료 날짜 판정은 실제 본문 파싱과 분석 연결 후 확인해요.':<>날짜 폴더가 없는 날은 고를 수 없어요. 선택한 날짜에 <strong>시작한 공정</strong>을 분석하며 다음 날 종료된 공정도 포함해요.</>}</p>
          {!state.modules.length && <p className="caption">{real?'저장된 모듈을 불러온 뒤 날짜를 조회해요.':'폴더를 등록하면 예시 날짜 목록이 나타나요.'}</p>}
          {state.calendarLoading && <p role="status">날짜 목록을 조회하고 있어요…</p>}
          {state.modules.length > 0 && !state.calendarLoading && !state.calendarError && !state.days.length && <p role="status">{real?'이 달에는 날짜 폴더가 없어요.':'이 달에는 목업 로그가 없어요.'}</p>}
          {state.calendarError && <div role="alert"><p>{state.calendarError}</p><Button variant="secondary" size="sm" onClick={() => void model.loadMonth()}>날짜 다시 조회</Button></div>}
        </div>
      </div>
    </Card>
    <Card role="region" className="selection-panel" aria-labelledby="module-title">
      <div className="log-panel-heading"><h2 id="module-title" className="title-3">분석할 모듈</h2><span className="caption">분석은 한 번에 모듈 하나만 해요 · {real?'기준 폴더 실제 접근 상태':'접근 상태는 목업'}</span></div>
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
      </div><p className="log-module-help caption">모듈은 서로 다른 PC에 있을 수 있어요. 다른 PC 로그는 공유 경로로 지정해요.</p>
    </Card>
    <Card role="region" className="selection-panel" aria-labelledby="summary-title" aria-busy={state.summaryLoading}>
      <div className="log-panel-heading"><h2 id="summary-title" className="title-3">찾은 로그</h2><span className="caption">{state.date ? `${formatDate(state.date)} · ${module?.name} · ` : ''}{real?'파일 메타데이터':'목업 요약'}</span></div>
      <div className="log-summary-body">
      {state.summaryLoading ? <p role="status">로그 요약을 조회하고 있어요…</p> : state.summaryError ? <div role="alert"><p>{state.summaryError}</p><Button variant="secondary" size="sm" onClick={() => void model.loadSummary()}>요약 다시 조회</Button></div> : state.summary ? <dl className="selection-summary">
        <div><dt className="caption">파일 수</dt><dd className="label-1">{real?'발견한 파일':'로그 파일'} {state.summary.file_count}개</dd></div>
        <div><dt className="caption">기간 · 로그 현지 시각</dt><dd className="mono-2">{state.summary.first_ts || (real?'본문 파싱 후 확인':'시작 시각 없음')}<br />~ {state.summary.last_ts || (real?'본문 파싱 후 확인':'종료 시각 없음')}</dd></div>
        <div><dt className="caption">Recipe</dt><dd className="mono-2">{state.summary.recipes.join(' · ') || (real?'본문 파싱 후 확인 · 현재 미조회':'Recipe 정보 없음')}</dd></div>
      </dl> : <p className="caption">{real?'날짜와 모듈을 선택하면 실제 파일 목록과 전체 개수를 조회해요.':'날짜와 모듈을 선택하면 파일 수·기간·Recipe를 표시해요.'}</p>}
      </div>
    </Card>
    {real && state.summary && <Card className="selection-panel"><CatalogFiles summary={state.summary} onPage={cursor=>void model.loadSummary(cursor)}/></Card>}
    <footer className="selection-footer">{onCancel && <Button variant="ghost" onClick={onCancel}>취소</Button>}<p id="next-reason" className="caption" role="status">{blocked || (real?'실제 로그 선택을 확인할 수 있어요. 다음 단계에서 실제 프로파일을 조회·검증해요.':'다음 단계에서 이 로그를 읽는 방법(파싱 프로파일)을 확인해요.')}</p><Button size="lg" disabled={Boolean(blocked)} aria-describedby="next-reason" onClick={next}>{'다음 · 읽는 방법'}</Button></footer>
    {!onNext && handoff && <Card role="region" className="selection-panel selection-handoff" aria-label="다음 단계 전달값"><p role="status"><strong>{real?'실제 파일 메타데이터 선택을 준비했어요':'다음 단계로 보낼 선택을 준비했어요 · 목업'}</strong></p><p className="caption">{real?'② 프로파일 조회·검증은 실제 연동 전이에요. 실제 파일을 목업 파싱 성공으로 처리하지 않아요.':'② 화면은 아직 연결되지 않았어요. 이 화면의 선택 상태는 유지돼요.'}</p>
      <p>{formatDate(handoff.date)} · {module?.name} · {real?'발견한 파일':'로그 파일'} {handoff.summary.file_count}개</p><p className="mono-2">{handoff.resolvedPath}</p><Button variant="secondary" size="sm" onClick={() => setHandoff(null)}>선택 계속하기</Button>
    </Card>}
  </main>
}
