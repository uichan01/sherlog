import type { ResultSection, ResultNavigationRequest, ResultLinks } from './components/navigation'
import { BackendResultWorkspace } from './results/backend/BackendResultWorkspace'
import type { ApiJobProgress } from '../../shared/api-types.ts'
import { BackendJobModel, jobStatus } from './analysis-progress/backend/model.ts'
import { BackendJobScreen } from './analysis-progress/backend/BackendJobScreen'
import type { BackendReadingSelection } from './parsing-profile/backend/model.ts'
import { BackendProfileScreen } from './parsing-profile/backend/BackendProfileScreen'
import { createBackendCatalogAdapter } from './log-selection/backendAdapter.ts'
import { createBackendSettingsAdapter, emptyBackendSettings } from './analysis-settings/backendAdapter.ts'
import { ResultWorkspace } from './results/ResultWorkspace'
import { ResultEmptyScreen } from './results/ResultEmptyScreen'
import type { ResultHandoff } from './analysis-progress/types.ts'
import { ParsingProfileScreen } from './parsing-profile/ParsingProfileScreen'
import { BaselineSelectionScreen } from './baseline-selection/BaselineSelectionScreen'
import { ConfirmationScreen } from './analysis-confirmation/ConfirmationScreen'
import { ProgressScreen } from './analysis-progress/ProgressScreen'
import { createMockProgressAdapter } from './analysis-progress/mockAdapter.ts'
import type { ProgressAdapter } from './analysis-progress/types.ts'
import type { AnalysisPreviewReceipt } from './analysis-confirmation/types.ts'
import { HomeScreen } from './home/HomeScreen'
import { SettingsScreen } from './analysis-settings/SettingsScreen'
import { SettingsModel } from './analysis-settings/model.ts'
import { createMockSettingsAdapter, initialSettings } from './analysis-settings/mockAdapter.ts'
import type { SettingsAdapter, SettingsSnapshot } from './analysis-settings/types.ts'
import { requestKey } from './analysis-confirmation/types.ts'
import { activeEntry, addHistory, updateHistory, type HistoryEntry, type ProgressUpdate } from './home/model.ts'
import type { ProgressSnapshot } from './analysis-progress/types.ts'
import { createMockConfirmationAdapter } from './analysis-confirmation/mockAdapter.ts'
import { confirmationKey, type ConfirmationAdapter } from './analysis-confirmation/types.ts'
import { createMockBaselineAdapter } from './baseline-selection/mockAdapter.ts'
import { BaselineCreateScreen } from './baseline-create/BaselineCreateScreen'
import { createMockCreationAdapter } from './baseline-create/mockAdapter.ts'
import { createSessionBaselineStore } from './baseline-create/sessionBaselines.ts'
import { creationKey, type CreatedBaseline, type CreationAdapter, type CreationScope } from './baseline-create/types.ts'
import type { BaselineOption, ComparisonSelection, RecipeScope } from './baseline-selection/types.ts'
import { readingKey, type BaselineAdapter } from './baseline-selection/types.ts'
import type { ReadingSelection } from './parsing-profile/types.ts'
import { ProfileReviewScreen } from './profile-review/ProfileReviewScreen'
import { createMockReviewAdapter } from './profile-review/mockAdapter.ts'
import { createSessionProfileStore } from './profile-review/sessionProfiles.ts'
import type { ReviewAdapter, ReviewApproval, ReviewLaunch, SampleSetup } from './profile-review/types.ts'
import { launchKey } from './profile-review/types.ts'
import { createMockProfileAdapter } from './parsing-profile/mockAdapter.ts'
import { logKey, type ProfileAdapter, type ProfileOption } from './parsing-profile/types.ts'
import { Button } from './components/ui/button'
import { GlobalSearch } from './components/GlobalSearch'
import type { GlobalSearchDestination } from './components/global-search'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from './components/ui/tooltip'
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { LogSelectionScreen } from './log-selection/LogSelectionScreen'
import { createMockAdapter } from './log-selection/mockAdapter.ts'
import type { LogSelection, LogSelectionAdapter } from './log-selection/types.ts'
import { clearDesignPreview, createDesignPreview, restoreDesignPreview, saveDesignPreview, type DesignPreviewState } from './mock-preview.ts'
function initialTheme(): 'light' | 'dark' {
  try { const saved = localStorage.getItem('sherlog.theme'); if (saved === 'light' || saved === 'dark') return saved } catch { /* 시스템 테마로 대체 */ }
  return matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}
const REAL_JOB_KEY = 'sherlog.last-real-job'
type AppStep = 1 | 2 | 3 | 4 | 'review' | 'baseline-create' | 'progress' | 'home' | 'settings' | 'results' | 'empty-results' | 'backend-job' | 'backend-results'
type SherlogHistoryState = { sherlog: true; index: number; step: AppStep; section: ResultSection }
const resultNames:Record<ResultSection,string>={results:'웨이퍼',anomaly:'이상 분석',comparison:'모듈 비교',heatmap:'정상 기준'}
const resultSections:Record<string,ResultSection>={'웨이퍼':'results','웨이퍼 결과':'results','이상 분석':'anomaly','모듈 비교':'comparison','정상 기준':'heatmap'}
const noSubscription = () => () => {}
const noJobSnapshot = () => null
function restoreRealJob() { try { const id=localStorage.getItem(REAL_JOB_KEY);return window.sherlog?.backend&&id?new BackendJobModel(window.sherlog.backend,null,id):null } catch { return null } }
function isAppStep(value:unknown):value is AppStep { return value===1||value===2||value===3||value===4||['review','baseline-create','progress','home','settings','results','empty-results','backend-job','backend-results'].includes(String(value)) }
function historyState(value:unknown):SherlogHistoryState|null {
  if(!value||typeof value!=='object')return null
  const state=value as Partial<SherlogHistoryState>
  return state.sherlog===true&&Number.isSafeInteger(state.index)&&isAppStep(state.step)&&(state.section==='results'||state.section==='anomaly'||state.section==='comparison'||state.section==='heatmap')?state as SherlogHistoryState:null
}
export default function App({ adapter, profileAdapter, baselineAdapter, reviewAdapter, creationAdapter, confirmationAdapter, progressAdapter, settingsAdapter }: { adapter?: LogSelectionAdapter; profileAdapter?: ProfileAdapter; baselineAdapter?: BaselineAdapter; reviewAdapter?: ReviewAdapter; creationAdapter?: CreationAdapter; confirmationAdapter?: ConfirmationAdapter; progressAdapter?: ProgressAdapter; settingsAdapter?: SettingsAdapter }) {
  const [settingsModel] = useState(() => new SettingsModel(settingsAdapter || (window.sherlog?.backend ? createBackendSettingsAdapter(window.sherlog.backend) : createMockSettingsAdapter()), window.sherlog?.backend && !settingsAdapter ? emptyBackendSettings() : initialSettings()))
  useSyncExternalStore(settingsModel.subscribe, settingsModel.snapshot)
  const designPreviewEnabled = import.meta.env.DEV && !window.sherlog?.backend
  const [designPreview] = useState<DesignPreviewState | null>(() => designPreviewEnabled ? restoreDesignPreview(localStorage) || createDesignPreview() : null)
  const [realJob,setRealJob]=useState(restoreRealJob)
  const [actualResult,setActualResult]=useState<ApiJobProgress|null>(null)
  const [resultNavigation,setResultNavigation]=useState<ResultNavigationRequest>({section:designPreview?.section || 'results',sequence:0})
  function openResultSection(section:ResultSection) {
    setResultNavigation(value=>({section,sequence:value.sequence+1}));setResultSection(resultNames[section])
    if(!actualResult&&!result||(actualResult&&(section==='comparison'||section==='heatmap'))){setStep('empty-results');return}
    setStep(actualResult?'backend-results':'results')
  }
  const realState=useSyncExternalStore(realJob?.subscribe||noSubscription,realJob?.snapshot||noJobSnapshot)
  const [draftSettings, setDraftSettings] = useState<SettingsSnapshot | undefined>(undefined)
  const [source] = useState(() => adapter || (window.sherlog?.backend ? createBackendCatalogAdapter(window.sherlog.backend) : createMockAdapter()))
  const [profileStore] = useState(() => createSessionProfileStore(profileAdapter || createMockProfileAdapter()))
  const profileSource = profileStore.adapter
  const [reviewSource] = useState(() => reviewAdapter || createMockReviewAdapter())
  const [review, setReview] = useState<ReviewLaunch | null>(null)
  const [completedReview, setCompletedReview] = useState('')
  const [reviewed, setReviewed] = useState<{ logsKey: string; profile: ProfileOption } | null>(null)
  const [baselineStore] = useState(() => createSessionBaselineStore(baselineAdapter || createMockBaselineAdapter()))
  const baselineSource = baselineStore.adapter
  const [creationSource] = useState(() => creationAdapter || createMockCreationAdapter())
  const [creation, setCreation] = useState<CreationScope | null>(null)
  const [createdBaseline, setCreatedBaseline] = useState<{ readingKey: string; item: BaselineOption } | null>(null)
  const [confirmationSource] = useState(() => confirmationAdapter || createMockConfirmationAdapter())
  const [comparison, setComparison] = useState<ComparisonSelection | null>(null)
  const [progressSource] = useState(() => progressAdapter || createMockProgressAdapter())
  const [progress, setProgress] = useState<{ key: string; receipt: AnalysisPreviewReceipt; initialSnapshot?: ProgressSnapshot } | null>(null)
  const [entries, setEntries] = useState<HistoryEntry[]>([])
  const [resultSection, setResultSection] = useState(resultNames[designPreview?.section || 'results'])
  const [result, setResult] = useState<ResultHandoff | null>(designPreview?.result || null)
  const resultLinks:ResultLinks={actual:Boolean(actualResult)||source.source==='backend',onResults:()=>openResultSection('results'),onAnomaly:()=>openResultSection('anomaly'),onComparison:()=>openResultSection('comparison'),onHeatmap:()=>openResultSection('heatmap')}
  const [draft, setDraft] = useState(0)
  const [step, setStep] = useState<AppStep>(designPreview?.screen || 'home')
  const resultRef = useRef(result)
  const historyIndex = useRef(1)
  const historyReady = useRef(false)
  const [reading, setReading] = useState<ReadingSelection | null>(null)
  const [logs, setLogs] = useState<LogSelection | null>(null)
  const [theme, setTheme] = useState(initialTheme)
  const updateProgress = useCallback((update: ProgressUpdate) => {
    if (progress) setEntries(rows => updateHistory(rows, progress.key, update))
  }, [progress])
  function beginProgress(receipt: AnalysisPreviewReceipt) {
    if (entries.some(activeEntry)) return
    if (draftSettings) { const request = structuredClone({ ...receipt.request, settingsSnapshot: draftSettings }); receipt = { ...receipt, request, requestKey: requestKey(request) } }
    const key = crypto.randomUUID()
    setEntries(rows => addHistory(rows, { id: key, startedAt: Date.now(), receipt, update: { snapshot: null, starting: true, cancelling: false, error: '' } }))
    setProgress({ key, receipt: structuredClone(receipt) }); setStep('progress')
  }
  function newAnalysis() {
    if(realJob?.blocksNew()){setStep('backend-job');return}
    if (entries.some(activeEntry)) return
    setResult(null);setActualResult(null);setResultNavigation(value=>({section:'results',sequence:value.sequence+1}))
    setDraftSettings(settingsModel.snapshot().saved.revision ? settingsModel.capture() : undefined)
    setDraft(value => value + 1); setLogs(null); setReading(null); setComparison(null); setReview(null); setCreation(null); setProgress(null); setCreatedBaseline(null); setStep(1)
  }
  function openHistory(entry: HistoryEntry) {
    const active = entries.find(activeEntry)
    if (active && active.id !== entry.id) return
    const selection = structuredClone(entry.receipt.request.selection)
    setDraftSettings(structuredClone(entry.receipt.request.settingsSnapshot))
    setLogs(selection.reading.logs); setReading(selection.reading); setComparison(selection)
    if (entry.update.snapshot?.status === 'failed' || (!entry.update.snapshot && entry.update.error)) { setDraft(value => value + 1); setProgress(null); setStep(2); return }
    if (progress?.key !== entry.id) setProgress({ key: entry.id, receipt: structuredClone(entry.receipt), initialSnapshot: entry.update.snapshot || undefined })
    setStep('progress')
  }
  function startReview(setup: SampleSetup) {
    if (!logs) return
    setReview({ ...structuredClone(setup), id: crypto.randomUUID(), logs: structuredClone(logs) }); setStep('review')
  }
  function approveReview(approval: ReviewApproval) {
    if (!logs || !review || logKey(logs) !== logKey(review.logs) || approval.launchKey !== launchKey(review)) return
    profileStore.add(approval.profile); setReviewed({ logsKey: logKey(logs), profile: approval.profile }); setCompletedReview(review.id); setStep(2)
  }
  function startCreation(row: RecipeScope) { if (reading) { setCreation({ id: crypto.randomUUID(), reading: structuredClone(reading), recipe: row.recipe, processType: row.processType }); setStep('baseline-create') } }
  function savedCreation(result: CreatedBaseline) {
    if (!creation || !reading || result.scopeKey !== creationKey(creation) || readingKey(reading) !== readingKey(creation.reading)) return
    baselineStore.add(result); setCreatedBaseline({ readingKey: readingKey(reading), item: result.baseline }); setCreation(null); setStep(3)
  }
  function prepareActualJob(choice:BackendReadingSelection) { if(!window.sherlog?.backend)return;if(realJob?.blocksNew()){setStep('backend-job');return}setRealJob(new BackendJobModel(window.sherlog.backend,choice));setStep('backend-job') }
  useEffect(()=>{void realJob?.initialize();return()=>realJob?.dispose()},[realJob])
  useEffect(()=>{if(realState?.job){try{localStorage.setItem(REAL_JOB_KEY,realState.job.job_id)}catch{}}},[realState?.job?.job_id])
  useEffect(()=>{resultRef.current=result},[result])
  useEffect(() => {
    if (window.sherlog?.backend) return
    const initial:SherlogHistoryState={sherlog:true,index:0,step,section:resultNavigation.section}
    history.replaceState(initial,'',location.href)
    history.pushState({...initial,index:1},'',location.href)
    historyIndex.current=1;historyReady.current=true
    const restore=(event:PopStateEvent)=>{
      const state=historyState(event.state)
      if(!state){history.pushState({sherlog:true,index:historyIndex.current,step:'home',section:'results'} satisfies SherlogHistoryState,'',location.href);setResultSection(resultNames.results);setResultNavigation(value=>({section:'results',sequence:value.sequence+1}));setStep('home');return}
      historyIndex.current=state.index
      setResultSection(resultNames[state.section]);setResultNavigation(value=>({section:state.section,sequence:value.sequence+1}))
      setStep(state.step==='results'&&!resultRef.current?'empty-results':state.step)
      if(state.index===0){history.pushState({...state,index:1},'',location.href);historyIndex.current=1}
    }
    addEventListener('popstate',restore)
    return()=>removeEventListener('popstate',restore)
    // 브라우저 개발 화면의 첫 진입점에 보호 기록을 한 번만 만든다.
  },[])
  useEffect(()=>{
    if(window.sherlog?.backend||!historyReady.current)return
    const current=historyState(history.state)
    if(current?.step===step&&current.section===resultNavigation.section)return
    const next:SherlogHistoryState={sherlog:true,index:historyIndex.current+1,step,section:resultNavigation.section}
    history.pushState(next,'',location.href);historyIndex.current=next.index
  },[step,resultNavigation.section])
  useEffect(() => {
    if (!designPreviewEnabled) return
    try {
      if (!result) clearDesignPreview(localStorage)
      else saveDesignPreview(localStorage, { version: 1, result, section: resultNavigation.section, screen: step === 'results' ? 'results' : 'home' })
    } catch { /* 개발 목업 저장 실패는 화면 동작을 막지 않는다. */ }
  }, [designPreviewEnabled, result, resultNavigation.section, step])
  function goHome() { if (step !== 'settings' || settingsModel.requestLeave()) setStep('home') }
  function navigateFromSearch(destination:GlobalSearchDestination) {
    if(step==='settings'&&destination!=='settings'&&!settingsModel.requestLeave(destination))return
    if(destination==='home')setStep('home')
    else if(destination==='analysis')newAnalysis()
    else if(destination==='settings')setStep('settings')
    else openResultSection(destination)
  }
  function updateResultSection(name:string) {
    setResultSection(name)
    const section=resultSections[name]
    if(section)setResultNavigation(value=>value.section===section?value:{section,sequence:value.sequence})
  }
  useEffect(() => { void settingsModel.load(); return settingsModel.dispose }, [settingsModel])
  useEffect(() => { document.querySelector<HTMLElement>(`[data-analysis-page="${step}"] h1`)?.focus() }, [step])
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    document.documentElement.style.colorScheme = theme
    try { localStorage.setItem('sherlog.theme', theme) } catch { /* 화면 전환은 유지 */ }
  }, [theme])
  return <TooltipProvider delayDuration={300}>
    <header className={`selection-appbar${step !== 1 ? ' is-profile' : ''}${step === 3 ? ' is-baseline' : ''}${step === 4 ? ' is-confirmation' : step === 'progress' ? ' is-progress' : ''}${step === 'review' ? ' is-review' : ''}${step === 'baseline-create' ? ' is-creation' : ''}`}>
      <span className="sl-logo">SHERLOG</span><span className="selection-breadcrumb"><button type="button" className="home-link" onClick={goHome}>홈</button>{step === 'home' ? '' : step === 'settings' ? ' › 분석 설정' : step === 'results' || step === 'empty-results' ? ` › ${resultSection}` : ' › 새 분석'}{step === 2 ? ' › 읽는 방법' : step === 3 ? ' › 비교 기준' : step === 4 ? ' › 확인 · 분석 시작' : step === 'backend-results' ? ' › 실제 저장 결과' : step === 'backend-job' ? ' › 실제 작업 접수·상태' : step === 'progress' ? ' › 분석 진행' : step === 'review' ? ' › 읽는 방법 › 프로파일 검토' : step === 'baseline-create' ? ' › 비교 기준 › 정상 기준 만들기' : ''}</span>
      <GlobalSearch modules={settingsModel.snapshot().draft.modules} availableResults={new Set((['results','anomaly','comparison','heatmap'] as const).filter(section=>Boolean(({results:resultLinks.onResults,anomaly:resultLinks.onAnomaly,comparison:resultLinks.onComparison,heatmap:resultLinks.onHeatmap})[section])))} onNavigate={navigateFromSearch} />
      <Tooltip><TooltipTrigger asChild><Button variant="ghost" size="icon" className="selection-theme" aria-label={theme === 'light' ? '다크 테마로 전환' : '라이트 테마로 전환'} onClick={() => setTheme(theme === 'light' ? 'dark' : 'light')}>
        <span className="design-theme" aria-hidden="true" /><span className="selection-sun" aria-hidden="true">☼</span>
      </Button></TooltipTrigger><TooltipContent>{theme === 'light' ? '다크 테마로 전환' : '라이트 테마로 전환'}</TooltipContent></Tooltip><span className="design-header-line" aria-hidden="true" />
    </header>
    <div data-analysis-page="1" hidden={step !== 1}><LogSelectionScreen key={draft} adapter={source} onSettings={() => setStep('settings')} onCancel={goHome} onNext={value => { setLogs(value);setStep(2) }} /></div>
    {logs && <div data-analysis-page="2" hidden={step !== 2}>{logs.dataSource==='backend' ? (window.sherlog?.backend ? <BackendProfileScreen key={`${draft}:${logKey(logs)}`} logs={logs} api={window.sherlog.backend} onBack={()=>setStep(1)} onSubmit={prepareActualJob}/> : <p role="alert">실제 프로파일을 조회하려면 Electron 백엔드 연결이 필요해요.</p>) : <ParsingProfileScreen key={`${draft}:${logKey(logs)}`} logs={logs} adapter={profileSource} onBack={() => setStep(1)} onNext={value => { setReading(value); setStep(3) }} onReview={startReview} onResumeReview={review && completedReview !== review.id && logKey(review.logs) === logKey(logs) ? () => setStep('review') : undefined} reviewedProfile={reviewed?.logsKey === logKey(logs) ? reviewed.profile : undefined} />}</div>}
    {reading && <div data-analysis-page="3" hidden={step !== 3}><BaselineSelectionScreen key={readingKey(reading)} reading={reading} adapter={baselineSource} onBack={() => setStep(2)} onLogs={() => setStep(1)} onCreate={startCreation} createdBaseline={createdBaseline?.readingKey === readingKey(reading) ? createdBaseline.item : undefined} onNext={selection => { setComparison(selection); setStep(4) }} /></div>}
    {review && <div data-analysis-page="review" hidden={step !== 'review'}><ProfileReviewScreen key={review.id} launch={review} adapter={reviewSource} onBack={() => setStep(2)} onApproved={approveReview} /></div>}
    {creation && <div data-analysis-page="baseline-create" hidden={step !== 'baseline-create'}><BaselineCreateScreen key={creation.id} scope={creation} adapter={creationSource} onCancel={() => { setCreation(null); setStep(3) }} onSaved={savedCreation} /></div>}
    {comparison && <div data-analysis-page="4" hidden={step !== 4}><ConfirmationScreen key={confirmationKey(comparison)} selection={comparison} adapter={confirmationSource} onEdit={setStep} onStart={beginProgress} settingsSnapshot={draftSettings} /></div>}
    {progress && <div data-analysis-page="progress" hidden={step !== 'progress'}><ProgressScreen key={progress.key} receipt={progress.receipt} adapter={progressSource} initialSnapshot={progress.initialSnapshot} onResult={value => { setResult(value); setStep('results') }} onUpdate={updateProgress} onHome={() => setStep('home')} onBack={() => setStep(4)} onProfile={() => setStep(2)} /></div>}
    {result && <div data-analysis-page="results" hidden={step !== 'results'}><ResultWorkspace navigation={resultNavigation} onSectionChange={updateResultSection} key={result.runId} handoff={result} onHome={goHome} onSettings={() => setStep('settings')} onEdit={() => { setComparison(result.request.selection); setStep(4) }} /></div>}
    <div data-analysis-page="empty-results" hidden={step!=='empty-results'}><ResultEmptyScreen section={resultNavigation.section} links={resultLinks} onHome={goHome} onSettings={()=>setStep('settings')} onNew={newAnalysis}/></div>
    {actualResult&&window.sherlog?.backend&&<div data-analysis-page="backend-results" hidden={step!=='backend-results'}><BackendResultWorkspace navigation={resultNavigation} key={actualResult.job_id} api={window.sherlog.backend} job={actualResult} onHome={goHome} onSettings={()=>setStep('settings')} onStatus={()=>setStep('backend-job')}/></div>}
    {realJob && <div data-analysis-page="backend-job" hidden={step!=='backend-job'}><BackendJobScreen key={realJob.viewKey} model={realJob} onResults={job=>{setActualResult(structuredClone(job));setStep('backend-results')}} onHome={goHome} onBack={newAnalysis}/></div>}
    <div data-analysis-page="home" hidden={step !== 'home'}><HomeScreen realJobPanel={realJob&&<aside className="backend-job-shortcut" aria-label="마지막 실제 작업"><strong>{realState?.job?jobStatus[realState.job.status]:realState?.submitting?'실제 작업 접수 중':'실제 작업 상태 확인/접수 준비'}</strong><span>{realState?.id||'아직 작업 ID 없음'}</span>{realJob.blocksNew()&&<span>현재 작업 확인·취소 전에는 새 접수를 막아요.</span>}<Button variant="outline" onClick={()=>setStep('backend-job')}>실제 작업 상태 열기</Button></aside>} realMode={source.source==='backend'} canStart={!realJob?.blocksNew()} entries={entries} onNew={newAnalysis} onOpen={openHistory} onSettings={() => setStep('settings')} {...resultLinks} currentId={progress?.key} /></div>
    <div data-analysis-page="settings" hidden={step !== 'settings'}><SettingsScreen resultLinks={resultLinks} model={settingsModel} onHome={() => setStep('home')} onNew={newAnalysis} canStart={!entries.some(activeEntry)&&!realJob?.blocksNew()} /></div>
  </TooltipProvider>
}
