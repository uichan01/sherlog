import { BackendComparisonScreen } from './baseline-selection/backend/BackendComparisonScreen'
import { BackendHistoryModel, activeJob } from './home/backendHistory.ts'
import { AnalysisWizard, WizardPage } from './components/AnalysisWizard'
import type { ResultSection, ResultNavigationRequest, ResultLinks } from './components/navigation'
import { BackendResultWorkspace, type ResultNavigationControls } from './results/backend/BackendResultWorkspace'
import { ResultTargetSwitcher } from './results/backend/ResultTargetSwitcher'
import type { ApiJobProgress, ApiJobListItem, ApiBaselineChoice } from '../../shared/api-types.ts'
import { BackendJobModel, allAdmitted, jobStatus } from './analysis-progress/backend/model.ts'
import { BackendJobScreen } from './analysis-progress/backend/BackendJobScreen'
import type { BackendReadingSelection } from './parsing-profile/backend/model.ts'
import { BackendProfileScreen } from './parsing-profile/backend/BackendProfileScreen'
import { createBackendCatalogAdapter } from './log-selection/backendAdapter.ts'
import { createBackendSettingsAdapter, emptyBackendSettings } from './analysis-settings/backendAdapter.ts'
import { ResultWorkspace } from './results/ResultWorkspace'
import { ResultEmptyScreen } from './results/ResultEmptyScreen'
import { BackendPatchComparisonScreen } from './results/patch-comparison/BackendPatchComparisonScreen'
import { ModuleComparisonScreen } from './results/comparison-api/ModuleComparisonScreen'
import { ComparisonWorkspace } from './results/comparison-api/ComparisonWorkspace'
import { SideNavigation } from './components/SideNavigation'
import { NavigationMenuProvider, NavigationMenuToggle } from './components/NavigationMenu'
import type { ResultHandoff } from './analysis-progress/types.ts'
import { ParsingProfileScreen } from './parsing-profile/ParsingProfileScreen'
import { BaselineSelectionScreen } from './baseline-selection/BaselineSelectionScreen'
import { ConfirmationScreen } from './analysis-confirmation/ConfirmationScreen'
import { ProgressScreen } from './analysis-progress/ProgressScreen'
import { createMockProgressAdapter } from './analysis-progress/mockAdapter.ts'
import type { ProgressAdapter } from './analysis-progress/types.ts'
import type { AnalysisPreviewReceipt } from './analysis-confirmation/types.ts'
import { HomeScreen, type AnalysisDraftSummary } from './home/HomeScreen'
import { BackendConnectionNotice } from './components/BackendConnectionNotice'
import { SettingsScreen } from './analysis-settings/SettingsScreen'
import { SettingsModel } from './analysis-settings/model.ts'
import { createMockSettingsAdapter, initialSettings } from './analysis-settings/mockAdapter.ts'
import type { SettingsAdapter, SettingsSnapshot } from './analysis-settings/types.ts'
import { requestKey } from './analysis-confirmation/types.ts'
import sherlogLogo from './assets/brand/sherlog-logo.png'
import sherlogLogoDark from './assets/brand/sherlog-logo-dark.png'  // -329: 'SHER' recolored light for the dark theme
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
import { ArrowLeft, ArrowRight, RefreshCw, ScanSearch } from 'lucide-react'
import { RegionZoomControls, useRegionZoom } from './components/RegionZoom'
import { JobPanel, JobStrip, JobToast } from './components/JobActivity'
import { JobWatchModel, proposalNotice, runId } from './components/jobWatch.ts'
import { proposalKey, proposalRuns, subscribeProposalRuns } from './parsing-profile/backend/proposalModel.ts'
import { visitableSteps } from './components/wizardSteps.ts'
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { LogSelectionScreen } from './log-selection/LogSelectionScreen'
import { createMockAdapter } from './log-selection/mockAdapter.ts'
import type { LogSelection, LogSelectionAdapter, LogSelectionDraft } from './log-selection/types.ts'
import { clearDesignPreview, createDesignPreview, restoreDesignPreview, saveDesignPreview, type DesignPreviewState } from './mock-preview.ts'
function initialTheme(): 'light' | 'dark' {
  try { const saved = localStorage.getItem('sherlog.theme'); if (saved === 'light' || saved === 'dark') return saved } catch { /* 시스템 테마로 대체 */ }
  return matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}
const REAL_JOB_KEY = 'sherlog.last-real-job'
type AppStep = 1 | 2 | 3 | 4 | 'review' | 'baseline-create' | 'progress' | 'home' | 'settings' | 'results' | 'empty-results' | 'backend-job' | 'backend-results'
type PreparationStep = 1 | 2 | 3 | 4 | 'review' | 'baseline-create'
type AppPage = Exclude<AppStep, PreparationStep>
type WizardIntent = 'new' | 'edit'
type AnalysisDraft = {
  id: string
  savedAt: number
  step: PreparationStep
  settings?: SettingsSnapshot
  logDraft: LogSelectionDraft | null
  logs: LogSelection | null
  reading: ReadingSelection | null
  actualReading: BackendReadingSelection | null
  comparison: ComparisonSelection | null
  review: ReviewLaunch | null
  completedReview: string
  reviewed: { logsKey: string; profile: ProfileOption } | null
  creation: CreationScope | null
  createdBaseline: { readingKey: string; item: BaselineOption } | null
  backendReady: boolean
  intent: WizardIntent
}
type SherlogHistoryState = { sherlog: true; index: number; step: AppPage; section: ResultSection }
type HistoryPosition = { index: number; max: number }
const resultNames:Record<ResultSection,string>={results:'공정 분석',anomaly:'이상 분석',comparison:'모듈 비교',patch:'패치 비교',heatmap:'기준 비교'}
const resultSections:Record<string,ResultSection>={'공정 분석':'results','웨이퍼':'results','웨이퍼 결과':'results','이상 분석':'anomaly','모듈 비교':'comparison','패치 비교':'patch','기준 비교':'heatmap','정상 기준':'heatmap'}
const noSubscription = () => () => {}
const noJobSnapshot = () => null
const preparationNames: Record<PreparationStep, string> = { 1: '로그 선택', 2: '파싱 기준', 3: '비교 기준', 4: '확인 · 분석 시작', review: '프로파일 검토', 'baseline-create': '정상 기준 만들기' }
function restoreRealJob() { try { const id=localStorage.getItem(REAL_JOB_KEY);return window.sherlog?.backend&&id?new BackendJobModel(window.sherlog.backend,null,id):null } catch { return null } }
function isAppPage(value:unknown):value is AppPage { return typeof value==='string'&&['progress','home','settings','results','empty-results','backend-job','backend-results'].includes(value) }
function historyState(value:unknown):SherlogHistoryState|null {
  if(!value||typeof value!=='object')return null
  const state=value as Partial<SherlogHistoryState>
  return state.sherlog===true&&Number.isSafeInteger(state.index)&&isAppPage(state.step)&&(state.section==='results'||state.section==='anomaly'||state.section==='comparison'||state.section==='patch'||state.section==='heatmap')?state as SherlogHistoryState:null
}
export default function App({ adapter, profileAdapter, baselineAdapter, reviewAdapter, creationAdapter, confirmationAdapter, progressAdapter, settingsAdapter }: { adapter?: LogSelectionAdapter; profileAdapter?: ProfileAdapter; baselineAdapter?: BaselineAdapter; reviewAdapter?: ReviewAdapter; creationAdapter?: CreationAdapter; confirmationAdapter?: ConfirmationAdapter; progressAdapter?: ProgressAdapter; settingsAdapter?: SettingsAdapter }) {
  const regionZoom = useRegionZoom()
  const [settingsModel] = useState(() => new SettingsModel(settingsAdapter || (window.sherlog?.backend ? createBackendSettingsAdapter(window.sherlog.backend) : createMockSettingsAdapter()), window.sherlog?.backend && !settingsAdapter ? emptyBackendSettings() : initialSettings()))
  useSyncExternalStore(settingsModel.subscribe, settingsModel.snapshot)
  const designPreviewEnabled = import.meta.env.DEV && !window.sherlog?.backend
  const [designPreview] = useState<DesignPreviewState | null>(() => designPreviewEnabled ? restoreDesignPreview(localStorage) || createDesignPreview() : null)
  const [realJob,setRealJob]=useState(restoreRealJob)
  const [viewedJob,setViewedJob]=useState<BackendJobModel|null>(null)
  const viewedState=useSyncExternalStore(viewedJob?.subscribe||noSubscription,viewedJob?.snapshot||noJobSnapshot)
  const [actualResult,setActualResult]=useState<ApiJobProgress|null>(null)
  const [resultNavigation,setResultNavigation]=useState<ResultNavigationRequest>({section:designPreview?.section || 'results',sequence:0})
  function openResultSection(section:ResultSection,processExecutionId?:string) {
    if(resultNavigation.section!==section)resultControls?.clearForward()
    setResultNavigation(value=>({section,sequence:value.sequence+1,...(section==='anomaly'&&processExecutionId?{processExecutionId}:{})}));setResultSection(resultNames[section])
    if(!actualResult&&!result){setStep('empty-results');return}
    setStep(actualResult?'backend-results':'results')
  }
  const realState=useSyncExternalStore(realJob?.subscribe||noSubscription,realJob?.snapshot||noJobSnapshot)
  const [draftSettings, setDraftSettings] = useState<SettingsSnapshot | undefined>(undefined)
  const [source] = useState(() => adapter || (window.sherlog?.backend ? createBackendCatalogAdapter(window.sherlog.backend) : createMockAdapter()))
  const [realHistory] = useState(() => source.source==='backend' && window.sherlog?.backend ? new BackendHistoryModel(window.sherlog.backend) : null)
  const realHistoryState=useSyncExternalStore(realHistory?.subscribe||noSubscription,realHistory?.snapshot||noJobSnapshot)
  // -527: queue watcher for the app-bar strip, the off-home job panel and the completion toast
  const [jobWatch] = useState(() => source.source==='backend' && window.sherlog?.backend ? new JobWatchModel(window.sherlog.backend) : null)
  const admissionBlocked=Boolean(realState?.submitting||realState?.uncertain||(!realState?.job&&realState?.suggestedId))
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
  const [progress, setProgress] = useState<{ key: string; receipt: AnalysisPreviewReceipt; intent: WizardIntent; initialSnapshot?: ProgressSnapshot } | null>(null)
  const [entries, setEntries] = useState<HistoryEntry[]>([])
  const [resultSection, setResultSection] = useState(resultNames[designPreview?.section || 'results'])
  const [result, setResult] = useState<ResultHandoff | null>(designPreview?.result || null)
  const resultLinks:ResultLinks={actual:Boolean(actualResult)||source.source==='backend',onResults:()=>openResultSection('results'),onAnomaly:()=>openResultSection('anomaly'),onComparison:()=>openResultSection('comparison'),onPatch:()=>openResultSection('patch'),onHeatmap:()=>openResultSection('heatmap')}
  const [draft, setDraft] = useState(0)
  const [step, updateStep] = useState<AppStep>(designPreview?.screen || 'home')
  const [draftNotice, setDraftNotice] = useState('')
  const [closeRequest, setCloseRequest] = useState(0)
  const [pageConnectionTarget, setPageConnectionTarget] = useState<HTMLDivElement | null>(null)
  const [wizardConnectionTarget, setWizardConnectionTarget] = useState<HTMLDivElement | null>(null)
  const [wizardOpen, setWizardOpen] = useState(false)
  const [wizardIntent, setWizardIntent] = useState<WizardIntent>('new')
  const [draftStep, setDraftStep] = useState<PreparationStep>(1)
  const [hasDraft, setHasDraft] = useState(false)
  const [drafts, setDrafts] = useState<AnalysisDraft[]>([])
  const [activeDraftId, setActiveDraftId] = useState<string | null>(null)
  const [background, setBackground] = useState<'home' | 'settings' | 'results' | 'backend-results' | 'progress' | 'backend-job' | 'empty-results'>(designPreview?.screen || 'home')
  const [actualReading, setActualReading] = useState<BackendReadingSelection | null>(null)
  const isPreparation = (value: typeof step): value is PreparationStep => typeof value === 'number' || value === 'review' || value === 'baseline-create'
  const current = typeof step === 'number' ? step : step === 'review' ? 2 : step === 'baseline-create' ? 3 : 1
  const [previewSubmitting, setPreviewSubmitting] = useState(false)
  const [baselineBusy,setBaselineBusy]=useState(false)
  const page = wizardOpen || isPreparation(step) ? background : step
  function setStep(value: typeof step) {
    if(!isPreparation(value)&&page==='backend-results'&&value!=='backend-results')resultControls?.clearForward()
    if (isPreparation(value)) { setDraftStep(value); if (!wizardOpen) setBackground(page === 'backend-job' ? 'home' : page); setWizardOpen(true); setHasDraft(true) }
    else { setWizardOpen(false); setBackground(value) }
    if(value!=='backend-job')setViewedJob(null)
    updateStep(value)
  }
  function captureDraft(id: string): AnalysisDraft {
    return structuredClone({ id, savedAt: Date.now(), step: draftStep, settings: draftSettings, logDraft, logs, reading, actualReading, comparison, review, completedReview, reviewed, creation, createdBaseline, backendReady: Boolean(realJob?.choice && !realState?.id), intent: wizardIntent })
  }
  function clearDraftEditor() {
    setLogDraft(null); setLogs(null); setReading(null); setActualReading(null); setComparison(null); setReview(null); setCreation(null); setReviewed(null); setCreatedBaseline(null); setCompletedReview(''); setDraftNotice('')
    if (realJob?.choice && !realState?.id && !realJob.blocksNew()) setRealJob(null)
  }
  function storeDraft() {
    const id = activeDraftId || crypto.randomUUID()
    const saved = captureDraft(id)
    setDrafts(rows => [saved, ...rows.filter(row => row.id !== id)])
    setActiveDraftId(id); setHasDraft(true); setWizardOpen(false)
  }
  function discardDraft() {
    if (activeDraftId) setDrafts(rows => rows.filter(row => row.id !== activeDraftId))
    setActiveDraftId(null); setWizardOpen(false); setHasDraft(false); clearDraftEditor(); updateStep(background)
  }
  const resultRef = useRef(result)
  const historyIndex = useRef(1)
  const historyReady = useRef(false)
  const [historyPosition,setHistoryPosition]=useState<HistoryPosition>({index:1,max:1})
  const [resultControls,setResultControls]=useState<ResultNavigationControls|null>(null)
  const [comparisonRefresh,setComparisonRefresh]=useState(0)
  const [refreshing,setRefreshing]=useState(false)
  const [reading, setReading] = useState<ReadingSelection | null>(null)
  const [logs, setLogs] = useState<LogSelection | null>(null)
  const [logDraft, setLogDraft] = useState<LogSelectionDraft | null>(null)
  const [theme, setTheme] = useState(initialTheme)
  // -509: 왼쪽 메뉴 접힘은 앱 전체에 적용하고 다음 실행에도 기억한다
  const updateProgress = useCallback((update: ProgressUpdate) => {
    if (progress) setEntries(rows => updateHistory(rows, progress.key, update))
  }, [progress])
  function beginProgress(receipt: AnalysisPreviewReceipt) {
    if (entries.some(activeEntry)) return
    if (draftSettings) { const request = structuredClone({ ...receipt.request, settingsSnapshot: draftSettings }); receipt = { ...receipt, request, requestKey: requestKey(request) } }
    const key = crypto.randomUUID()
    setEntries(rows => addHistory(rows, { id: key, startedAt: Date.now(), receipt, update: { snapshot: null, starting: true, cancelling: false, error: '' } }))
    if (activeDraftId) setDrafts(rows => rows.filter(row => row.id !== activeDraftId))
    setActiveDraftId(null); setHasDraft(false); setProgress({ key, receipt: structuredClone(receipt), intent: wizardIntent }); setStep('progress')
  }
  function newAnalysis() {
    if(admissionBlocked)return
    if(realState?.id)setRealJob(null)
    if (entries.some(activeEntry)) return
    setWizardIntent('new'); setActiveDraftId(null); setHasDraft(false); clearDraftEditor()
    setDraftSettings(settingsModel.snapshot().saved.revision ? settingsModel.capture() : undefined)
    setDraft(value => value + 1); setProgress(null); setStep(1)
  }
  function openDraft(id: string) {
    const stored = drafts.find(row => row.id === id)
    if (!stored || entries.some(activeEntry) || admissionBlocked) return
    const savedSettings = settingsModel.snapshot().saved.revision ? settingsModel.capture() : undefined
    const settingsMatch = savedSettings?.source === stored.settings?.source && JSON.stringify(savedSettings?.data) === JSON.stringify(stored.settings?.data)
    const restored: AnalysisDraft = settingsMatch ? structuredClone(stored) : { ...structuredClone(stored), step: 1, settings: savedSettings, logDraft: null, logs: null, reading: null, actualReading: null, comparison: null, review: null, completedReview: '', reviewed: null, creation: null, createdBaseline: null, backendReady: false }
    setDraftNotice(settingsMatch ? '' : '설정 변경됨 · 로그·프로파일 재확인')
    setWizardIntent(restored.intent || 'new'); setActiveDraftId(restored.id); setHasDraft(true); setDraftSettings(restored.settings); setDraft(value => value + 1)
    setLogDraft(restored.logDraft); setLogs(restored.logs); setReading(restored.reading); setActualReading(restored.actualReading); setComparison(restored.comparison); setReview(restored.review); setCompletedReview(restored.completedReview); setReviewed(restored.reviewed); setCreation(restored.creation); setCreatedBaseline(restored.createdBaseline)
    if (restored.backendReady && restored.actualReading && window.sherlog?.backend) setRealJob(new BackendJobModel(window.sherlog.backend, restored.actualReading))
    else if (realJob?.choice && !realState?.id && !realJob.blocksNew()) setRealJob(null)
    setBackground(page === 'backend-job' ? 'home' : page); setDraftStep(restored.step); updateStep(restored.step); setWizardOpen(true)
  }
  function deleteDraft(id: string) {
    setDrafts(rows => rows.filter(row => row.id !== id))
    if (activeDraftId === id) { setActiveDraftId(null); setHasDraft(false); clearDraftEditor() }
  }
  function openHistory(entry: HistoryEntry) {
    const active = entries.find(activeEntry)
    if (active && active.id !== entry.id) return
    const selection = structuredClone(entry.receipt.request.selection)
    setDraftSettings(structuredClone(entry.receipt.request.settingsSnapshot))
    setLogs(selection.reading.logs); setReading(selection.reading); setComparison(selection)
    if (entry.update.snapshot?.status === 'failed' || (!entry.update.snapshot && entry.update.error)) { setDraft(value => value + 1); setProgress(null); setStep(2); return }
    if (progress?.key !== entry.id) setProgress({ key: entry.id, receipt: structuredClone(entry.receipt), intent: 'new', initialSnapshot: entry.update.snapshot || undefined })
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
  function prepareActualJob(choice:BackendReadingSelection) { setActualReading(structuredClone(choice)); setStep(3) }
  function confirmActualComparison(baselines:ApiBaselineChoice[]=[]) { if (!window.sherlog?.backend || !actualReading || admissionBlocked) return; const choice={...structuredClone(actualReading),baselines:structuredClone(baselines)};setActualReading(choice);setRealJob(new BackendJobModel(window.sherlog.backend,choice)); setStep(4) }
  function openActualStatus(id:string) {
    if(!window.sherlog?.backend)return
    if(realState?.id===id)setViewedJob(null)
    else if(viewedState?.id!==id)setViewedJob(new BackendJobModel(window.sherlog.backend,null,id))
    setStep('backend-job')
  }
  function showActualResult(job:ApiJobProgress,section:ResultSection='results',processExecutionId?:string) {
    setActualResult(structuredClone(job))
    setResultSection(resultNames[section])
    setResultNavigation(value=>({section,sequence:value.sequence+1,...(section==='anomaly'&&processExecutionId?{processExecutionId}:{})}))
    setStep('backend-results')
  }
  // -546: 기준 비교에서 고른 분석의 이상 분석으로, 공정을 주면 그 공정의 이상 분석으로(실패하면 알림만, 화면은 그대로)
  const openAnomaly=(job:ApiJobListItem,processExecutionId?:string)=>{void openActualHistory(job,true,'anomaly',processExecutionId).catch(error=>jobWatch?.notify(error instanceof Error?error.message:'이상 분석 열기 실패'))}
  // -527: the job panel and toast open a job's result or status; failures surface on the screen they open
  function openFromActivity(job:ApiJobListItem,wantResult:boolean) { return openActualHistory(job,wantResult).catch(()=>openActualStatus(job.job_id)) }
  async function openActualHistory(job:ApiJobListItem,wantResult:boolean,section:ResultSection='results',processExecutionId?:string) {
    if(!window.sherlog?.backend)throw Error('백엔드 연결이 필요함')
    if(wantResult){
      const response=await window.sherlog.backend.getJob({path:{job_id:job.job_id}})
      if(!response.ok)throw Error(response.status===404?'서버에서 작업 찾기 실패':'작업 결과 상태 확인 실패 · 다시 조회 필요')
      if(response.data.job_id!==job.job_id)throw Error('다른 작업의 응답')
      realHistory?.observe(response.data)
      if(['completed','failed','cancelled'].includes(response.data.status)){showActualResult(response.data,section,processExecutionId);seenJob(job.job_id);return}
    }
    openActualStatus(job.job_id)
    if(!activeJob(job))seenJob(job.job_id)
  }
  // -536: opening a finished job anywhere (queue, panel, history, toast) confirms it: its queue row and NEW mark go
  function seenJob(id:string){realHistory?.markSeen(id);jobWatch?.dismissJob(id)}
  useEffect(()=>{void viewedJob?.initialize();return()=>viewedJob?.dispose()},[viewedJob])
  useEffect(()=>{realHistory?.initialize();return()=>realHistory?.dispose()},[realHistory])
  useEffect(()=>{jobWatch?.start();return()=>jobWatch?.dispose()},[jobWatch])
  useEffect(()=>{jobWatch?.nudge()},[jobWatch,realState?.job?.job_id,realState?.job?.status,realHistoryState?.activeRows?.length])
  // -528: an AI profile generation runs behind other work; its row, status and toast open the analysis it belongs to at ②.
  // async so a missing draft always comes back as a rejected promise (the toast's .catch, the rows' try/await)
  async function openProposalRun(key:string) {
    // -536: opening a finished generation confirms it, like a finished job
    const run=proposalRuns().find(item=>item.key===key),seen=()=>{if(run&&!run.state.working)jobWatch?.dismissRun(runId(key,run.state))}
    if(wizardOpen&&logs&&proposalKey(logs)===key){setStep(2);seen();return}
    const stored=drafts.find(row=>row.logs&&proposalKey(row.logs)===key)
    if(!stored)throw Error('이 생성을 시작한 분석을 임시 보관함에서 찾지 못함')
    if(wizardOpen&&activeDraftId!==stored.id)storeDraft()
    openDraft(stored.id);seen()
  }
  const runs=useSyncExternalStore(subscribeProposalRuns,proposalRuns),runsWorking=useRef(new Set<string>())
  useEffect(()=>{
    const working=new Set<string>()
    for(const run of runs){
      const id=runId(run.key,run.state)
      if(run.state.working)working.add(id)
      const notice=proposalNotice(runsWorking.current.has(id),run.state,run.model.watched())
      if(notice)jobWatch?.notifyProposal(run.key,notice)
    }
    runsWorking.current=working
  },[runs,jobWatch])
  useEffect(()=>{const id=realHistoryState?.deletedId;if(!id)return;if(realState?.id===id)setRealJob(null);if(viewedState?.id===id)setViewedJob(null);jobWatch?.dismissJob(id);if(actualResult?.job_id===id)setActualResult(null);try{if(localStorage.getItem(REAL_JOB_KEY)===id)localStorage.removeItem(REAL_JOB_KEY)}catch{}},[realHistoryState?.deletedId])
  useEffect(()=>{if(realState?.job){realHistory?.observe(realState.job);jobWatch?.observe(realState.job)}},[realHistory,jobWatch,realState?.job])
  useEffect(()=>{if(viewedState?.job)realHistory?.observe(viewedState.job)},[realHistory,viewedState?.job])
  useEffect(()=>{realHistory?.setVisible(page==='home'&&!wizardOpen)},[realHistory,page,wizardOpen])
  const statusModel=viewedJob||realJob,statusState=viewedState||realState
  useEffect(()=>{void realJob?.initialize();return()=>realJob?.dispose()},[realJob])
  useEffect(()=>{if(realState?.job){try{localStorage.setItem(REAL_JOB_KEY,realState.job.job_id)}catch{}}},[realState?.job?.job_id])
  function finishAdmission() { if (activeDraftId) setDrafts(rows => rows.filter(row => row.id !== activeDraftId)); setActiveDraftId(null); setHasDraft(false); setWizardOpen(false); setBackground('home'); updateStep('home') }
  // -317: 접수 결과를 새 분석 창에서 잠시 보인 뒤 홈으로 간다. 실패·불명확한 날짜가 있으면 '홈으로'를 누를 때까지 머문다
  const admissionDone = Boolean(wizardOpen && step === 4 && actualReading && logs?.dataSource === 'backend' && !realState?.submitting && realState?.id && realJob?.choice)
  const admitted = admissionDone && Boolean(realState && allAdmitted(realState))
  // 접수 결과를 보이는 동안에는 닫기(임시 보관)·단계 이동을 막는다(보관하면 같은 분석을 다시 접수할 수 있음)
  const closeBlocked = Boolean(baselineBusy || previewSubmitting || realState?.submitting || realState?.uncertain || realState?.suggestedId || admissionDone)
  useEffect(() => { if (!admitted) return; const timer = setTimeout(finishAdmission, 1800); return () => clearTimeout(timer) }, [admitted, activeDraftId])
  useEffect(()=>{resultRef.current=result},[result])
  useEffect(() => {
    const initial:SherlogHistoryState={sherlog:true,index:0,step:page,section:resultNavigation.section}
    history.replaceState(initial,'',location.href)
    history.pushState({...initial,index:1},'',location.href)
    historyIndex.current=1;historyReady.current=true;setHistoryPosition({index:1,max:1})
    const restore=(event:PopStateEvent)=>{
      const state=historyState(event.state)
      if(!state){history.pushState({sherlog:true,index:historyIndex.current,step:'home',section:'results'} satisfies SherlogHistoryState,'',location.href);setResultSection(resultNames.results);setResultNavigation(value=>({section:'results',sequence:value.sequence+1}));setStep('home');return}
      historyIndex.current=state.index;setHistoryPosition(value=>({index:state.index,max:Math.max(value.max,state.index)}))
      setResultSection(resultNames[state.section]);setResultNavigation(value=>({section:state.section,sequence:value.sequence+1}))
      setStep(state.step==='results'&&!resultRef.current?'empty-results':state.step)
      if(state.index===0){history.pushState({...state,index:1},'',location.href);historyIndex.current=1;setHistoryPosition(value=>({index:1,max:Math.max(1,value.max)}))}
    }
    addEventListener('popstate',restore)
    return()=>removeEventListener('popstate',restore)
    // 브라우저 개발 화면의 첫 진입점에 보호 기록을 한 번만 만든다.
  },[])
  useEffect(()=>{
    if(!historyReady.current||wizardOpen)return
    const current=historyState(history.state)
    if(current?.step===page&&current.section===resultNavigation.section)return
    const next:SherlogHistoryState={sherlog:true,index:historyIndex.current+1,step:page,section:resultNavigation.section}
    history.pushState(next,'',location.href);historyIndex.current=next.index;setHistoryPosition({index:next.index,max:next.index})
  },[page,wizardOpen,resultNavigation.section])
  useEffect(() => {
    if (!designPreviewEnabled) return
    try {
      if (!result) clearDesignPreview(localStorage)
      else saveDesignPreview(localStorage, { version: 1, result, section: resultNavigation.section, screen: step === 'results' ? 'results' : 'home' })
    } catch { /* 개발 목업 저장 실패는 화면 동작을 막지 않는다. */ }
  }, [designPreviewEnabled, result, resultNavigation.section, step])
  function goHome() { if (page !== 'settings' || settingsModel.requestLeave()) setStep('home') }
  function navigateFromSearch(destination:GlobalSearchDestination) {
    if(page==='settings'&&destination!=='settings'&&!settingsModel.requestLeave(destination))return
    if(destination==='home')setStep('home')
    else if(destination==='analysis')newAnalysis()
    else if(destination==='settings')setStep('settings')
    else openResultSection(destination)
  }
  const showResultName=useCallback((section:ResultSection)=>setResultSection(resultNames[section]),[])
  function updateResultSection(name:string) {
    setResultSection(name)
    const section=resultSections[name]
    if(section)setResultNavigation(value=>value.section===section?value:{section,sequence:value.sequence})
  }
  const settingsNavigationLocked=page==='settings'&&settingsModel.dirty()
  const activeResultControls=page==='backend-results'?resultControls:null
  const canGoBack=!wizardOpen&&!settingsNavigationLocked&&Boolean(activeResultControls?.canBack||historyPosition.index>1)
  const canGoForward=!wizardOpen&&!settingsNavigationLocked&&Boolean(activeResultControls?.canForward||historyPosition.index<historyPosition.max)
  const canRefresh=!wizardOpen&&Boolean((page==='settings'&&!settingsModel.busy())||(page==='home'&&realHistory)||(page==='backend-job'&&statusModel)||(page==='backend-results'&&activeResultControls?.canRefresh)||(page==='empty-results'&&window.sherlog?.backend&&['comparison','patch','heatmap'].includes(resultNavigation.section)))
  function goBack(){if(!canGoBack)return;if(activeResultControls?.canBack)activeResultControls.back();else history.back()}
  function goForward(){if(!canGoForward)return;if(activeResultControls?.canForward)activeResultControls.forward();else history.forward()}
  async function refreshCurrent(){
    if(!canRefresh||refreshing||activeResultControls?.refreshing)return
    setRefreshing(true)
    try{
      if(page==='home')await realHistory?.refresh()
      else if(page==='settings')await settingsModel.refresh()
      else if(page==='backend-job')await statusModel?.refresh()
      else if(page==='backend-results')await activeResultControls?.refresh()
      else if(page==='empty-results')setComparisonRefresh(value=>value+1)
    }finally{setRefreshing(false)}
  }
  useEffect(() => { void settingsModel.load(); return settingsModel.dispose }, [settingsModel])
  useEffect(() => { if (!wizardOpen) document.querySelector<HTMLElement>(`[data-analysis-page="${page}"] h1`)?.focus() }, [page])
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    document.documentElement.style.colorScheme = theme
    try { localStorage.setItem('sherlog.theme', theme) } catch { /* 화면 전환은 유지 */ }
  }, [theme])
  const draftSummaries: AnalysisDraftSummary[] = drafts.map(item => {
    const date = item.logDraft ? item.logDraft.date : item.logs?.date
    const moduleName = item.logDraft?.modules.find(row => row.id === item.logDraft?.moduleId)?.name || item.logs?.moduleId.replace(/^module/i, 'Module')
    const profile = item.reading?.profile.name || item.actualReading?.profile_version
    return {
      id: item.id,
      savedAt: item.savedAt,
      title: date && moduleName ? `${date.slice(0, 4)}.${date.slice(4, 6)}.${date.slice(6, 8)} · ${moduleName}` : '날짜·모듈 선택 전',
      subtitle: item.step === 1 ? (item.logDraft?.moduleId ? '로그 선택 작성 중' : '아직 선택한 로그가 없음') : profile ? `${profile} · 로그 파일 ${item.logs?.summary.file_count ?? 0}개` : item.logs ? `로그 파일 ${item.logs.summary.file_count}개 · 파싱 기준 선택 전` : item.logDraft?.moduleId ? '로그 선택 작성 중' : '아직 선택한 로그가 없음',
      stepLabel: preparationNames[item.step]
    }
  })
  return <NavigationMenuProvider><TooltipProvider delayDuration={300}>
    <div inert={wizardOpen} aria-hidden={wizardOpen || undefined}>
    <header className="selection-appbar">
      <NavigationMenuToggle />
      <button type="button" className="sl-logo-home" aria-label="SHERLOG 홈으로 이동" onClick={goHome}><img className="sl-logo" src={theme === 'dark' ? sherlogLogoDark : sherlogLogo} alt="" /></button>
      <nav className="common-navigation" aria-label="화면 이동">
        <Tooltip><TooltipTrigger asChild><Button variant="ghost" size="icon-sm" aria-label="뒤로가기" disabled={!canGoBack} onClick={goBack}><ArrowLeft aria-hidden="true" /></Button></TooltipTrigger><TooltipContent>{settingsNavigationLocked?'편집 내용 저장 또는 되돌리기 필요':'뒤로가기'}</TooltipContent></Tooltip>
        <Tooltip><TooltipTrigger asChild><Button variant="ghost" size="icon-sm" aria-label="앞으로가기" disabled={!canGoForward} onClick={goForward}><ArrowRight aria-hidden="true" /></Button></TooltipTrigger><TooltipContent>{settingsNavigationLocked?'편집 내용 저장 또는 되돌리기 필요':'앞으로가기'}</TooltipContent></Tooltip>
        <Tooltip><TooltipTrigger asChild><Button variant="ghost" size="icon-sm" aria-label="현재 화면 새로고침" disabled={!canRefresh||refreshing||Boolean(activeResultControls?.refreshing)} onClick={()=>void refreshCurrent()}><RefreshCw className={refreshing||activeResultControls?.refreshing?'is-spinning':undefined} aria-hidden="true" /></Button></TooltipTrigger><TooltipContent>현재 화면 새로고침</TooltipContent></Tooltip>
      </nav>
      <JobStrip model={jobWatch} />
      <GlobalSearch modules={settingsModel.snapshot().draft.modules} availableResults={new Set((['results','anomaly','comparison','patch','heatmap'] as const).filter(section=>Boolean(({results:resultLinks.onResults,anomaly:resultLinks.onAnomaly,comparison:resultLinks.onComparison,patch:resultLinks.onPatch,heatmap:resultLinks.onHeatmap})[section])))} onNavigate={navigateFromSearch} />
      <Tooltip><TooltipTrigger asChild><Button variant="ghost" size="icon" aria-label="영역 확대" aria-keyshortcuts="Control+Alt+Z" onClick={regionZoom.start}><ScanSearch aria-hidden="true" /></Button></TooltipTrigger><TooltipContent>영역 확대 (Ctrl+Alt+Z)</TooltipContent></Tooltip>
      <Tooltip><TooltipTrigger asChild><Button variant="ghost" size="icon" className="selection-theme" aria-label={theme === 'light' ? '다크 테마로 전환' : '라이트 테마로 전환'} onClick={() => setTheme(theme === 'light' ? 'dark' : 'light')}>
        <span className="design-theme" aria-hidden="true" /><span className="selection-sun" aria-hidden="true">☼</span>
      </Button></TooltipTrigger><TooltipContent>{theme === 'light' ? '다크 테마로 전환' : '라이트 테마로 전환'}</TooltipContent></Tooltip><span className="design-header-line" aria-hidden="true" />
    </header>
    <div className="page-connection-slot" ref={setPageConnectionTarget} />
    <JobPanel model={jobWatch} visible={page !== 'home' && !wizardOpen} onOpen={openFromActivity} onOpenRun={openProposalRun} />
    <JobToast model={jobWatch} onOpen={openFromActivity} onOpenRun={openProposalRun} />
    {progress && <div data-analysis-page="progress" hidden={page !== 'progress'}><ProgressScreen reanalysis={progress.intent === 'edit'} key={progress.key} receipt={progress.receipt} adapter={progressSource} initialSnapshot={progress.initialSnapshot} onResult={value => { setResult(value); setStep('results') }} onUpdate={updateProgress} onHome={() => setStep('home')} onBack={() => setStep(4)} onProfile={() => setStep(2)} /></div>}
    {result && <div data-analysis-page="results" hidden={page !== 'results'}><ResultWorkspace navigation={resultNavigation} onSectionChange={updateResultSection} key={result.runId} handoff={result} onHome={goHome} onSettings={() => setStep('settings')} onEdit={() => { setWizardIntent('edit'); setLogs(result.request.selection.reading.logs); setReading(result.request.selection.reading); setComparison(result.request.selection); setStep(4) }} /></div>}
    <div data-analysis-page="empty-results" hidden={page!=='empty-results'}>{page==='empty-results'&&(resultNavigation.section==='patch'||resultNavigation.section==='comparison'||resultNavigation.section==='heatmap')&&window.sherlog?.backend?<div className="app-with-navigation"><SideNavigation current={resultNavigation.section} onHome={goHome} onSettings={()=>setStep('settings')} {...resultLinks}/>{resultNavigation.section==='patch'?<BackendPatchComparisonScreen api={window.sherlog.backend} refreshRequest={comparisonRefresh}/>:resultNavigation.section==='heatmap'?<ComparisonWorkspace api={window.sherlog.backend} mode="heatmap" onAnomaly={openAnomaly} refreshRequest={comparisonRefresh} notify={text=>jobWatch?.notify(text)}/>:<ModuleComparisonScreen api={window.sherlog.backend} refreshRequest={comparisonRefresh}/>}</div>:<ResultEmptyScreen section={resultNavigation.section} links={resultLinks} onHome={goHome} onSettings={()=>setStep('settings')} onNew={newAnalysis} resultPicker={window.sherlog?.backend&&page==='empty-results'?<ResultTargetSwitcher api={window.sherlog.backend} job={null} onOpen={showActualResult}/>:undefined}/>}</div>
    {actualResult&&window.sherlog?.backend&&<div data-analysis-page="backend-results" hidden={page!=='backend-results'}><BackendResultWorkspace navigation={resultNavigation} key={actualResult.job_id} api={window.sherlog.backend} notify={text=>jobWatch?.notify(text)} job={actualResult} onHome={goHome} onSettings={()=>setStep('settings')} onStatus={()=>openActualStatus(actualResult.job_id)} onPatch={()=>openResultSection('patch')} onSectionChange={openResultSection} onShown={showResultName} onNavigationChange={setResultControls} onOpenJob={showActualResult} onOpenAnomaly={openAnomaly}/></div>}
    {statusModel && (!statusModel.choice || statusState?.id || !hasDraft) && <div data-analysis-page="backend-job" hidden={page!=='backend-job'}><div className="app-with-navigation"><SideNavigation current="home" onHome={goHome} onSettings={()=>setStep('settings')} {...resultLinks}/><BackendJobScreen key={statusModel.viewKey} model={statusModel} onResults={showActualResult} onHome={goHome} onBack={newAnalysis}/></div></div>}
    <div data-analysis-page="home" hidden={page !== 'home'}><HomeScreen realHistory={realHistory} onRealOpen={openActualHistory} onRunOpen={openProposalRun} jobWatch={jobWatch} realJobPanel={realJob&&!realState?.job&&<aside className="backend-job-shortcut" aria-label="마지막 실제 작업"><strong>{realState?.job?jobStatus[realState.job.status]:realState?.submitting?'실제 작업 접수 중':'작업 확인 중'}</strong><span className="sr-only">{realState?.id||'아직 작업 ID 없음'}</span>{realState?.job&&<span>{realState.job.target_date.slice(4,6)}/{realState.job.target_date.slice(6)} · {realState.job.pm}</span>}<Button variant="outline" onClick={()=>{if(realJob.choice&&!realState?.id)setStep(4);else openActualStatus(realState?.id||'')}}>실제 작업 상태 열기</Button></aside>} realMode={source.source==='backend'} canStart={!admissionBlocked} entries={entries} drafts={draftSummaries} onOpenDraft={openDraft} onDeleteDraft={deleteDraft} onNew={newAnalysis} onOpen={openHistory} onSettings={() => setStep('settings')} {...resultLinks} currentId={progress?.key} /></div>
    <div data-analysis-page="settings" hidden={page !== 'settings'}><SettingsScreen resultLinks={resultLinks} model={settingsModel} onHome={() => setStep('home')} /></div>
    </div>
    <AnalysisWizard onZoom={regionZoom.start} connectionNoticeRef={setWizardConnectionTarget} intent={wizardIntent} pageKey={String(step)} closeRequest={closeRequest} open={wizardOpen} current={current} blocked={closeBlocked} canVisit={visitableSteps({ logs, logDraft, profileReady: Boolean(reading || actualReading), comparisonReady: Boolean(comparison || (actualReading && realJob?.choice)) })} onVisit={setStep} onStore={storeDraft} onDiscard={discardDraft}>
    {draftNotice && <p className="wizard-draft-notice caption" role="status">{draftNotice}</p>}
    <WizardPage page="1" active={step === 1}><LogSelectionScreen key={draft} adapter={source} initialDraft={logDraft} onDraftChange={setLogDraft} onSettingsSaved={saved => { setDraftSettings(saved); setLogs(null); setReading(null); setActualReading(null); setComparison(null); setReview(null); setCreation(null); setReviewed(null); setCreatedBaseline(null); if (realJob?.choice && !realState?.id && !realJob.blocksNew()) setRealJob(null); void settingsModel.load() }} onCancel={() => setCloseRequest(value => value + 1)} onNext={value => { if (!logs || logKey(logs) !== logKey(value)) { setReading(null); setActualReading(null); setComparison(null); setReview(null); setCreation(null); setReviewed(null); setCreatedBaseline(null); if (realJob?.choice && !realState?.id && !realJob.blocksNew()) setRealJob(null) }; setLogs(value);setStep(2) }} /></WizardPage>
    {logs && <WizardPage page="2" active={step === 2}>{logs.dataSource==='backend' ? (window.sherlog?.backend ? <BackendProfileScreen key={`${draft}:${logKey(logs)}`} logs={logs} api={window.sherlog.backend} onBack={()=>setStep(1)} onSubmit={prepareActualJob} onBackground={storeDraft}/> : <p role="alert">백엔드 연결 필요</p>) : <ParsingProfileScreen key={`${draft}:${logKey(logs)}`} logs={logs} adapter={profileSource} onBack={() => setStep(1)} onNext={value => { if (!reading || readingKey(reading) !== readingKey(value)) { setComparison(null); setCreation(null); setCreatedBaseline(null) }; setReading(value); setStep(3) }} onReview={startReview} onResumeReview={review && completedReview !== review.id && logKey(review.logs) === logKey(logs) ? () => setStep('review') : undefined} reviewedProfile={reviewed?.logsKey === logKey(logs) ? reviewed.profile : undefined} />}</WizardPage>}
    {reading && <WizardPage page="3" active={step === 3}><BaselineSelectionScreen key={readingKey(reading)} reading={reading} adapter={baselineSource} onBack={() => setStep(2)} onLogs={() => setStep(1)} onCreate={startCreation} createdBaseline={createdBaseline?.readingKey === readingKey(reading) ? createdBaseline.item : undefined} onNext={selection => { setComparison(selection); setStep(4) }} /></WizardPage>}
    {review && <WizardPage page="review" active={step === 'review'}><ProfileReviewScreen key={review.id} launch={review} adapter={reviewSource} onBack={() => setStep(2)} onApproved={approveReview} /></WizardPage>}
    {creation && <WizardPage page="baseline-create" active={step === 'baseline-create'}><BaselineCreateScreen key={creation.id} scope={creation} adapter={creationSource} onCancel={() => { setCreation(null); setStep(3) }} onSaved={savedCreation} /></WizardPage>}
    {comparison && <WizardPage page="4" active={step === 4}><ConfirmationScreen intent={wizardIntent} onSubmitting={setPreviewSubmitting} key={confirmationKey(comparison)} selection={comparison} adapter={confirmationSource} onEdit={setStep} onStart={beginProgress} settingsSnapshot={draftSettings} /></WizardPage>}
    {actualReading && logs?.dataSource === 'backend' && <WizardPage page="3" active={step === 3}><BackendComparisonScreen onBusy={setBaselineBusy} key={actualReading.logs.moduleId+':'+actualReading.profile_version} api={window.sherlog!.backend} reading={actualReading} onBack={()=>setStep(2)} onNext={confirmActualComparison} blockedReason={admissionBlocked?'접수 결과 확인 후 시작':''}/></WizardPage>}
    {realJob?.choice && (!realState?.id || admissionDone) && <WizardPage page="4" active={step === 4 && logs?.dataSource === 'backend'}><BackendJobScreen key={realJob.viewKey} model={realJob} preparation onEdit={setStep} onResults={showActualResult} onHome={finishAdmission} onBack={() => setStep(3)} /></WizardPage>}
    </AnalysisWizard>
    {source.source === 'backend' && <BackendConnectionNotice target={wizardOpen ? wizardConnectionTarget : pageConnectionTarget} onRecovered={() => { const state = settingsModel.snapshot(); if (!state.loaded && !state.loading) void settingsModel.load() }} />}
    <RegionZoomControls zoom={regionZoom} />
  </TooltipProvider></NavigationMenuProvider>
}
